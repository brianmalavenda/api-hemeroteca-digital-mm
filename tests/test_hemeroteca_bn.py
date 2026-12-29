"""Scraping de la Hemeroteca Digital BN con HTML real guardado en tests/fixtures (sin red)."""
from datetime import date

import pytest
import requests

from app.fuentes.base import FuenteError
from app.fuentes.hemeroteca_bn import HemerotecaBN, parsear_fasciculo
from tests.conftest import FIXTURES

BASE = "https://hemerotecadigital.bn.gob.ar"


class Respuesta:
    def __init__(self, status=200, text="", headers=None, contenido=b""):
        self.status_code = status
        self.text = text
        self.headers = headers or {}
        self._contenido = contenido

    def iter_content(self, chunk_size=1):
        yield self._contenido

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class SesionFalsa:
    def __init__(self, respuestas):
        self.respuestas = respuestas  # función (url, params) -> Respuesta
        self.headers = {}
        self.pedidos = []

    def get(self, url, params=None, **kwargs):
        self.pedidos.append((url, params))
        return self.respuestas(url, params or {})


def fuente_con(respuestas):
    sesion = SesionFalsa(respuestas)
    return HemerotecaBN(url=BASE, session=sesion), sesion


def leer(nombre):
    return (FIXTURES / nombre).read_text(encoding="utf-8")


def test_buscar_parsea_resultados_y_corta_paginacion():
    f, sesion = fuente_con(lambda url, p: Respuesta(text=leer("hemeroteca_resultados.html")))
    res = f.buscar("nacion")
    ids = {r.id_remoto: r for r in res}
    assert "001197445" in ids
    nacion = ids["001197445"]
    assert nacion.slug_remoto == "nacion"
    assert "Naci" in nacion.titulo
    assert nacion.url == f"{BASE}/collection/001197445/nacion"
    assert nacion.lugar
    # Menos de 12 resultados → una sola página pedida, con el filtro por título.
    assert len(sesion.pedidos) == 1
    assert sesion.pedidos[0] == (f"{BASE}/results", {"query": "nacion", "filter": "title"})


def test_buscar_vacio_no_consulta_el_sitio():
    f, sesion = fuente_con(lambda url, p: pytest.fail("no debería pedir nada"))
    assert f.buscar("   ") == []


def test_anios_disponibles():
    f, sesion = fuente_con(lambda url, p: Respuesta(text=leer("hemeroteca_coleccion.html")))
    assert f.anios_disponibles("001186482", "nacional") == [1852, 1853, 1856, 1857]
    assert sesion.pedidos[0][0] == f"{BASE}/collection/001186482/nacional"


def test_fasciculos_de_cualquier_mes_con_4_digitos_y_sin_fecha():
    f, sesion = fuente_con(lambda url, p: Respuesta(text=leer("hemeroteca_anio_1852.html")))
    fasc = f.fasciculos("001186482", "nacional", 1852)
    assert sesion.pedidos[0][0] == f"{BASE}/collection/001186482/nacional/year/1852"
    # "Sin fecha (N0000)" se descarta
    assert all(x.edicion != "0000" for x in fasc)
    assert len(fasc) == 8
    assert fasc[0].fecha == date(1852, 5, 1) and fasc[0].edicion == "0001"
    # Junio sale bien (antes el filtro por mes tenía "1852" fijo y solo miraba un año)
    junio = [x for x in fasc if x.fecha.month == 6]
    assert [x.edicion for x in junio] == ["0024", "0025", "0026"]
    # Se usa la URL real del sitio (respeta 4 o 5 dígitos) y se pide como descarga
    assert fasc[0].url.endswith("BNA_S001186482_18520501N0001.pdf&system=001186482&download=1")


@pytest.mark.parametrize(
    "nombre,url,esperado",
    [
        ("16 de enero (N00011)", "x/BNA_S001197445_18700116N00011.pdf", (date(1870, 1, 16), "00011")),
        ("02 de setiembre (N1363)", "sin-url-parseable", (date(1870, 9, 2), "1363")),
        ("Sin fecha (N0000)", "x/BNA_S1_18700000N0000.pdf", None),
        ("31 de febrero (N0001)", "x/BNA_S1_18700231N0001.pdf", None),
    ],
)
def test_parsear_fasciculo(nombre, url, esperado):
    r = parsear_fasciculo(1870, nombre, url)
    assert (r and (r.fecha, r.edicion)) == esperado


def test_error_http_se_convierte_en_fuente_error():
    f, _ = fuente_con(lambda url, p: Respuesta(status=503))
    with pytest.raises(FuenteError, match="503"):
        f.anios_disponibles("1", "x")


def test_error_de_conexion_se_convierte_en_fuente_error():
    def caer(url, p):
        raise requests.ConnectionError("sin red")

    f, _ = fuente_con(caer)
    with pytest.raises(FuenteError, match="conectar"):
        f.buscar("algo")


def test_descargar_pdf(tmp_path):
    f, _ = fuente_con(lambda url, p: Respuesta(headers={"Content-Type": "application/pdf"}, contenido=b"%PDF-1"))
    destino = tmp_path / "a" / "b" / "x.pdf"
    f.descargar("http://x/pdf", destino)
    assert destino.read_bytes() == b"%PDF-1"
    assert not list(tmp_path.rglob("*.part"))


def test_descargar_no_pdf_falla_sin_dejar_archivos(tmp_path):
    f, _ = fuente_con(lambda url, p: Respuesta(headers={"Content-Type": "text/html"}, contenido=b"<html>"))
    destino = tmp_path / "x.pdf"
    with pytest.raises(FuenteError, match="PDF"):
        f.descargar("http://x/pdf", destino)
    assert not destino.exists()


class RespuestaConUrl(Respuesta):
    def __init__(self, url, **kw):
        super().__init__(**kw)
        self.url = url


def test_slug_real_desde_la_redireccion():
    f, sesion = fuente_con(lambda url, p: RespuestaConUrl(f"{BASE}/collection/000038659/nacional-argentino", text=""))
    assert f.slug_real("000038659") == "nacional-argentino"
    assert sesion.pedidos[0][0] == f"{BASE}/collection/000038659/-"


def test_slug_real_desde_los_enlaces_de_anios():
    f, _ = fuente_con(lambda url, p: Respuesta(text=leer("hemeroteca_coleccion.html")))
    assert f.slug_real("001186482", "-") == "nacional"


def test_slug_conocido_no_consulta_el_sitio():
    f, sesion = fuente_con(lambda url, p: pytest.fail("no debería pedir nada"))
    assert f.slug_real("001186482", "nacional") == "nacional"


def test_fasciculos_sin_slug_usan_el_slug_real():
    """Con slug '-' el sitio redirige /year/{anio} a la ficha general, que no trae fascículos."""
    def respuestas(url, p):
        if url.endswith("/year/1852"):
            return Respuesta(text=leer("hemeroteca_anio_1852.html"))
        return RespuestaConUrl(f"{BASE}/collection/001186482/nacional", text="")
    f, sesion = fuente_con(respuestas)
    assert f.fasciculos("001186482", "-", 1852)
    assert sesion.pedidos[-1][0] == f"{BASE}/collection/001186482/nacional/year/1852"
