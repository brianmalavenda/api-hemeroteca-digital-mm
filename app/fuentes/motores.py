"""Motores de búsqueda y descarga: el código que sabe leer cada plataforma de hemeroteca.

Una fuente (tabla `fuentes`) es un sitio concreto con un motor. Desde la administración se pueden agregar sitios
que usen una plataforma ya conocida; para una plataforma nueva hay que escribir su motor (una clase que cumpla
`app.fuentes.base.Fuente`) y sumarlo a MOTORES.
"""
from collections.abc import Callable
from dataclasses import dataclass

from app.fuentes.base import Fuente
from app.fuentes.hemeroteca_bn import HemerotecaBN


@dataclass(frozen=True)
class Motor:
    id: str
    nombre: str
    descripcion: str
    url_ejemplo: str
    # crear(id_fuente, nombre, sigla, url, verificar_ssl) -> Fuente
    crear: Callable[..., Fuente]


def _hemeroteca_bn(id_fuente: str, nombre: str, sigla: str, url: str, verificar_ssl: bool) -> Fuente:
    return HemerotecaBN(url=url, verificar_ssl=verificar_ssl, id_fuente=id_fuente, nombre=nombre, sigla=sigla)


MOTORES: dict[str, Motor] = {
    "hemeroteca_bn": Motor(
        id="hemeroteca_bn",
        nombre="Hemeroteca Digital (plataforma de la Biblioteca Nacional)",
        descripcion="Sitios con buscador en /results, fichas en /collection/{sistema}/{slug} "
                    "y fascículos por año con enlace al PDF.",
        url_ejemplo="https://hemerotecadigital.bn.gob.ar",
        crear=_hemeroteca_bn,
    ),
}


def listar() -> list[dict]:
    return [{"id": m.id, "nombre": m.nombre, "descripcion": m.descripcion, "url_ejemplo": m.url_ejemplo}
            for m in MOTORES.values()]
