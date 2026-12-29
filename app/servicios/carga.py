"""Carga de ejemplares digitalizados por nosotros (desde el Digitalizador, la app de escritorio).

Cada PDF subido es una edición de un día: se guarda en download/ con el mismo esquema que las descargas
(slug/AAAA/MM/slug_AAAAMMDD[_N<edición>].pdf) y queda en el catálogo con la fuente «Digitalización propia».
No se pisa nada: si ese día ya tiene esa edición (o un archivo que cubre el día entero), se rechaza.
"""
import os
import re
from datetime import date
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modelos import Ejemplar, Publicacion, es_principal
from app.servicios.catalogo import FUENTE_PROPIA, datos_fuente
from app.servicios.inventario import obtener_o_crear_publicacion, ruta_relativa
from app.servicios.textos import slugificar

RE_EDICION = re.compile(r"^[0-9A-Za-z]{0,12}$")
CABECERA_PDF = b"%PDF-"


class CargaInvalida(Exception):
    """Datos de la carga mal formados (400)."""


class CargaDuplicada(Exception):
    """Ese día ya tiene ese ejemplar (409)."""

    def __init__(self, mensaje: str, existentes: list[dict]):
        super().__init__(mensaje)
        self.existentes = existentes


class PublicacionDesconocida(Exception):
    """La publicación no está en el catálogo y no se dio un nombre para crearla (404)."""


def _choca(nueva: str, existente: str) -> bool:
    """¿Un ejemplar con la edición `existente` ya cubre lo que se quiere subir con `nueva`?

    - Misma edición: sí.
    - Un archivo sin número de edición cubre el día entero (como en Presencia).
    - Subir sin número un día que ya tiene una edición principal: también (sería la misma edición).
    Los suplementos no chocan con la edición principal."""
    if nueva == existente or existente == "":
        return True
    return nueva == "" and es_principal(existente)


def describir(e: Ejemplar) -> dict:
    return {"fecha": e.fecha.isoformat(), "edicion": e.edicion, "principal": es_principal(e.edicion),
            "fuente": datos_fuente(e.fuente), "tamano": e.tamano, "formato": e.formato, "paginas": e.paginas}


def preparar(session: Session, slug: str, fecha: date, edicion: str, nombre: str | None) -> Publicacion:
    """Valida la carga antes de recibir el archivo. Devuelve la publicación (creándola si se dio el nombre)."""
    if not RE_EDICION.match(edicion):
        raise CargaInvalida("La edición solo puede tener letras y números (hasta 12)")
    pub = session.scalar(select(Publicacion).where(Publicacion.slug == slug))
    if pub is None:
        # Solo se exige el formato al crear: hay slugs viejos (carpetas de download/) con mayúsculas.
        if slug != slugificar(slug):
            raise CargaInvalida(f"Slug inválido: «{slug}» (usar minúsculas, números y guiones bajos)")
        if not nombre:
            raise PublicacionDesconocida(
                f"La publicación «{slug}» no está en el catálogo: indicar `nombre` para crearla")
        pub, _ = obtener_o_crear_publicacion(session, slug, nombre.strip())
    del_dia = session.scalars(
        select(Ejemplar).where(Ejemplar.publicacion_id == pub.id, Ejemplar.fecha == fecha)
    ).all()
    choques = [e for e in del_dia if _choca(edicion, e.edicion)]
    if choques:
        raise CargaDuplicada(f"{pub.nombre} ya tiene el {fecha:%d/%m/%Y} en la hemeroteca",
                             [describir(e) for e in choques])
    return pub


async def guardar(session: Session, directorio: Path, pub: Publicacion, fecha: date, edicion: str,
                  partes, max_bytes: int) -> Ejemplar:
    """Escribe el PDF (que llega en `partes`, un iterador asíncrono de bytes) y lo registra.

    Se escribe en un .part y se renombra al final: un corte no deja un PDF a medias en la biblioteca."""
    relativa = ruta_relativa(pub.slug, fecha, edicion)
    destino = directorio / relativa
    if destino.exists():
        raise CargaDuplicada(f"Ya existe el archivo {relativa.as_posix()}", [])
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporal = destino.with_suffix(".pdf.part")
    total = 0
    inicio = b""
    try:
        with open(temporal, "wb") as f:
            async for trozo in partes:
                total += len(trozo)
                if total > max_bytes:
                    raise CargaInvalida(f"El PDF supera el máximo de {max_bytes // 2**20} MB")
                if len(inicio) < len(CABECERA_PDF):
                    inicio += trozo[: len(CABECERA_PDF)]
                f.write(trozo)
        if not inicio.startswith(CABECERA_PDF):
            raise CargaInvalida("El archivo no es un PDF")
        os.replace(temporal, destino)
    finally:
        temporal.unlink(missing_ok=True)

    ejemplar = Ejemplar(publicacion_id=pub.id, fecha=fecha, edicion=edicion, ruta=relativa.as_posix(),
                        tamano=total, fuente=FUENTE_PROPIA)
    session.add(ejemplar)
    session.commit()
    return ejemplar


def ejemplares(session: Session, pub: Publicacion, desde: date | None, hasta: date | None) -> list[dict]:
    """Ejemplares de una publicación (opcionalmente entre dos fechas), para comparar antes de subir."""
    q = select(Ejemplar).where(Ejemplar.publicacion_id == pub.id)
    if desde:
        q = q.where(Ejemplar.fecha >= desde)
    if hasta:
        q = q.where(Ejemplar.fecha <= hasta)
    return [describir(e) for e in session.scalars(q.order_by(Ejemplar.fecha, Ejemplar.edicion))]
