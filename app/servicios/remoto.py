"""Vínculo entre publicaciones locales y fuentes, y caché en la base de lo que ofrece cada fuente."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.fuentes.base import Fuente
from app.modelos import (
    AnioRemoto,
    FasciculoRemoto,
    FuentePublicacion,
    Publicacion,
    ahora,
)
from app.servicios import codigos
from app.servicios.inventario import inferir_fuentes
from app.servicios.textos import slugificar


def buscar_vinculo(session: Session, fuente_id: str, id_remoto: str) -> FuentePublicacion | None:
    return session.scalar(
        select(FuentePublicacion).where(
            FuentePublicacion.fuente == fuente_id, FuentePublicacion.id_remoto == id_remoto
        )
    )


def _slug_libre(session: Session, base: str, sufijo: str) -> str:
    slug = base
    if session.scalar(select(Publicacion.id).where(Publicacion.slug == slug)) is not None:
        slug = f"{base}_{sufijo}"
    return slug


def vincular(
    session: Session,
    fuente_id: str,
    id_remoto: str,
    slug_remoto: str | None = None,
    titulo: str | None = None,
    publicacion: Publicacion | None = None,
) -> FuentePublicacion:
    """Devuelve el vínculo (fuente, id_remoto). Si no existe crea la publicación local y el vínculo."""
    fp = buscar_vinculo(session, fuente_id, id_remoto)
    if fp:
        if slug_remoto and not fp.slug_remoto:
            fp.slug_remoto = slug_remoto
        if titulo and not fp.titulo_remoto:
            fp.titulo_remoto = titulo
        return fp
    if publicacion is None:
        nombre = (titulo or slug_remoto or id_remoto).split(":")[0].strip().rstrip(".")
        slug = _slug_libre(session, slugificar(titulo or slug_remoto or id_remoto), id_remoto)
        publicacion = Publicacion(slug=slug, nombre=nombre, codigo=codigos.codigo_libre(session, nombre))
        session.add(publicacion)
        session.flush()
    fp = FuentePublicacion(
        publicacion_id=publicacion.id,
        fuente=fuente_id,
        id_remoto=id_remoto,
        slug_remoto=slug_remoto,
        titulo_remoto=titulo,
    )
    session.add(fp)
    session.flush()
    return fp


def completar_slug(fuente: Fuente, fp: FuentePublicacion) -> None:
    """Si el vínculo no tiene el slug del sitio, lo averigua y lo guarda (si la fuente sabe hacerlo)."""
    if fp.slug_remoto or not hasattr(fuente, "slug_real"):
        return
    slug = fuente.slug_real(fp.id_remoto)
    if slug:
        fp.slug_remoto = slug


def anios_remotos(session: Session, fuente: Fuente, fp: FuentePublicacion, refrescar: bool = False) -> list[int]:
    """Años que ofrece la fuente. Se consulta el sitio solo la primera vez o si se pide refrescar."""
    if fp.anios_actualizado is None or refrescar:
        completar_slug(fuente, fp)
        anios = fuente.anios_disponibles(fp.id_remoto, fp.slug_remoto or "-")
        existentes = {a.anio for a in fp.anios}
        for anio in anios:
            if anio not in existentes:
                session.add(AnioRemoto(fuente_publicacion_id=fp.id, anio=anio))
        fp.anios_actualizado = ahora()
        session.commit()
        session.refresh(fp)
    return sorted(a.anio for a in fp.anios)


def fasciculos_remotos(
    session: Session, fuente: Fuente, fp: FuentePublicacion, anio: int, refrescar: bool = False
) -> list[FasciculoRemoto]:
    """Fascículos de un año en la fuente, cacheados en la base."""
    ar = session.scalar(
        select(AnioRemoto).where(AnioRemoto.fuente_publicacion_id == fp.id, AnioRemoto.anio == anio)
    )
    # Un año que la fuente declara tener pero quedó guardado sin fascículos se vuelve a consultar:
    # suele ser un listado fallido (p. ej. pedido con un slug equivocado), no un año vacío.
    vacio = ar is not None and ar.listado_en is not None and not ar.fasciculos
    if ar is None or ar.listado_en is None or vacio or refrescar:
        completar_slug(fuente, fp)
        infos = fuente.fasciculos(fp.id_remoto, fp.slug_remoto or "-", anio)
        if ar is None:
            ar = AnioRemoto(fuente_publicacion_id=fp.id, anio=anio)
            session.add(ar)
            session.flush()
        guardar_fasciculos(session, ar, infos)
        session.flush()
        inferir_fuentes(session, fp.publicacion_id)
        session.commit()
    return list(
        session.scalars(
            select(FasciculoRemoto)
            .where(FasciculoRemoto.anio_remoto_id == ar.id)
            .order_by(FasciculoRemoto.fecha, FasciculoRemoto.edicion)
        )
    )


def guardar_fasciculos(session: Session, ar: AnioRemoto, infos) -> None:
    """Reemplaza los fascículos cacheados de un año por `infos` (lista de FasciculoInfo)."""
    for viejo in list(ar.fasciculos):
        session.delete(viejo)
    session.flush()
    vistos = set()
    for f in infos:
        if (f.fecha, f.edicion) in vistos:
            continue
        vistos.add((f.fecha, f.edicion))
        session.add(FasciculoRemoto(anio_remoto_id=ar.id, fecha=f.fecha, edicion=f.edicion, nombre=f.nombre, url=f.url))
    ar.listado_en = ahora()


def anios_cacheados(fp: FuentePublicacion) -> list[int]:
    return sorted(a.anio for a in fp.anios)


def fasciculos_cacheados(session: Session, fp: FuentePublicacion, anio: int) -> list[FasciculoRemoto] | None:
    """Fascículos cacheados sin consultar el sitio. None si ese año nunca se listó."""
    ar = session.scalar(
        select(AnioRemoto).where(AnioRemoto.fuente_publicacion_id == fp.id, AnioRemoto.anio == anio)
    )
    if ar is None or ar.listado_en is None:
        return None
    return sorted(ar.fasciculos, key=lambda f: (f.fecha, f.edicion))
