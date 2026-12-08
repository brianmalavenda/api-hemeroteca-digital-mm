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
3. En la ficha (local o remota) se ven los años y meses, y un calendario por día:
   ✓ en biblioteca · ⬇ disponible para descargar · ⚠ solo en biblioteca.
4. "Descargar faltantes" (del año, del mes o de los días elegidos) crea un trabajo en la cola.
   El worker baja solo lo que falta, con una pausa entre descargas, y actualiza el catálogo.
   Los trabajos se guardan en la base y se retoman si el servidor se reinicia.

## Estructura

```
app/
  main.py              arma FastAPI, inicializa la base y arranca el worker
  config.py            configuración por variables de entorno
  db.py, modelos.py    SQLAlchemy: publicaciones, fuentes, ejemplares, caché remota, trabajos
  fuentes/             sitios de descarga (interfaz Fuente + HemerotecaBN)
  servicios/           catálogo, inventario del disco, caché remota, cola de descargas, carga inicial
  routers/             /api/consulta, /api/publicaciones, /api/fuentes, /api/descargas
static/                frontend (HTML + JS sin framework)
tests/
```

Una publicación tiene un único `slug`, que es el nombre de su carpeta en `download/`
(p. ej. `el_nacional`), y se vincula con la fuente por id de sistema (`001186482`) y slug remoto (`nacional`).
Los PDFs se guardan como `download/{slug}/{AAAA}/{MM}/{slug}_{AAAAMMDD}_N{edicion}.pdf`. La edición
se toma tal cual la publica la Hemeroteca, con 4 o 5 dígitos según el diario. También se reconocen los
archivos viejos sin número de edición (`{slug}_{AAAAMMDD}.pdf`).

### Agregar otro sitio de descarga

Implementar la interfaz `Fuente` de `app/fuentes/base.py` (`buscar`, `anios_disponibles`, `fasciculos`,
`descargar`, `url_publicacion`) y registrarla en `app/fuentes/registro.py`. El catálogo, las propuestas
de búsqueda, la cola y el frontend la toman automáticamente.

## API principal

| Endpoint | Uso |
|---|---|
| `GET /api/consulta?q=&anio=&mes=` | Búsqueda en el catálogo local, con `propuesta` si falta algo |
| `GET /api/publicaciones/{slug}` | Ficha y años |
| `GET /api/publicaciones/{slug}/anios/{anio}` | Resumen por mes: en biblioteca, en la fuente, faltantes |
| `GET /api/publicaciones/{slug}/anios/{anio}/meses/{mes}` | Estado de cada día |
| `GET /api/fuentes/{fuente}/buscar?q=` | Buscar en el sitio externo |
| `GET /api/fuentes/{fuente}/publicaciones/{id}/anios[/{anio}]` | Años o fascículos en el sitio externo |
| `POST /api/descargas` | `{slug \| id_remoto, anio, mes?, dias?}` crea un trabajo |
| `GET /api/descargas[/{id}]` | Cola y progreso |
| `POST /api/catalogo/sincronizar` | Volver a escanear la carpeta de PDFs |
