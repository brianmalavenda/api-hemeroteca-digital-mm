"""Interfaz común de los sitios de descarga ("fuentes").

Para sumar un sitio nuevo alcanza con implementar `Fuente` y registrarla en `registro.py`.
"""
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Protocol


class FuenteError(Exception):
    """La fuente no respondió o devolvió algo inesperado."""


@dataclass(frozen=True)
class PublicacionRemota:
    id_remoto: str
    slug_remoto: str
    titulo: str
    url: str
    lugar: str | None = None
    editor: str | None = None


@dataclass(frozen=True)
class FasciculoInfo:
    fecha: date
    edicion: str
    nombre: str
    url: str


class Fuente(Protocol):
    id: str
    nombre: str
    sigla: str  # abreviatura para el calendario (p. ej. "BN")
    url: str

    def buscar(self, consulta: str) -> list[PublicacionRemota]: ...

    def url_publicacion(self, id_remoto: str, slug_remoto: str) -> str: ...

    def anios_disponibles(self, id_remoto: str, slug_remoto: str) -> list[int]: ...

    def fasciculos(self, id_remoto: str, slug_remoto: str, anio: int) -> list[FasciculoInfo]: ...

    def descargar(self, url: str, destino: Path) -> None:
        """Descarga el PDF a `destino`. Lanza FuenteError si falla."""
        ...
