"""Carga inicial del catálogo a partir de los archivos que usaba la versión anterior.

- sistemaDiarios.json: {id_sistema: slug_local}  → publicaciones + vínculo con la Hemeroteca BN.
- cache/{slug_remoto}/{anio}.json                 → fascículos remotos ya listados.

Es idempotente: se puede correr en cada arranque.
"""
import json
import logging
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.fuentes.base import FasciculoInfo
from app.fuentes.hemeroteca_bn import HemerotecaBN, parsear_fasciculo, url_con_fasciculo
from app.modelos import AnioRemoto, FasciculoRemoto
from app.servicios.inventario import obtener_o_crear_publicacion
from app.servicios.remoto import buscar_vinculo, guardar_fasciculos, vincular

log = logging.getLogger(__name__)
FUENTE = HemerotecaBN.id


def fasciculo_legado(anio: int, d: dict) -> FasciculoInfo | None:
    """Lee una entrada de la caché JSON de la versión 1.x.

    Esa versión, cuando no entendía la edición (suplementos como "N00241SUP"), ponía "00001"
    y armaba una URL inexistente. Por eso fecha y edición se toman del nombre del fascículo
    ("29 de octubre (N00241SUP)") y la URL se reconstruye. Lo que no tiene ese formato se
    descarta: al consultar la fuente de nuevo se obtiene bien."""
    nombre = d.get("nombre_fasciculo", "")
    f = parsear_fasciculo(anio, nombre, "")
    if f is None:
        return None
    return FasciculoInfo(f.fecha, f.edicion, f.nombre, url_con_fasciculo(d.get("url_descarga", ""), f.fecha, f.edicion))


def reparar_fasciculos(session: Session) -> int:
    """Corrige los fascículos remotos mal importados por la versión 2.0.0 desde la caché 1.x.

    Un fascículo está mal si su edición no aparece en su nombre (p. ej. edición "00001" con
    nombre "29 de octubre (N00241SUP)"). Se corrige desde el nombre o, si no se puede, se borra.
    Es idempotente. Devuelve cuántos se corrigieron o borraron."""
    cambios = 0
    for f in list(session.scalars(select(FasciculoRemoto))):
        if f.edicion and f.edicion in f.nombre:
            continue
        bien = parsear_fasciculo(f.fecha.year, f.nombre, "")
        duplicado = bien and session.scalar(
            select(FasciculoRemoto.id).where(
                FasciculoRemoto.anio_remoto_id == f.anio_remoto_id,
                FasciculoRemoto.fecha == bien.fecha,
                FasciculoRemoto.edicion == bien.edicion,
            )
        )
        if bien is None or duplicado:
            session.delete(f)
        else:
            f.fecha, f.edicion, f.url = bien.fecha, bien.edicion, url_con_fasciculo(f.url, bien.fecha, bien.edicion)
        session.flush()
        cambios += 1
    if cambios:
        log.info("Se repararon %d fascículos remotos importados de la caché vieja", cambios)
    session.commit()
    return cambios


def cargar_sistemas(session: Session, archivo: Path) -> int:
    if not archivo.is_file():
        return 0
    with open(archivo, encoding="utf-8") as f:
        mapeo: dict[str, str] = json.load(f)
    nuevos = 0
    for id_remoto, slug in mapeo.items():
        if buscar_vinculo(session, FUENTE, id_remoto):
            continue
        pub, _ = obtener_o_crear_publicacion(session, slug)
        vincular(session, FUENTE, id_remoto, publicacion=pub)
        nuevos += 1
    session.commit()
    return nuevos


def cargar_cache_json(session: Session, directorio: Path) -> int:
    """Importa cache/{slug_remoto}/{anio}.json. Devuelve la cantidad de años importados."""
    if not directorio.is_dir():
        return 0
    importados = 0
    for archivo in sorted(directorio.glob("*/*.json")):
        try:
            anio = int(archivo.stem)
            with open(archivo, encoding="utf-8") as f:
                datos = json.load(f)
        except (ValueError, json.JSONDecodeError) as e:
            log.warning("Caché inválida %s: %s", archivo, e)
            continue
        if not isinstance(datos, list) or not datos:
            continue
        id_remoto = datos[0].get("id_sistema")
        if not id_remoto:
            continue
        slug_remoto = archivo.parent.name
        fp = vincular(session, FUENTE, id_remoto, slug_remoto=slug_remoto)
        ar = session.scalar(
            select(AnioRemoto).where(AnioRemoto.fuente_publicacion_id == fp.id, AnioRemoto.anio == anio)
        )
        if ar and ar.listado_en:
            continue
        if ar is None:
            ar = AnioRemoto(fuente_publicacion_id=fp.id, anio=anio)
            session.add(ar)
            session.flush()
        infos = [f for d in datos if (f := fasciculo_legado(anio, d))]
        guardar_fasciculos(session, ar, infos)
        importados += 1
    session.commit()
    return importados
