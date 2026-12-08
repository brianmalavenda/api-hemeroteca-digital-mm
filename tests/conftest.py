"""Fixtures comunes.

Por defecto los tests usan SQLite en memoria. Para correrlos contra PostgreSQL:
    TEST_DATABASE_URL=postgresql+psycopg://usuario:clave@localhost:5432/hemeroteca_test pytest
"""
import os
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db
from app.config import Config
from app.fuentes import registro
from app.fuentes.base import FasciculoInfo, FuenteError, PublicacionRemota

FIXTURES = Path(__file__).parent / "fixtures"
PDF_FALSO = b"%PDF-1.4\n%falso\n"


class FuenteFalsa:
    """Fuente en memoria que imita a la Hemeroteca BN sin usar la red."""

    id = "hemeroteca_bn"
    nombre = "Hemeroteca Digital BN"
    sigla = "BN"
    url = "https://hemeroteca.test"

    def __init__(self):
        # id_remoto -> (slug_remoto, titulo, {anio: [FasciculoInfo]})
        self.publicaciones: dict[str, tuple[str, str, dict[int, list[FasciculoInfo]]]] = {}
        self.fallan: set[str] = set()  # urls que fallan al descargar
        self.caida = False  # simula el sitio fuera de servicio
        self.llamadas: list[tuple] = []

    def agregar(self, id_remoto, slug_remoto, titulo, fasciculos: dict[int, list[tuple[date, str]]]):
        por_anio = {
            anio: [
                FasciculoInfo(
                    fecha=f, edicion=ed, nombre=f"{f.day:02d} (N{ed})",
                    url=f"{self.url}/render.php?url={id_remoto}/{anio}/BNA_S{id_remoto}_{f:%Y%m%d}N{ed}.pdf",
                )
                for f, ed in lista
            ]
            for anio, lista in fasciculos.items()
        }
        self.publicaciones[id_remoto] = (slug_remoto, titulo, por_anio)

    def _verificar(self):
        if self.caida:
            raise FuenteError("Hemeroteca Digital BN respondió 503")

    def url_publicacion(self, id_remoto, slug_remoto):
        return f"{self.url}/collection/{id_remoto}/{slug_remoto}"

    def buscar(self, consulta):
        self._verificar()
        self.llamadas.append(("buscar", consulta))
        from app.servicios.textos import coincide

        return [
            PublicacionRemota(i, s, t, self.url_publicacion(i, s))
            for i, (s, t, _) in self.publicaciones.items()
            if coincide(consulta, t, s)
        ]

    def anios_disponibles(self, id_remoto, slug_remoto):
        self._verificar()
        self.llamadas.append(("anios", id_remoto))
        return sorted(self.publicaciones.get(id_remoto, ("", "", {}))[2])

    def fasciculos(self, id_remoto, slug_remoto, anio):
        self._verificar()
        self.llamadas.append(("fasciculos", id_remoto, anio))
        return list(self.publicaciones.get(id_remoto, ("", "", {}))[2].get(anio, []))

    def descargar(self, url, destino: Path):
        self.llamadas.append(("descargar", url))
        if url in self.fallan:
            raise FuenteError("No se obtuvo un PDF (HTTP 404, text/html)")
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(PDF_FALSO)


def crear_pdf(directorio: Path, slug: str, fecha: date, edicion: str) -> Path:
    ruta = directorio / slug / f"{fecha:%Y}" / f"{fecha:%m}" / f"{slug}_{fecha:%Y%m%d}_N{edicion}.pdf"
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_bytes(PDF_FALSO)
    return ruta


@pytest.fixture
def fuente():
    f = FuenteFalsa()
    registro.limpiar()
    registro.registrar(f)
    yield f
    registro.limpiar()


def _vaciar(eng):
    from sqlalchemy import text

    db.Base.metadata.drop_all(eng)
    with eng.begin() as c:
        c.execute(text("DROP TABLE IF EXISTS alembic_version"))


@pytest.fixture
def engine(tmp_path):
    # Archivo SQLite (no en memoria) para que el worker y la API usen conexiones distintas.
    url = os.getenv("TEST_DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
    eng = db.configurar(url)
    _vaciar(eng)
    db.migrar()
    yield eng
    _vaciar(eng)
    eng.dispose()
    db.engine = None


@pytest.fixture
def session(engine):
    with db.SessionLocal() as s:
        yield s


@pytest.fixture
def directorios(tmp_path):
    descargas = tmp_path / "download"
    cache = tmp_path / "cache"
    descargas.mkdir()
    cache.mkdir()
    sistemas = tmp_path / "sistemaDiarios.json"
    sistemas.write_text('{"001186482": "el_nacional", "001197445": "la_nacion"}', encoding="utf-8")
    return {"descargas": descargas, "cache": cache, "sistemas": sistemas}


@pytest.fixture
def cfg(directorios):
    return Config(
        database_url="sqlite://",
        directorio_descargas=directorios["descargas"],
        archivo_sistemas=directorios["sistemas"],
        directorio_cache_json=directorios["cache"],
        pausa_descarga=0,
        worker_activo=False,
        inicializar_al_arrancar=True,
    )


@pytest.fixture
def catalogo_base(directorios, fuente):
    """Biblioteca con El Nacional (mayo 1852, dos días; uno con dos ediciones) y La Nación (1870).
    La fuente ofrece El Nacional 1852 (mayo y junio) y 1853, y una publicación que no está en el catálogo."""
    d = directorios["descargas"]
    crear_pdf(d, "el_nacional", date(1852, 5, 1), "0001")
    crear_pdf(d, "el_nacional", date(1852, 5, 3), "0002")
    crear_pdf(d, "el_nacional", date(1852, 5, 3), "0099")  # segunda edición del mismo día
    crear_pdf(d, "la_nacion", date(1870, 1, 16), "00011")
    fuente.agregar("001186482", "nacional", "El Nacional : periódico comercial", {
        1852: [(date(1852, 5, 1), "0001"), (date(1852, 5, 3), "0002"), (date(1852, 5, 4), "0003"),
               (date(1852, 6, 1), "0024"), (date(1852, 6, 2), "0025")],
        1853: [(date(1853, 1, 3), "0190")],
    })
    fuente.agregar("001319999", "tribuna-nacional", "La Tribuna Nacional", {
        1880: [(date(1880, 3, 1), "00001"), (date(1880, 3, 2), "00002"), (date(1880, 4, 1), "00020")],
    })
    return d


@pytest.fixture
def client(engine, cfg, fuente, catalogo_base):
    from app.main import crear_app

    with TestClient(crear_app(cfg)) as c:
        yield c
