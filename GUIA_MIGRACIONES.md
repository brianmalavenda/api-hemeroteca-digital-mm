# Guía: migraciones de la base, respaldos y ensayos sin perder datos

Cómo funcionan los cambios de esquema de la base (migraciones de Alembic) en PostgreSQL, y el procedimiento para aplicarlos **sin arriesgar los datos**: respaldo → ensayo sobre una copia → aplicación real → verificación, con un plan para volver atrás.

> Todos los comandos se ejecutan en WSL, desde la carpeta del proyecto:
> ```bash
> cd ~/Repositorio/api-hemeroteca-digital-mm
> ```
> Si no hay `.env`, el usuario, la clave y la base son los de fábrica de `docker-compose.yml`: `hemeroteca` / `hemeroteca` / `hemeroteca`. Si los cambiaste en el `.env`, reemplazalos en los comandos.

---

## 1. Qué es una migración

La base de datos tiene un **esquema**: qué tablas hay, qué columnas tiene cada una y qué reglas cumplen (por ejemplo, «el código no se repite»). Cuando el código necesita un cambio en ese esquema, como la columna `codigo` de `publicaciones`, no se puede borrar la base y crearla de nuevo, porque se perderían los datos. Para eso existe una **migración**: un archivo que dice cómo pasar el esquema de una versión a la siguiente **conservando los datos**.

Este proyecto usa **Alembic**. Las migraciones están en `app/migraciones/versions/` y forman una cadena:

```
0001_esquema_inicial  →  0002_fuente_de_cada_ejemplar  →  0003_codigo_de_publicacion
   (crea las tablas)       (agrega ejemplares.fuente)       (agrega publicaciones.codigo)
```

Cada archivo tiene dos funciones:

| Función | Qué hace | Ejemplo en `0003` |
|---|---|---|
| `upgrade()` | Avanza una versión | Agrega la columna `codigo`, completa un código para cada publicación existente y después la hace obligatoria y única |
| `downgrade()` | Vuelve una versión atrás | Borra la columna `codigo` |

### 1.1. Cómo sabe la base en qué versión está
Alembic guarda la versión actual en una tabla propia, **`alembic_version`**, que tiene una sola fila:
```bash
docker compose exec -T db psql -U hemeroteca -d hemeroteca -c "SELECT version_num FROM alembic_version;"
#  version_num
# -------------
#  0002
```
Al migrar, Alembic compara esa versión con la última de la cadena y ejecuta, en orden, las que faltan.

### 1.2. Cuándo se ejecuta: automáticamente al arrancar la web
**La web migra sola cada vez que arranca.** En `app/main.py`, al iniciar, se llama a `inicializar()`, y esa función ejecuta `db.migrar()`, que lleva la base a la última versión.

Consecuencias:
- **Basta con arrancar la web con código nuevo** para que se aplique la migración nueva, sin preguntar.
- **Reiniciar el contenedor con la imagen vieja no migra nada**, porque la imagen no tiene el archivo nuevo. La migración se aplica cuando se **reconstruye la imagen**: `docker compose up -d --build`.
- Se puede desactivar con `INICIALIZAR_AL_ARRANCAR=false` en el `.env`, pero también se saltean la carga de datos iniciales y el escaneo del disco. No se recomienda dejarlo así.
- `db.migrar()` es **idempotente**: si la base ya está en la última versión, no hace nada.

### 1.3. Qué pasa si una migración falla a la mitad
En **PostgreSQL**, los cambios de esquema son transaccionales, y `db.migrar()` ejecuta todas las migraciones pendientes **dentro de una sola transacción**. Si algo falla (por ejemplo, un código repetido al crear el índice único), **se deshace todo** y la base queda exactamente como estaba, en la versión anterior. La web no arranca y el error aparece en `docker compose logs web`.

Aun así, **siempre se hace un respaldo antes**. La transacción protege contra un fallo durante la migración, pero no contra una migración que termina bien y hace algo equivocado, como borrar o transformar datos de forma incorrecta.

> En SQLite (desarrollo y tests) algunos cambios de esquema no son transaccionales del todo. Por eso el ensayo de la §4 se hace sobre PostgreSQL.

---

## 2. Procedimiento recomendado

```
1. Respaldo            → copia de la base real en un archivo (§3)
2. Ensayo              → la migración sobre una COPIA de los datos, en otro PostgreSQL (§4)
3. Aplicación real     → reconstruir la web; migra sola al arrancar (§5)
4. Verificación        → logs + API + consulta a la base (§5)
5. Si algo salió mal   → volver atrás (§6)
```

Ni el respaldo ni el ensayo modifican la base real: el respaldo solo la lee y el ensayo trabaja en un contenedor aparte. Solo el paso 3 la modifica.

---

## 3. Respaldo de la base real

### 3.1. Crear el respaldo
```bash
mkdir -p ~/respaldos
RESPALDO=~/respaldos/hemeroteca_$(date +%F_%H%M).dump
docker compose exec -T db pg_dump -U hemeroteca -d hemeroteca -Fc > "$RESPALDO"
echo "$RESPALDO"
```
- `pg_dump` copia **todo**: tablas, datos, índices y también `alembic_version`. Así, al restaurar, la base vuelve a su versión de esquema.
- `-Fc` es el formato propio de PostgreSQL: comprimido y restaurable con `pg_restore`.
- Se puede hacer **con la web funcionando**: `pg_dump` toma una foto consistente de la base sin frenarla.
- Los respaldos van a `~/respaldos`, **fuera del repositorio**, para que nunca terminen en Git.

### 3.2. Verificar que el respaldo sirve
Un respaldo que no se verificó no es un respaldo:
```bash
ls -lh "$RESPALDO"                                                   # no puede pesar 0 bytes
docker compose exec -T db pg_restore -l < "$RESPALDO" | grep "TABLE DATA"
```
Tienen que aparecer las tablas con datos: `publicaciones`, `ejemplares`, `fuentes_publicacion`, `anios_remotos`, `fasciculos_remotos`, `trabajos_descarga` y `alembic_version`.

### 3.3. Copia fuera del servidor
Si el disco del servidor falla, el respaldo en `~/respaldos` se pierde junto con la base. Para los respaldos importantes, copiá el archivo a otro lugar. Por ejemplo, a Windows:
```bash
cp "$RESPALDO" /mnt/c/Users/<usuario>/Documents/respaldos-hemeroteca/
```

---

## 4. Ensayo: la migración sobre una copia de los datos

Se levanta un **PostgreSQL descartable** en otro contenedor (`pg-prueba`), se cargan ahí los datos del respaldo y se aplica la migración. Así se ve qué va a pasar con los datos reales sin tocarlos.

### 4.1. Levantar el PostgreSQL de prueba
Se usa la **misma versión** que la base real (`postgres:16-alpine`) y otro puerto (5433), para no chocar con nada:
```bash
docker run -d --name pg-prueba \
  -e POSTGRES_USER=hemeroteca -e POSTGRES_PASSWORD=prueba -e POSTGRES_DB=hemeroteca \
  -p 5433:5432 postgres:16-alpine

until docker exec pg-prueba pg_isready -U hemeroteca -q; do sleep 1; done; echo "listo"
```

### 4.2. Cargar la copia de los datos
```bash
docker exec -i pg-prueba pg_restore -U hemeroteca -d hemeroteca --no-owner < "$RESPALDO"

# Comprobar: misma versión y misma cantidad de publicaciones que la base real
docker exec pg-prueba psql -U hemeroteca -d hemeroteca -c "SELECT version_num FROM alembic_version;"
docker exec pg-prueba psql -U hemeroteca -d hemeroteca -c "SELECT count(*) FROM publicaciones;"
```

### 4.3. Aplicar la migración sobre la copia
Con el **código nuevo** del repositorio (el entorno `.venv` de WSL):
```bash
URL_PRUEBA=postgresql+psycopg://hemeroteca:prueba@localhost:5433/hemeroteca
.venv/bin/python -c "from app import db; db.configurar('$URL_PRUEBA'); db.migrar(); print('migración aplicada')"
```

### 4.4. Revisar el resultado
```bash
# La versión tiene que ser la nueva
docker exec pg-prueba psql -U hemeroteca -d hemeroteca -c "SELECT version_num FROM alembic_version;"

# Los datos que agrega la migración (en la 0003: el código de cada publicación)
docker exec pg-prueba psql -U hemeroteca -d hemeroteca -c "SELECT slug, codigo FROM publicaciones ORDER BY id;"

# Que no se haya perdido nada: comparar con la base real
for t in publicaciones ejemplares fuentes_publicacion fasciculos_remotos; do
  real=$(docker compose exec -T db psql -U hemeroteca -d hemeroteca -At -c "SELECT count(*) FROM $t")
  copia=$(docker exec pg-prueba psql -U hemeroteca -d hemeroteca -At -c "SELECT count(*) FROM $t")
  echo "$t: real=$real copia=$copia"
done
```
✅ El ensayo salió bien si la versión es la nueva, los datos nuevos son los esperados y las cantidades coinciden.

### 4.5. (Opcional) Probar también la vuelta atrás
Así se sabe que el plan de la §6.2 funciona:
```bash
.venv/bin/python - <<EOF
from alembic import command
from app import db
eng = db.configurar("$URL_PRUEBA")
cfg = db._config_alembic()
with eng.begin() as c:
    cfg.attributes["connection"] = c
    command.downgrade(cfg, "0002")
print("vuelta a 0002")
EOF
docker exec pg-prueba psql -U hemeroteca -d hemeroteca -c "SELECT version_num FROM alembic_version;"
```

### 4.6. (Opcional) Todos los tests sobre PostgreSQL
Los tests usan SQLite por defecto. Para correrlos sobre PostgreSQL, usá una **base vacía nueva**:
```bash
docker exec pg-prueba createdb -U hemeroteca hemeroteca_test
TEST_DATABASE_URL=postgresql+psycopg://hemeroteca:prueba@localhost:5433/hemeroteca_test .venv/bin/python -m pytest
```
> ⚠️ **Nunca** apuntes `TEST_DATABASE_URL` a la base real ni a la copia del ensayo: **los tests borran todas las tablas** antes de empezar.

### 4.7. Borrar el entorno de prueba
```bash
docker rm -f pg-prueba
```
No deja nada: el contenedor se crea sin volumen, así que sus datos desaparecen con él.

---

## 5. Aplicar la migración en la base real

Solo después de un ensayo exitoso y con un respaldo **recién hecho** (§3):

```bash
# 1. Respaldo justo antes (si pasó tiempo desde el ensayo, hay datos nuevos)
RESPALDO=~/respaldos/hemeroteca_$(date +%F_%H%M)_antes_de_migrar.dump
docker compose exec -T db pg_dump -U hemeroteca -d hemeroteca -Fc > "$RESPALDO" && ls -lh "$RESPALDO"

# 2. Reconstruir y arrancar la web: migra sola al iniciar
docker compose up -d --build

# 3. Verificar
docker compose ps                                  # web: "healthy" (puede tardar unos segundos)
docker compose logs web | tail -30                 # sin errores de Alembic ni "Traceback"
docker compose exec -T db psql -U hemeroteca -d hemeroteca -c "SELECT version_num FROM alembic_version;"
```

Verificación específica de la `0003`:
```bash
curl -s localhost:8000/api/publicaciones | python3 -c "import sys, json; [print(p['slug'], '→', p['codigo']) for p in json.load(sys.stdin)]"
```

---

## 6. Si algo salió mal: volver atrás

### 6.1. La web no arranca después de migrar
Mirá el error:
```bash
docker compose logs web | grep -A 20 -i "error\|traceback"
```
Si falló **la migración**, PostgreSQL ya deshizo todo (§1.3): la base sigue en la versión anterior y con sus datos. Para que la web vuelva a funcionar, volvé al código anterior y reconstruí:
```bash
git stash                     # o: git checkout <commit anterior> -- app/
docker compose up -d --build
```

### 6.2. La migración se aplicó pero hay que deshacerla (downgrade)
Vuelve el **esquema** una versión atrás usando el `downgrade()` de la migración. **Primero hay que volver al código anterior.** Si no, la web arranca, migra de nuevo hacia adelante y además espera la columna que se borró.

El `alembic.ini` no está dentro de la imagen de Docker, así que el downgrade se hace con Python dentro de un contenedor temporal con la imagen **nueva** (la que tiene la migración):
```bash
docker compose stop web
docker compose run --rm --no-deps web python -c "
from alembic import command
from app import db
from app.config import config
eng = db.configurar(config.database_url)
cfg = db._config_alembic()
with eng.begin() as c:
    cfg.attributes['connection'] = c
    command.downgrade(cfg, '0002')
print('vuelta a 0002')
"
git stash                     # volver al código anterior
docker compose up -d --build
```
> El downgrade **borra lo que agregó la migración**. En la `0003`, los códigos asignados se pierden (se vuelven a generar si después se migra de nuevo). Si un administrador había corregido códigos a mano, esas correcciones también se pierden.

### 6.3. Restaurar el respaldo completo (última opción)
Deja la base **exactamente como estaba al momento del respaldo**. ⚠️ **Se pierde todo lo que cambió después** (ejemplares subidos, descargas, etc.):
```bash
docker compose stop web
docker compose exec -T db pg_restore -U hemeroteca -d hemeroteca --clean --if-exists --no-owner < ~/respaldos/<archivo>.dump
git stash                     # volver al código anterior
docker compose up -d --build
```
`--clean --if-exists` borra cada tabla antes de recrearla con los datos del respaldo.

---

## 7. Crear una migración nueva (para quien programa)

1. Cambiar el modelo en `app/modelos.py`.
2. Generar el archivo comparando el modelo con una base temporal ya actualizada (nunca con la base real):
   ```bash
   DATABASE_URL=sqlite:///tmp/mig.db .venv/bin/alembic upgrade head
   DATABASE_URL=sqlite:///tmp/mig.db .venv/bin/alembic revision --autogenerate -m "describir el cambio"
   ```
3. **Revisar el archivo generado** en `app/migraciones/versions/`. Alembic no adivina todo:
   - **Columna obligatoria en una tabla con datos:** agregarla primero como opcional (`nullable=True`), completar los valores y recién después hacerla obligatoria. Es lo que hace la `0003`.
   - **Renombrar una columna:** Alembic lo ve como «borrar una y crear otra», y eso **pierde los datos**. Hay que escribirlo a mano con `alter_column(..., new_column_name=...)`.
   - **Lógica de la app dentro de la migración:** copiarla dentro del archivo en lugar de importarla, para que la migración siga dando el mismo resultado aunque esa lógica cambie más adelante (ver `_codigo` en la `0003`).
4. Escribir `downgrade()`.
5. Correr los tests. `tests/test_migraciones.py` falla si el modelo y las migraciones no coinciden.
6. Ensayar sobre una copia de los datos reales (§4) antes de aplicarla.

---

## 8. Resumen rápido

```bash
cd ~/Repositorio/api-hemeroteca-digital-mm

# Respaldo
RESPALDO=~/respaldos/hemeroteca_$(date +%F_%H%M).dump
docker compose exec -T db pg_dump -U hemeroteca -d hemeroteca -Fc > "$RESPALDO"

# Ensayo
docker run -d --name pg-prueba -e POSTGRES_USER=hemeroteca -e POSTGRES_PASSWORD=prueba -e POSTGRES_DB=hemeroteca -p 5433:5432 postgres:16-alpine
until docker exec pg-prueba pg_isready -U hemeroteca -q; do sleep 1; done
docker exec -i pg-prueba pg_restore -U hemeroteca -d hemeroteca --no-owner < "$RESPALDO"
.venv/bin/python -c "from app import db; db.configurar('postgresql+psycopg://hemeroteca:prueba@localhost:5433/hemeroteca'); db.migrar()"
docker exec pg-prueba psql -U hemeroteca -d hemeroteca -c "SELECT version_num FROM alembic_version;"
docker rm -f pg-prueba

# Aplicar (con respaldo recién hecho)
docker compose up -d --build && docker compose logs web | tail -30
```
