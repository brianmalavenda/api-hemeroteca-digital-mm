# Changelog

Historial de cambios del proyecto. Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/).
Las fechas son AAAA-MM-DD.

## [2.0.0] - 2026-12-08

Pasa de ser una API de descarga a una web de **catálogo de existencias** con descarga desde fuentes
externas (por ahora solo la Hemeroteca Digital BN). Plan de origen: `iteracion_1.md`.

### Agregado
- **Catálogo en base de datos** (SQLAlchemy). PostgreSQL 16 en Docker y SQLite para desarrollo y tests.
  Tablas: `publicaciones`, `fuentes_publicacion`, `ejemplares`, `anios_remotos`, `fasciculos_remotos`
  y `trabajos_descarga`.
- **Carga inicial idempotente** en cada arranque: importa `sistemaDiarios.json`, los JSON de
  `cache/{slug_remoto}/{anio}.json` y escanea `download/`.
- **Búsqueda sobre el catálogo local** (`GET /api/consulta?q=&anio=&mes=`), sin distinguir tildes ni
  mayúsculas. Si la publicación no existe, o no tiene ejemplares del año o mes pedido, devuelve una
  `propuesta` para buscarla en la Hemeroteca Digital BN. Los motivos son `sin_publicacion`, `sin_anio`,
  `sin_mes` y `sin_ejemplares`.
- **Interfaz `Fuente`** (`app/fuentes/`), que es el punto de extensión para sumar otros sitios.
  `HemerotecaBN` usa el buscador `/results`, la ficha `/collection/{id}/{slug}` y la página del año.
- **Endpoints de fuentes**: buscar, años y fascículos remotos, con caché en la base y `?refrescar=true`.
- **Cola de descargas persistente** con un solo worker y una pausa de cortesía (`PAUSA_DESCARGA`).
  Baja solo lo que falta y registra cada PDF en el catálogo. Los trabajos interrumpidos se retoman al
  reiniciar.
- **Estado por día** en el calendario: en biblioteca, disponible o solo en biblioteca. Se contemplan los
  días con varias ediciones.
- **Frontend nuevo** (HTML y JS sin framework, con router por hash): buscador, ficha con años, meses y
  calendario, búsqueda en la hemeroteca, selección de días y panel de descargas con su progreso.
- `POST /api/catalogo/sincronizar` vuelve a escanear la carpeta de PDFs.
- **Tests** (60, con pytest): scraping con HTML real en `tests/fixtures/`, inventario, carga inicial,
  API, cola, worker y un test de humo del frontend con node. Corren también contra PostgreSQL con
  `TEST_DATABASE_URL`.
- `docker-compose.yml` con los servicios `db` y `web`, más `.env.example`.

### Corregido
- Faltaba importar `HTTPException`, así que los errores terminaban en un 500 sin mensaje. Ahora hay
  respuestas 404, 400 y 422 con detalle, y un 502 cuando falla la fuente.
- `obtener_o_cargar_fasciculos` devolvía `None` si no había caché. Ahora consulta la fuente y cachea.
- `obtener_listado_por_anio` pasaba mal los argumentos.
- `procesar_mes` usaba la firma vieja de `descargar_pdf`, por lo que no andaban la descarga por año ni
  la de varios años.
- `filtrar_por_mes` tenía `"1852"` fijo en el código.
- Ediciones de 4 o 5 dígitos: ahora se usa la URL real (`data-url`) que publica la Hemeroteca.
- `static/app.js` lanzaba un `ReferenceError` (`camposValidar`) y tenía `localhost` fijo. Ahora la API
  es relativa al sitio.
- Había tres nombres para un mismo diario (`nacional`, `el_nacional` y `001186482`). Ahora hay un
  único `slug` local, vinculado a la fuente por id de sistema y slug remoto.
- Se reconocen los PDFs viejos sin número de edición (`{slug}_{AAAAMMDD}.pdf`). Cuentan como existentes
  y no se vuelven a descargar.
- `dockerignore` pasó a llamarse `.dockerignore` (sin el punto, Docker no lo leía).
- `pyproject.toml`: se agregaron `beautifulsoup4`, `sqlalchemy` y `psycopg`, y se quitaron los pins
  rotos de `pydantic-core` y `starlette`.

### Cambiado
- El código pasa a vivir en `app/`. `main.py` queda como alias, así que `uvicorn main:app` sigue
  funcionando.
- La verificación SSL vuelve a estar activa por defecto (se puede desactivar con `VERIFICAR_SSL=false`).

### Eliminado
- Los endpoints `/api/v1/descargar/*`, reemplazados por `/api/consulta`, `/api/publicaciones/*`,
  `/api/fuentes/*` y `/api/descargas`.

### Pendiente
- Migraciones de esquema: hoy las tablas se crean con `create_all`, que no modifica columnas que ya
  existen.
- Autenticación, si la web se expone fuera de la red interna.
- Qué hacer con `main_v0.py`, `test/` y `digitalizador/` (incluidos `build/` y `dist/`, que están
  versionados).

## [1.x] - hasta 2026-12

Versión anterior: API FastAPI de descarga con caché en JSON (`cache/`), el digitalizador de Windows y
un frontend con formulario de descarga. Ver el historial de git.
