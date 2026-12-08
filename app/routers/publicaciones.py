"""Consulta del catálogo local de existencias."""
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from sqlalchemy.orm import Session

from app.db import get_session
from app.servicios import catalogo, inventario

router = APIRouter(prefix="/api", tags=["catálogo"])

Anio = Path(ge=1500, le=2100)
Mes = Path(ge=1, le=12)


def _pub(session: Session, slug: str):
    pub = catalogo.obtener_publicacion(session, slug)
    if pub is None:
        raise HTTPException(status_code=404, detail=f"La publicación «{slug}» no está en el catálogo")
    return pub


@router.get("/consulta")
def consultar(
    q: str = Query("", description="Nombre de la publicación"),
    anio: int | None = Query(None, ge=1500, le=2100),
    mes: int | None = Query(None, ge=1, le=12),
    session: Session = Depends(get_session),
):
    """Búsqueda del usuario sobre el catálogo local. Si falta la publicación o el período,
    la respuesta incluye una `propuesta` para buscarlo en otro sitio y descargarlo."""
    if mes and not anio:
        raise HTTPException(status_code=422, detail="Para consultar un mes hay que indicar el año")
    return catalogo.consultar(session, q, anio, mes)


@router.get("/publicaciones")
def listar(q: str = "", session: Session = Depends(get_session)):
    return catalogo.buscar_publicaciones(session, q)


@router.get("/publicaciones/{slug}")
def ficha(slug: str, session: Session = Depends(get_session)):
    return catalogo.ficha(session, _pub(session, slug))


@router.get("/publicaciones/{slug}/anios/{anio}")
def resumen_anio(slug: str, anio: int = Anio, session: Session = Depends(get_session)):
    return catalogo.resumen_anio(session, _pub(session, slug), anio)


@router.get("/publicaciones/{slug}/anios/{anio}/meses/{mes}")
def detalle_mes(slug: str, anio: int = Anio, mes: int = Mes, session: Session = Depends(get_session)):
    return catalogo.detalle_mes(session, _pub(session, slug), anio, mes)


@router.get("/publicaciones/{slug}/existencias")
def existencias(slug: str, session: Session = Depends(get_session)):
    """Existencias consolidadas de todas las fuentes: años x meses con días cubiertos."""
    return catalogo.existencias(session, _pub(session, slug))


@router.get("/publicaciones/{slug}/existencias/{anio}/{mes}")
def existencias_mes(slug: str, anio: int = Anio, mes: int = Mes, session: Session = Depends(get_session)):
    """Calendario consolidado del mes: qué días tenemos y de qué fuente es cada ejemplar."""
    return catalogo.existencias_mes(session, _pub(session, slug), anio, mes)


@router.post("/catalogo/sincronizar")
def sincronizar(request: Request, session: Session = Depends(get_session)):
    """Vuelve a escanear la carpeta de descargas y actualiza las existencias."""
    return vars(inventario.escanear(session, request.app.state.config.directorio_descargas))
