"""Registro en memoria de las fuentes de descarga.

Se arma desde la tabla `fuentes` al arrancar y cada vez que un administrador cambia una fuente.
- `obtener()` y `todas()` devuelven solo las fuentes activas: son las que se pueden buscar y descargar.
- `datos()` sirve también para las inactivas: los ejemplares y vínculos viejos siguen mostrando su nombre y sigla.
"""
import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Config, config
from app.fuentes import motores
from app.fuentes.base import Fuente
from app.fuentes.hemeroteca_bn import HemerotecaBN

log = logging.getLogger(__name__)

_fuentes: dict[str, Fuente] = {}
_conocidas: dict[str, dict] = {}  # id -> {"nombre", "sigla"}, activas e inactivas


def registrar(fuente: Fuente) -> None:
    _fuentes[fuente.id] = fuente
    _conocidas[fuente.id] = {"nombre": fuente.nombre, "sigla": getattr(fuente, "sigla", None)}


def obtener(fuente_id: str) -> Fuente | None:
    return _fuentes.get(fuente_id)


def todas() -> list[Fuente]:
    return list(_fuentes.values())


def datos(fuente_id: str) -> dict | None:
    """Nombre y sigla de una fuente, aunque esté desactivada. None si no se conoce."""
    return _conocidas.get(fuente_id)


def limpiar() -> None:
    _fuentes.clear()
    _conocidas.clear()


def construir(fila) -> Fuente:
    """Crea la fuente de una fila de la tabla `fuentes`. Lanza KeyError si el motor no existe."""
    motor = motores.MOTORES[fila.tipo]
    return motor.crear(id_fuente=fila.id, nombre=fila.nombre, sigla=fila.sigla, url=fila.url,
                       verificar_ssl=fila.verificar_ssl)


def cargar(session: Session) -> None:
    """Rearma el registro con lo que hay en la base."""
    from app.modelos import FuenteDescarga

    filas = list(session.scalars(select(FuenteDescarga).order_by(FuenteDescarga.creado, FuenteDescarga.id)))
    nuevas: dict[str, Fuente] = {}
    for fila in filas:
        if not fila.activa:
            continue
        try:
            nuevas[fila.id] = construir(fila)
        except KeyError:
            log.error("La fuente %s usa el motor desconocido %r: queda deshabilitada", fila.id, fila.tipo)
    limpiar()
    for fila in filas:
        _conocidas[fila.id] = {"nombre": fila.nombre, "sigla": fila.sigla}
    _fuentes.update(nuevas)


def asegurar_por_defecto(session: Session, cfg: Config = config) -> None:
    """La primera vez (tabla vacía) carga la Hemeroteca Digital BN con HEMEROTECA_URL y VERIFICAR_SSL."""
    from app.modelos import FuenteDescarga

    if session.scalar(select(FuenteDescarga.id).limit(1)) is not None:
        return
    session.add(FuenteDescarga(
        id=HemerotecaBN.id, nombre=HemerotecaBN.nombre, sigla=HemerotecaBN.sigla, tipo="hemeroteca_bn",
        url=cfg.hemeroteca_url, verificar_ssl=cfg.verificar_ssl, activa=True,
    ))
    session.commit()
    log.info("Fuente inicial cargada: %s (%s)", HemerotecaBN.nombre, cfg.hemeroteca_url)


def registrar_por_defecto(cfg: Config = config) -> None:
    """Sin base disponible: solo la Hemeroteca Digital BN, como antes de que las fuentes fueran configurables."""
    limpiar()
    registrar(HemerotecaBN(url=cfg.hemeroteca_url, verificar_ssl=cfg.verificar_ssl))
