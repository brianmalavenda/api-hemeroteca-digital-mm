"""Ejemplares de una publicación: listarlos y subir los digitalizados por nosotros (Digitalizador)."""
import secrets
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.db import get_session
from app.servicios import carga, catalogo

router = APIRouter(prefix="/api/publicaciones", tags=["ejemplares"])


def requiere_clave_carga(request: Request) -> None:
    """La carga solo se acepta con `Authorization: Bearer <CLAVE_CARGA>`.

    Es provisorio: cuando exista el módulo de autenticación, esta dependencia pasa a pedir un usuario
    con permiso de carga (o un token de servicio) y el endpoint no cambia."""
    clave = request.app.state.config.clave_carga
    if not clave:
        raise HTTPException(status_code=503, detail="La carga de ejemplares está deshabilitada "
                                                    "(falta configurar CLAVE_CARGA en el servidor)")
    tipo, _, recibida = request.headers.get("authorization", "").partition(" ")
    if tipo.lower() != "bearer" or not secrets.compare_digest(recibida.strip().encode(), clave.encode()):
        raise HTTPException(status_code=401, detail="Clave de carga incorrecta",
                            headers={"WWW-Authenticate": "Bearer"})


@router.get("/{slug}/ejemplares")
def listar(
    slug: str,
    desde: date | None = Query(None, description="AAAA-MM-DD"),
    hasta: date | None = Query(None, description="AAAA-MM-DD"),
    session: Session = Depends(get_session),
):
    """Ejemplares que ya están en la hemeroteca, con su fuente. Sirve para ver qué falta antes de subir."""
    pub = catalogo.obtener_publicacion(session, slug)
    if pub is None:
        raise HTTPException(status_code=404, detail=f"La publicación «{slug}» no está en el catálogo")
    return {"slug": pub.slug, "codigo": pub.codigo, "nombre": pub.nombre,
            "ejemplares": carga.ejemplares(session, pub, desde, hasta)}


@router.put("/{slug}/ejemplares/{fecha}", status_code=201, dependencies=[Depends(requiere_clave_carga)],
            openapi_extra={"requestBody": {"required": True,
                                           "content": {"application/pdf": {"schema": {"type": "string",
                                                                                       "format": "binary"}}}}})
async def subir(
    slug: str,
    fecha: date,
    request: Request,
    edicion: str = Query("", description="Número de edición; vacío = la edición del día"),
    nombre: str | None = Query(None, description="Nombre de la publicación, para crearla si no existe"),
    session: Session = Depends(get_session),
):
    """Sube el PDF de una edición digitalizada por nosotros (cuerpo: los bytes del PDF).

    Queda con la fuente «Digitalización propia». 409 si ese día ya tiene esa edición: no se pisa nada."""
    cfg = request.app.state.config
    try:
        pub = carga.preparar(session, slug, fecha, edicion, nombre)
        ejemplar = await carga.guardar(session, cfg.directorio_descargas, pub, fecha, edicion,
                                       request.stream(), cfg.max_mb_carga * 2**20)
    except carga.CargaDuplicada as e:
        return JSONResponse(status_code=409, content={"detail": str(e), "existentes": e.existentes})
    except carga.PublicacionDesconocida as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except carga.CargaInvalida as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"slug": pub.slug, "nombre": pub.nombre, "ruta": ejemplar.ruta, **carga.describir(ejemplar)}
