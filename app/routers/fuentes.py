"""Búsqueda en sitios externos (fuentes) de lo que no está en el catálogo."""
from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_session
from app.fuentes import registro
from app.modelos import Ejemplar, es_principal
from app.servicios import catalogo
from app.servicios.inventario import Presencia
from app.servicios.remoto import anios_remotos, buscar_vinculo, fasciculos_remotos

router = APIRouter(prefix="/api/fuentes", tags=["fuentes"])


def _fuente(fuente_id: str):
    f = registro.obtener(fuente_id)
    if f is None:
        raise HTTPException(status_code=404, detail=f"Fuente desconocida o desactivada: {fuente_id}")
    return f


@router.get("")
def listar():
    return catalogo.fuentes_disponibles()


@router.get("/{fuente_id}/buscar")
def buscar(fuente_id: str, q: str = Query(..., min_length=2), session: Session = Depends(get_session)):
    """Busca publicaciones en la fuente e indica cuáles ya están en el catálogo local."""
    fuente = _fuente(fuente_id)
    salida = []
    for r in fuente.buscar(q):
        fp = buscar_vinculo(session, fuente_id, r.id_remoto)
        item = vars(r).copy()
        item["en_catalogo"] = fp.publicacion.slug if fp else None
        salida.append(item)
    return salida


@router.get("/{fuente_id}/publicaciones/{id_remoto}/anios")
def anios(
    fuente_id: str,
    id_remoto: str,
    slug_remoto: str | None = None,
    refrescar: bool = False,
    session: Session = Depends(get_session),
):
    """Años que ofrece la fuente para la publicación, comparados con la biblioteca. No modifica el catálogo."""
    fuente = _fuente(fuente_id)
    fp = buscar_vinculo(session, fuente_id, id_remoto)
    if fp is None:
        lista = fuente.anios_disponibles(id_remoto, slug_remoto or "-")
        return {"en_catalogo": None, "anios": [{"anio": a, "en_biblioteca": 0} for a in lista]}
    lista = anios_remotos(session, fuente, fp, refrescar)
    locales = {a["anio"]: a["en_biblioteca"] for a in catalogo.ficha(session, fp.publicacion)["anios"]}
    return {
        "en_catalogo": fp.publicacion.slug,
        "anios": [{"anio": a, "en_biblioteca": locales.get(a, 0)} for a in lista],
    }


@router.get("/{fuente_id}/publicaciones/{id_remoto}/anios/{anio}")
def fasciculos(
    fuente_id: str,
    id_remoto: str,
    anio: int = Path(ge=1500, le=2100),
    mes: int | None = Query(None, ge=1, le=12),
    slug_remoto: str | None = None,
    refrescar: bool = False,
    session: Session = Depends(get_session),
):
    """Fascículos de un año en la fuente, marcando cuáles ya están en la biblioteca.

    Es de solo lectura sobre el catálogo: una publicación que no está en el catálogo se consulta
    sin agregarla (se agrega recién al pedir una descarga, en POST /api/descargas). Si ya está
    vinculada, el listado se guarda en la caché de la fuente."""
    fuente = _fuente(fuente_id)
    fp = buscar_vinculo(session, fuente_id, id_remoto)
    if fp is None:
        lista = fuente.fasciculos(id_remoto, slug_remoto or "-", anio)
        locales = Presencia([])
    else:
        lista = fasciculos_remotos(session, fuente, fp, anio, refrescar)
        locales = Presencia(session.scalars(select(Ejemplar).where(Ejemplar.publicacion_id == fp.publicacion_id)))
    items = [
        {
            "fecha": f.fecha,
            "edicion": f.edicion,
            "nombre": f.nombre,
            "principal": es_principal(f.edicion),
            "en_biblioteca": (f.fecha, f.edicion) in locales,
        }
        for f in lista
        if mes is None or f.fecha.month == mes
    ]
    faltan = [i for i in items if not i["en_biblioteca"]]
    return {
        "en_catalogo": fp.publicacion.slug if fp else None,
        "anio": anio,
        "mes": mes,
        "total": len(items),
        "faltantes": sum(1 for i in faltan if i["principal"]),
        "suplementos_faltantes": sum(1 for i in faltan if not i["principal"]),
        "fasciculos": items,
    }
