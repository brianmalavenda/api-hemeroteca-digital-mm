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

from app.fuentes.hemeroteca_bn import HemerotecaBN, parsear_fasciculo
from app.modelos import AnioRemoto
from app.servicios.inventario import obtener_o_crear_publicacion
from app.servicios.remoto import buscar_vinculo, guardar_fasciculos, vincular

log = logging.getLogger(__name__)
FUENTE = HemerotecaBN.id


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
        infos = [
            f for d in datos
            if (f := parsear_fasciculo(anio, d.get("nombre_fasciculo", ""), d.get("url_descarga", "")))
        ]
        guardar_fasciculos(session, ar, infos)
        importados += 1
    session.commit()
    return importados
