# Changelog

Historial de cambios del proyecto. Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/).
Las fechas son AAAA-MM-DD.

## [Sin publicar]

### Agregado
- **Código de cada publicación** (`codigo`, por ejemplo `ElNacional`): su identificador en los nombres de
  archivo de la app de fotos y del Digitalizador (`ElNacional_18530514_M_p01_1-1_0102.jpg`).
  - Aparece en `GET /api/publicaciones` y en `GET /api/publicaciones/{slug}/ejemplares`.
  - Solo letras y números (2 a 30), único sin distinguir mayúsculas. Se asigna solo al crear la publicación,
    a partir del nombre; si choca, se agrega un número (`ElNacional2`).
  - `PATCH /api/publicaciones/{slug}/codigo` para corregirlo (clave de carga): 422 si el formato no sirve,
    409 si ya lo usa otra publicación.
  - Migración `0003`: asigna el código a las publicaciones que ya existían.
- **Administración de fuentes de descarga** (solapa **Fuentes**, `/api/admin/fuentes`): los sitios donde se
  buscan publicaciones para descargar dejan de estar fijos en el código.
  - Agregar un sitio (nombre, dirección, plataforma, sigla e id opcionales), editarlo, desactivarlo, borrarlo
    si nunca se usó, y **Probar** con una búsqueda real. Los cambios valen en el momento, sin reiniciar.
  - Cada fuente usa un **motor** (`app/fuentes/motores.py`): hoy, la plataforma de la Hemeroteca Digital BN.
    Una plataforma nueva necesita su motor en código.
  - Una fuente desactivada no se ofrece para buscar ni descargar, pero lo ya descargado conserva su nombre y
    sigla en existencias y cobertura. La ficha de una publicación vinculada a una fuente desactivada ofrece
    buscarla en las activas.
  - Protegida con `CLAVE_ADMIN` (`Authorization: Bearer`; la web la pide al entrar). Vacía = abierta, solo para
    desarrollo, con aviso en el log. Es provisoria hasta el login con roles de administrador.
  - Migración `0004`: tabla `fuentes`. Al arrancar por primera vez se carga la Hemeroteca Digital BN con
    `HEMEROTECA_URL` y `VERIFICAR_SSL`; desde entonces esas variables ya no la cambian.

### Corregido
- **Años de la fuente que aparecían sin fascículos** (p. ej. *El Nacional Argentino*, 1852–1860): no se ofrecía
  descargar nada aunque la Hemeroteca BN los tuviera. Si el vínculo con la fuente no tenía guardado el slug del
  sitio, se pedía `/collection/{id}/-/year/{anio}`, que el sitio redirige a la ficha general, y el año quedaba
  en la caché con 0 fascículos.
  - `HemerotecaBN.slug_real()` averigua el slug a partir de la redirección o de los enlaces a los años, y
    `fasciculos()` lo usa cuando no lo conoce.
  - El vínculo guarda el slug la primera vez que se consulta la fuente.
  - Un año que la caché tiene sin fascículos se vuelve a consultar, así se corrigen solos los años ya guardados.

## [2.3.0] - 2026-12-08

### Agregado
- **Carga de ejemplares digitalizados por nosotros**, para el Digitalizador (la app de escritorio):
  `PUT /api/publicaciones/{slug}/ejemplares/{AAAA-MM-DD}` con el PDF en el cuerpo.
  - Se guarda en `download/` con el mismo esquema que las descargas y queda con la fuente nueva
    **Digitalización propia** (sigla DIG), visible en existencias y cobertura.
  - No pisa nada: si ese día ya tiene esa edición, de cualquier fuente, responde 409 con lo que hay.
  - Valida que sea un PDF y su tamaño (`MAX_MB_CARGA`, 500 MB por defecto). Se escribe en un `.part`, así
    un corte no deja archivos a medias.
  - Si la publicación no existe, se crea solo si se manda `nombre`.
  - Se protege con la clave `CLAVE_CARGA` del `.env` (`Authorization: Bearer`). Sin clave, la carga está
    deshabilitada (503). Es provisorio hasta el módulo de autenticación (ver `iteracion_2.md`).
- `GET /api/publicaciones/{slug}/ejemplares?desde=&hasta=`: los ejemplares que ya están, con su fuente,
  para comparar antes de subir.
- El Digitalizador consulta `/api/cobertura` para mostrar la tabla de "Cobertura por fecha" (ver README).

### Corregido
- Un ejemplar sin número de edición se guardaba como `slug_AAAAMMDD_N.pdf`, un nombre que el escaneo
  del disco no reconoce. Ahora se guarda como `slug_AAAAMMDD.pdf`.

## [2.2.1] - 2026-12-08

### Corregido
- **"0/undefined" y "NaN%" en la tabla de existencias, y menú que no aparecía.** El navegador seguía
  usando el `app.js` y el `index.html` en caché de la 2.1.0 contra la API 2.2.0 (que renombró
  `dias_mes`/`dias_anio` a `dias`), porque el frontend se servía sin `Cache-Control`. Ahora se sirve con
  `Cache-Control: no-cache`: el navegador revalida en cada carga y, si el archivo no cambió, recibe un
  304 vacío.

### Cambiado
- **El menú principal pasa a ser solapas** pegadas al borde superior del panel, con la estética de la
  página. En "Cobertura por fecha" se oculta el buscador del catálogo, así que funciona como una página
  propia.
- En los calendarios, los días cubiertos y los huecos tienen más contraste: verde claro, y rojo claro
  con borde punteado.
- La cabecera de "Cobertura por fecha" (explicación, filtro de publicaciones, totales y leyenda) va en
  un recuadro azul, como el buscador del catálogo, para que contraste con la tabla que sigue sobre el
  fondo amarillo.

## [2.2.0] - 2026-12-08

### Agregado
- **Página "Cobertura por fecha"**, en el nuevo menú principal (`#/cobertura`). Junta todas las
  publicaciones y muestra qué días tienen al menos una edición, qué publicación los cubre (puede ser
  más de una) y qué años, meses y días no cubre ninguna.
  - Una matriz de años × meses con totales, y el aporte de cada publicación en el detalle de cada celda.
  - Un calendario del mes con la sigla y el color de cada publicación por día, que lleva a la ficha de
    esa publicación.
  - Un filtro para calcular la cobertura solo con las publicaciones elegidas.
  - Endpoints: `GET /api/cobertura[?publicaciones=a,b]` y `GET /api/cobertura/{anio}/{mes}`.
- **Totales absolutos** en las existencias de cada publicación: días cubiertos sobre días, ediciones y
  porcentaje por año, y una fila de total general con días cubiertos, días sin existencia, días de todos
  los años, ediciones y suplementos. Ejemplo real: *La Nación* tiene 271 días en 1870 y 414 de 1.096
  días en total (37,8%).
- Las siglas de las publicaciones se generan solas: LN, EN, LNA, etc.

### Cambiado
- `GET /api/fuentes/{fuente}/publicaciones/{id}/anios/{anio}` **ya no modifica el catálogo**. Antes
  vinculaba la publicación al consultarla; ahora la vincula solo `POST /api/descargas`. Si la
  publicación ya está vinculada, el listado se sigue guardando en la caché de la fuente. La respuesta
  pasa de `publicacion` a `en_catalogo` (null si no está), y agrega `suplementos_faltantes` y
  `principal` en cada fascículo.
- Las existencias por publicación usan el mismo cálculo que la cobertura general
  (`app/servicios/cobertura.py`). Los campos `dias_mes` y `dias_anio` de la matriz pasan a llamarse
  `dias`, y se agregan `ediciones`, `suplementos`, `porcentaje` y `totales`.
- En la vista de la fuente, los suplementos se marcan con "SUP" y se cuentan aparte en el botón de
  descarga.

## [2.1.0] - 2026-12-08

### Agregado
- **Vista de existencias consolidadas** por publicación (pestaña "Existencias consolidadas", que pasa a
  ser la vista por defecto desde el buscador). No se compara con ninguna fuente: junta todo lo que hay
  en la biblioteca, venga de donde venga.
  - Una matriz de años × meses con días cubiertos sobre días del mes, coloreada según la cobertura.
    Incluye los años intermedios sin ningún ejemplar, para que se vean los huecos.
  - Un calendario del mes que muestra, en cada día, la fuente de cada ejemplar (sigla y color por
    fuente; "?" si no se sabe) y la lista de días sin existencia.
  - Endpoints: `GET /api/publicaciones/{slug}/existencias` y `.../existencias/{anio}/{mes}`.
- **Fuente de cada ejemplar** (columna `ejemplares.fuente`). Se guarda al descargar. Para los PDFs que
  ya estaban en disco se infiere cuando coinciden con un fascículo listado por la fuente; si no, queda
  como desconocida.
- **Soporte de suplementos y otras piezas con sufijo** (`N00241SUP`, `Ant`), en el scraper, el
  inventario y los nombres de archivo (`{slug}_{AAAAMMDD}_N00241SUP.pdf`). Los suplementos no cuentan
  como días faltantes: se muestran aparte (`suplementos_faltantes` y la marca "SUP" en el calendario).
- **Migraciones con Alembic** (`app/migraciones/`). La app migra sola al arrancar. Una base creada por la
  2.0.0 se adopta (se marca como 0001) y se actualiza sin perder datos. Un test falla si se cambia un
  modelo sin crear su migración. El README explica cómo crear una migración nueva.

### Corregido
- **Se proponía descargar días que ya estaban en la biblioteca, y la descarga fallaba con "No se obtuvo
  un PDF (HTTP 200, text/html)".** La versión 1.x guardaba los suplementos con la edición inventada
  `00001` y una URL inexistente, y la 2.0.0 importó esa caché tal cual. En la base real había 16
  entradas así: 15 suplementos de *La Nación* y *La Nación Argentina*, y una pieza "Ant" de 1856 de
  *El Nacional*.
  - La caché vieja ahora se lee desde el nombre del fascículo y la URL se reconstruye.
  - Al arrancar se reparan las entradas ya importadas: se corrigen o, si no se pueden, se borran.
  - El scraper ya no descarta en silencio los suplementos.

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
