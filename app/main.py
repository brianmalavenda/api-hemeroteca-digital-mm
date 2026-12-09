"""Aplicación FastAPI: catálogo de existencias + descarga desde fuentes externas."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app import db
from app.config import RAIZ_PROYECTO, Config, config
from app.fuentes import registro
from app.fuentes.base import FuenteError
from app.routers import cobertura, descargas, ejemplares, fuentes, publicaciones
from app.servicios import inventario, semilla
from app.servicios.descargas import Worker

log = logging.getLogger("hemeroteca")


class FrontendSinCache(StaticFiles):
    """Archivos estáticos con `Cache-Control: no-cache`: el navegador revalida en cada carga (con el
    ETag la respuesta es un 304 vacío), así nunca queda un app.js viejo contra una API nueva."""

    async def get_response(self, path, scope):
        respuesta = await super().get_response(path, scope)
        respuesta.headers["Cache-Control"] = "no-cache"
        return respuesta


def inicializar(cfg: Config) -> None:
    """Crea tablas, importa los datos viejos y escanea el disco."""
    db.migrar()
    with db.SessionLocal() as s:
        semilla.cargar_sistemas(s, cfg.archivo_sistemas)
        semilla.cargar_cache_json(s, cfg.directorio_cache_json)
        semilla.reparar_fasciculos(s)
        res = inventario.escanear(s, cfg.directorio_descargas)
        log.info("Inventario: %s", vars(res))


def crear_app(cfg: Config = config) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if db.engine is None:
            db.configurar(cfg.database_url)
        if not registro.todas():
            registro.registrar_por_defecto()
        if cfg.inicializar_al_arrancar:
            inicializar(cfg)
        worker = None
        if cfg.worker_activo:
            worker = Worker(db.SessionLocal, cfg.directorio_descargas, cfg.pausa_descarga)
            worker.iniciar()
        yield
        if worker:
            worker.detener()

    app = FastAPI(
        title="API Hemeroteca Digital",
        description="Catálogo de existencias y descarga de publicaciones históricas en PDF",
        version="2.0.0",
        lifespan=lifespan,
    )
    app.state.config = cfg

    @app.exception_handler(FuenteError)
    async def _error_fuente(request: Request, exc: FuenteError):
        return JSONResponse(status_code=502, content={"detail": str(exc)})

    @app.get("/api/status")
    def status():
        return {"estado": "ok", "mensaje": "API Hemeroteca Digital activa. Ver /docs."}

    app.include_router(publicaciones.router)
    app.include_router(fuentes.router)
    app.include_router(descargas.router)
    app.include_router(cobertura.router)
    app.include_router(ejemplares.router)
    # El frontend se monta al final para que las rutas /api tengan prioridad.
    app.mount("/", FrontendSinCache(directory=RAIZ_PROYECTO / "static", html=True), name="frontend")
    return app


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("alembic.runtime.plugins").setLevel(logging.WARNING)
app = crear_app()
