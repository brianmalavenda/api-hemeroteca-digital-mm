# Iteración 1 — Plan: de API a web de descarga y consulta de existencia

## Estado actual

**Backend (`main.py`, FastAPI):** scrapea `hemerotecadigital.bn.gob.ar/collection/{id}/{slug}/year/{anio}`, guarda la lista de fascículos en `cache/{slug}/{anio}.json` y descarga a `download/{publicacion}/{anio}/{mes}/{publicacion}_{AAAAMMDD}_N{edicion}.pdf`. En `download/` hay 839 PDFs (14 GB) de 3 diarios.

**Problemas a resolver durante la migración:**

- **Falta importar `HTTPException`.** Cualquier ruta de error termina en un error 500 que no dice nada.
- **`obtener_o_cargar_fasciculos` devuelve `None` cuando no hay caché.** Por eso `/descargar/mes` solo funciona si el año ya se había listado antes.
- **`obtener_listado_por_anio` le pasa mal los argumentos** a esa misma función (le falta `diario`).
- **`procesar_mes` llama a `descargar_pdf` con la firma vieja.** Así, `/descargar/anio` y `/anios-multiples` no funcionan.
- **`filtrar_por_mes` tiene `"1852"` fijo en el código.**
- **`static/app.js` usa variables sin definir al cargar** (`camposValidar`). Lanza un `ReferenceError`, por lo que el botón de descarga nunca llega a funcionar. Además, `API_BASE` apunta fijo a localhost.
- **Hay tres nombres distintos para un mismo diario:** `nacional` en la caché (slug de la hemeroteca), `el_nacional` en `download/` y `001186482` en `sistemaDiarios.json`. Esto hay que unificar sí o sí.

## Arquitectura propuesta

```
app/
  main.py                 # arma FastAPI, monta routers y frontend
  config.py               # rutas, rate-limit, URLs (desde .env)
  modelos.py              # Publicacion, Fasciculo, EstadoDia, Trabajo
  catalogo/
    publicaciones.json    # reemplaza sistemaDiarios.json (ver abajo)
    catalogo.py           # búsqueda y carga de publicaciones
  fuentes/                # ← punto de extensión para otros sitios
    base.py               # interfaz Fuente
    hemeroteca_bn.py      # el scraping actual, refactorizado
    registro.py           # {"hemeroteca_bn": HemerotecaBN(), ...}
  existencia/             # ← punto de extensión para la API de la biblioteca
    base.py               # interfaz Inventario
    disco_local.py        # escanea download/ (lo de ahora)
    api_biblioteca.py     # stub para la API futura
  descargas/
    cola.py               # cola de trabajos persistente + 1 worker
  routers/
    publicaciones.py, calendario.py, descargas.py
static/                   # frontend
```

### Dos interfaces conectables

```python
class Fuente(Protocol):           # un sitio de descarga
    id: str; nombre: str
    def buscar(self, q: str) -> list[PublicacionRemota]: ...
    def anios_disponibles(self, pub) -> list[int]: ...
    def fasciculos(self, pub, anio) -> list[Fasciculo]: ...   # con caché
    def descargar(self, fasc, destino: Path) -> ResultadoDescarga: ...

class Inventario(Protocol):       # qué ya existe en la biblioteca
    def existentes(self, pub, anio) -> dict[date, list[str]]: ...  # fecha -> ediciones
```

Para sumar un sitio nuevo alcanza con escribir una clase `Fuente` y registrarla. Para conectar la API de la biblioteca alcanza con cambiar el `Inventario` en la configuración (`INVENTARIO=disco_local|api_biblioteca`). El resto de la app no se toca.

### Catálogo unificado (`publicaciones.json`)

```json
{ "slug": "el_nacional", "nombre": "El Nacional",
  "fuentes": [{ "fuente": "hemeroteca_bn", "id": "001186482", "slug_remoto": "nacional" }] }
```

`slug` es el nombre de carpeta en `download/`. Una misma publicación puede estar en varias fuentes, y la caché pasa a `cache/{fuente}/{slug}/{anio}.json`.

## API

| Endpoint | Uso |
|---|---|
| `GET /api/publicaciones?q=` | Buscador de la portada |
| `GET /api/publicaciones/{slug}` | Ficha, fuentes y años disponibles |
| `GET /api/publicaciones/{slug}/anios/{anio}` | Resumen por mes: disponibles, en biblioteca, faltantes |
| `GET /api/publicaciones/{slug}/anios/{anio}/meses/{mes}` | Estado de cada día |
| `POST /api/descargas` | `{slug, fuente, anio, mes?, dias?}` → crea el trabajo |
| `GET /api/descargas/{id}` y `GET /api/descargas` | Progreso y cola |

### Estado de cada día (une `Fuente` con `Inventario`)

- ✓ **en biblioteca:** ya descargado.
- ⬇ **disponible:** está en la fuente y falta en la biblioteca.
- ⚠ **solo en biblioteca:** está en la biblioteca pero no en la fuente.
- vacío: no hay edición.

También se contemplan los días con más de una edición.

## Frontend

1. **Portada `/`:** un buscador que muestra resultados como tarjetas (nombre, fuente, rango de años y un indicador de completitud).
2. **Publicación `/p/{slug}`:**
   - Un panel lateral con los años y una barra de completitud por año.
   - Al elegir un año se ven 12 meses en mini-grilla. Al elegir un mes se ve su calendario con las marcas por día.
   - Acciones: "Descargar faltantes del mes / del año" y selección de días sueltos.
   - Un panel de descargas en curso con su progreso.

No se muestran PDFs: es consulta de existencia más descarga.

## Plan por fases

1. **Base:** reestructurar en `app/` y corregir los problemas de arriba. Crear `publicaciones.json`, migrar `cache/` a la nueva ruta e implementar `HemerotecaBN` e `InventarioDiscoLocal`.
2. **API de consulta:** endpoints de publicaciones, años y meses, con el escaneo del disco cacheado por fecha de modificación.
3. **Cola de descargas:** SQLite y un único worker con pausa de cortesía. Los trabajos sobreviven a un reinicio, a diferencia de los `BackgroundTasks` actuales, que se pierden. Solo descarga lo que falta.
4. **Frontend:** portada con buscador y página de publicación con su calendario.
5. **Extensión:** stub de `api_biblioteca` y documentación de cómo agregar una fuente nueva.
6. **Despliegue:** actualizar el Dockerfile y el compose con el volumen de `cache/` y la base de la cola.

## Decisiones pendientes (con recomendación)

1. **De dónde sale la búsqueda.** Recomiendo empezar buscando en el catálogo local, más las carpetas de `download/` que no estén en él. Más adelante, `Fuente.buscar()` podría consultar el catálogo de la hemeroteca en vivo. Todavía no está verificado si la hemeroteca ofrece un listado o buscador que se pueda scrapear; se revisa en la fase 1.
2. **Frontend.** Recomiendo HTML y JS sin framework, como ahora, con un router simple. Así no hace falta un paso de compilación y sigue sirviéndolo el mismo FastAPI. La alternativa es Vue o React con Vite.
3. **Usuarios.** ¿Es de uso interno, sin login? Si se va a exponer fuera de la red, conviene al menos una autenticación básica para las descargas.
4. **`main_v0.py`, `test/` y `digitalizador/`.** Propuesta: dejar el digitalizador aparte, ya que es otra herramienta, y borrar `main_v0.py`. Además, `digitalizador/build` y `dist` están versionados y deberían ir al `.gitignore`.
