"""Registro de fuentes disponibles. Por ahora, solo la Hemeroteca Digital BN."""
from app.config import config
from app.fuentes.base import Fuente
from app.fuentes.hemeroteca_bn import HemerotecaBN

_fuentes: dict[str, Fuente] = {}


def registrar(fuente: Fuente) -> None:
    _fuentes[fuente.id] = fuente


def obtener(fuente_id: str) -> Fuente | None:
    return _fuentes.get(fuente_id)


def todas() -> list[Fuente]:
    return list(_fuentes.values())


def limpiar() -> None:
    _fuentes.clear()


def registrar_por_defecto() -> None:
    limpiar()
    registrar(HemerotecaBN(url=config.hemeroteca_url, verificar_ssl=config.verificar_ssl))
