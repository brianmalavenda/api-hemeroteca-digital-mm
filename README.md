# Hemeroteca EDM

Web para consultar el **catálogo de existencias** de la biblioteca (qué fascículos de cada diario
ya están descargados) y, si falta una publicación o un año/mes, **buscarlo en otro sitio y
descargarlo** desde la misma página. Por ahora el único sitio de descarga es la
[Hemeroteca Digital de la BN](https://hemerotecadigital.bn.gob.ar/).

## Levantarlo con Docker

```bash
cp .env.example .env        # ajustar clave de la base, puerto y carpeta de PDFs
docker compose up -d --build
# http://localhost:8000      (API documentada en /docs)
```

- `db`: PostgreSQL 16 con el catálogo, en el volumen `pgdata`.
- `web`: FastAPI + frontend. Monta la carpeta de PDFs del host (`DESCARGAS_HOST`) en `/download`.
  El contenedor corre con uid 1000: esa carpeta tiene que poder escribirla ese usuario.

Al arrancar, la app crea las tablas, importa `sistemaDiarios.json` y la caché vieja `cache/*/*.json`
(solo lo que falte) y escanea `/download` para registrar los PDFs existentes.

Copia de seguridad y restauración de la base:

```bash
docker compose exec db pg_dump -U hemeroteca hemeroteca > catalogo.sql
docker compose exec -T db psql -U hemeroteca hemeroteca < catalogo.sql
```

El catálogo también se puede reconstruir desde los PDFs con `POST /api/catalogo/sincronizar`.

## Desarrollo sin Docker

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/uvicorn app.main:app --reload     # usa SQLite en ./hemeroteca.db
.venv/bin/pytest                            # tests (SQLite)
TEST_DATABASE_URL=postgresql+psycopg://usuario:clave@localhost:5432/hemeroteca_test .venv/bin/pytest
```

Los tests no usan la red: el scraping se prueba con HTML real guardado en `tests/fixtures/`, y el
frontend con `node` (`tests/frontend_smoke.mjs`; se saltea si node no está instalado).

## Cómo se usa

1. Buscar una publicación por nombre, con año y mes opcionales. La búsqueda es sobre el catálogo local.
2. Si la publicación no está, o no tiene ejemplares del año/mes pedido, se propone buscarla en la
   Hemeroteca Digital. Si ya está vinculada con la Hemeroteca se va directo a su ficha remota.
3. La ficha de una publicación tiene dos pestañas:
   - **Existencias consolidadas:** años × meses con los días cubiertos, juntando todas las fuentes, y un
     calendario que indica de qué fuente es cada día. Sirve para ver huecos de un vistazo.
   - **Comparar con la fuente:** años, meses y un calendario por día: ✓ en biblioteca · ⬇ disponible
     para descargar · ⚠ solo en biblioteca · SUP suplemento.
4. **Cobertura por fecha** (menú principal): junta todas las publicaciones y muestra qué días tienen
   alguna edición, cuál los cubre y qué días no cubre ninguna.
5. "Descargar faltantes" (del año, del mes o de los días elegidos) crea un trabajo en la cola.
   El worker baja solo lo que falta, con una pausa entre descargas, y actualiza el catálogo.
   Los trabajos se guardan en la base y se retoman si el servidor se reinicia.

## Estructura

```
app/
  main.py              arma FastAPI, inicializa la base y arranca el worker
  config.py            configuración por variables de entorno
  db.py, modelos.py    SQLAlchemy: publicaciones, fuentes, ejemplares, caché remota, trabajos
  seguridad.py         permiso de administración (CLAVE_ADMIN, provisorio hasta el login con roles)
  fuentes/             motores de descarga (interfaz Fuente + HemerotecaBN) y registro de fuentes activas
  servicios/           catálogo, inventario del disco, caché remota, cola de descargas, carga inicial,
                       administración de fuentes
  routers/             /api/consulta, /api/publicaciones, /api/fuentes, /api/descargas, /api/admin/fuentes
static/                frontend (HTML + JS sin framework)
tests/
```

Una publicación tiene un único `slug`, que es el nombre de su carpeta en `download/`
(p. ej. `el_nacional`), y se vincula con la fuente por id de sistema (`001186482`) y slug remoto (`nacional`).
Los PDFs se guardan como `download/{slug}/{AAAA}/{MM}/{slug}_{AAAAMMDD}_N{edicion}.pdf`. La edición
se toma tal cual la publica la Hemeroteca, con 4 o 5 dígitos según el diario. También se reconocen los
archivos viejos sin número de edición (`{slug}_{AAAAMMDD}.pdf`).

### Fuentes de descarga (administración)

Los sitios donde se buscan y descargan publicaciones se administran desde la solapa **Fuentes** de la web
(`/api/admin/fuentes`) y se guardan en la tabla `fuentes`. La primera vez se carga sola la Hemeroteca Digital BN
(con `HEMEROTECA_URL` y `VERIFICAR_SSL`); después manda lo que esté en la base.

- **Agregar:** nombre, dirección, plataforma (motor), sigla e id opcionales. Queda activa en el momento, sin
  reiniciar: aparece en las propuestas de "buscar en otro sitio" y en la cola de descargas.
- **Probar:** hace una búsqueda real en el sitio para comprobar que responde y que el motor lo entiende.
- **Editar:** nombre, sigla, dirección y verificación SSL. El id y el motor quedan fijos, porque los usan los
  vínculos de las publicaciones y los ejemplares ya descargados.
- **Desactivar:** deja de ofrecerse para buscar y descargar, pero lo ya descargado conserva su origen (nombre y
  sigla en existencias y cobertura). Solo se puede **borrar** una fuente que nunca se usó.

Es una sección de administración. Mientras no exista el login con roles, la protege `CLAVE_ADMIN` del `.env`
(`Authorization: Bearer`, la web la pide al entrar a la solapa). Vacía = abierta, solo para desarrollo: al
arrancar queda un aviso en el log. **En QA y producción hay que configurarla.**

### Agregar otra plataforma (motor)

Un sitio que usa una plataforma ya conocida se agrega desde la web. Para una plataforma nueva hay que programar
su motor: implementar la interfaz `Fuente` de `app/fuentes/base.py` (`buscar`, `anios_disponibles`, `fasciculos`,
`descargar`, `url_publicacion`) y sumarlo a `MOTORES` en `app/fuentes/motores.py`. Desde ese momento aparece
en la lista de plataformas de la administración.

## API principal

| Endpoint | Uso |
|---|---|
| `GET /api/consulta?q=&anio=&mes=` | Búsqueda en el catálogo local, con `propuesta` si falta algo |
| `GET /api/publicaciones[?q=]` | Catálogo: `slug`, **`codigo`**, `nombre`, ejemplares, fuentes |
| `PATCH /api/publicaciones/{slug}/codigo` | `{codigo}` corrige el código de archivo (requiere clave) |
| `GET /api/publicaciones/{slug}` | Ficha y años |
| `GET /api/publicaciones/{slug}/anios/{anio}` | Resumen por mes: en biblioteca, en la fuente, faltantes |
| `GET /api/publicaciones/{slug}/anios/{anio}/meses/{mes}` | Estado de cada día |
| `GET /api/fuentes/{fuente}/buscar?q=` | Buscar en el sitio externo |
| `GET /api/fuentes/{fuente}/publicaciones/{id}/anios[/{anio}]` | Años o fascículos en el sitio externo |
| `POST /api/descargas` | `{slug \| id_remoto, anio, mes?, dias?}` crea un trabajo |
| `GET /api/descargas[/{id}]` | Cola y progreso |
| `GET /api/publicaciones/{slug}/existencias[/{anio}/{mes}]` | Existencias consolidadas de todas las fuentes, con totales |
| `GET /api/cobertura[?publicaciones=a,b]` | Cobertura general: días cubiertos por alguna publicación |
| `GET /api/cobertura/{anio}/{mes}` | Qué publicaciones cubren cada día del mes |
| `POST /api/catalogo/sincronizar` | Volver a escanear la carpeta de PDFs |
| `GET /api/publicaciones/{slug}/ejemplares[?desde=&hasta=]` | Ejemplares que ya están, con su fuente |
| `PUT /api/publicaciones/{slug}/ejemplares/{AAAA-MM-DD}[?edicion=&nombre=]` | Subir un PDF digitalizado por nosotros (requiere clave) |
| `GET /api/fuentes` | Fuentes activas (donde se puede buscar y descargar) |
| `GET/POST /api/admin/fuentes` | Administración: listar todas o agregar una (`CLAVE_ADMIN`) |
| `PATCH/DELETE /api/admin/fuentes/{id}` | Editar, activar/desactivar o borrar una fuente sin uso (`CLAVE_ADMIN`) |
| `POST /api/admin/fuentes/{id}/probar` | `{consulta}` prueba la búsqueda en el sitio (`CLAVE_ADMIN`) |
| `GET /api/admin/fuentes/motores` | Plataformas que la app sabe leer (`CLAVE_ADMIN`) |

## Código de cada publicación (nomenclatura unificada)

Cada publicación tiene un **`codigo`** (por ejemplo, `ElNacional`). Es el nombre que usan las otras apps
(la app de fotos y el Digitalizador) en sus archivos y carpetas:
`ElNacional_18530514_M_p01_1-1_0102.jpg`, `Capturas/ElNacional/1853/05/14/`.

- La web es la fuente de verdad: las apps lo toman de `GET /api/publicaciones` y no lo escriben a mano.
- Solo letras y números, de 2 a 30. Sin `_`, porque en los nombres de archivo `_` separa los parámetros
  (por eso no sirve el `slug`, que es `el_nacional`).
- Es único **sin distinguir mayúsculas** (`ElNacional` y `ELNACIONAL` chocarían en Windows).
- Se asigna solo al crear la publicación, a partir del nombre (`El Nacional : periódico` → `ElNacional`; si
  ya existe, `ElNacional2`). Las publicaciones que ya existían lo recibieron con la migración `0003`.
- Se corrige con `PATCH /api/publicaciones/{slug}/codigo` (clave de carga, hasta que exista el login con
  roles). ⚠️ Los archivos ya nombrados con el código anterior no cambian: corregirlo antes de empezar a
  fotografiar esa publicación.

## Conexión con el Digitalizador (app de escritorio)

El Digitalizador (la app de Windows con la que digitalizamos lo que no está en ningún sitio) usa esta API
en su pantalla **Hemeroteca web**:

- **Cobertura por fecha:** la misma tabla de años × meses y el detalle por día que la página de la web
  (`/api/cobertura`), para elegir qué años o meses digitalizar. No necesita clave.
- **Subir digitalizados:** sube los PDF del día que arma su Nomenclador (`Diario_AAAAMMDD.pdf`). Antes compara
  con `GET …/ejemplares` y solo sube los días nuevos. Cada uno queda con la fuente **Digitalización propia**
  (sigla DIG) y aparece en las existencias y en la cobertura.

La carga se habilita con una clave en el `.env` del servidor (vacía = deshabilitada), la misma que se escribe en
el Digitalizador:

```bash
python -c "import secrets; print(secrets.token_urlsafe(24))"   # generar una
# .env
CLAVE_CARGA=<la clave generada>
```

El PDF va en el cuerpo del `PUT` (`Content-Type: application/pdf`) con `Authorization: Bearer <CLAVE_CARGA>`.
Nunca se pisa nada: si ese día ya tiene esa edición (de cualquier fuente), responde `409` con lo que hay. Un
día sin número de edición cubre el día entero; los suplementos no chocan con la edición principal. Si la
publicación no existe, se crea solo si se manda `nombre`.

## Cambios en la base de datos

El esquema se versiona con Alembic (`app/migraciones/`) y la app aplica las migraciones al arrancar.
Para agregar una columna:

```bash
# 1. editar app/modelos.py
# 2. generar la migración (compara los modelos con una base actualizada)
DATABASE_URL=sqlite:///tmp/mig.db .venv/bin/alembic upgrade head
DATABASE_URL=sqlite:///tmp/mig.db .venv/bin/alembic revision --autogenerate -m "describir el cambio"
# 3. revisar el archivo generado en app/migraciones/versions/ y correr los tests
```

Antes de aplicar una migración en el servidor: respaldo, ensayo sobre una copia de los datos y plan para
volver atrás. Paso a paso en [GUIA_MIGRACIONES.md](GUIA_MIGRACIONES.md).

Ver el historial de cambios en `CHANGELOG.md`.
