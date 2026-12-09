"""Carga de ejemplares digitalizados por nosotros (PUT /api/publicaciones/{slug}/ejemplares/{fecha})."""
import pytest

from app.servicios import inventario

PDF = b"%PDF-1.4\n% digitalizado\n%%EOF\n"
CLAVE = "clave-de-prueba"
AUT = {"Authorization": f"Bearer {CLAVE}", "Content-Type": "application/pdf"}


@pytest.fixture
def con_clave(cfg):
    cfg.clave_carga = CLAVE
    return cfg


def test_sin_clave_configurada_la_carga_esta_deshabilitada(client):
    r = client.put("/api/publicaciones/el_nacional/ejemplares/1852-05-10", content=PDF, headers=AUT)
    assert r.status_code == 503


def test_clave_incorrecta_o_ausente(con_clave, client):
    url = "/api/publicaciones/el_nacional/ejemplares/1852-05-10"
    assert client.put(url, content=PDF).status_code == 401
    r = client.put(url, content=PDF, headers={"Authorization": "Bearer otra"})
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == "Bearer"


def test_subir_un_dia_nuevo_queda_como_digitalizacion_propia(con_clave, client, directorios):
    r = client.put("/api/publicaciones/el_nacional/ejemplares/1852-05-10", content=PDF, headers=AUT)
    assert r.status_code == 201, r.text
    datos = r.json()
    assert datos["ruta"] == "el_nacional/1852/05/el_nacional_18520510.pdf"
    assert datos["fuente"] == {"id": "digitalizacion_propia", "nombre": "Digitalización propia", "sigla": "DIG"}
    assert datos["tamano"] == len(PDF)
    assert (directorios["descargas"] / datos["ruta"]).read_bytes() == PDF
    # El nombre del archivo es reconocido por el escaneo del disco.
    assert inventario.parsear_pdf("el_nacional_18520510.pdf") is not None

    # Aparece en las existencias, en la cobertura y en el listado de ejemplares, con su fuente.
    mes = client.get("/api/publicaciones/el_nacional/existencias/1852/5").json()
    dia10 = next(d for d in mes["dias"] if d["dia"] == 10)
    assert dia10["ejemplares"][0]["fuente"]["sigla"] == "DIG"
    assert "DIG" in {f["sigla"] for f in mes["fuentes"]}
    cob = client.get("/api/cobertura/1852/5").json()
    assert 10 not in cob["dias_sin_existencia"]
    lista = client.get("/api/publicaciones/el_nacional/ejemplares?desde=1852-05-01&hasta=1852-05-31").json()
    assert [(e["fecha"], e["fuente"]["sigla"]) for e in lista["ejemplares"]][-1] == ("1852-05-10", "DIG")


def test_con_numero_de_edicion(con_clave, client):
    r = client.put("/api/publicaciones/el_nacional/ejemplares/1852-05-11?edicion=0010", content=PDF, headers=AUT)
    assert r.status_code == 201
    assert r.json()["ruta"].endswith("el_nacional_18520511_N0010.pdf")


def test_no_se_pisa_un_dia_que_ya_existe(con_clave, client, directorios):
    antes = (directorios["descargas"] / "el_nacional/1852/05/el_nacional_18520501_N0001.pdf").read_bytes()
    # Sin número: el día ya tiene su edición principal.
    r = client.put("/api/publicaciones/el_nacional/ejemplares/1852-05-01", content=PDF, headers=AUT)
    assert r.status_code == 409
    assert r.json()["existentes"][0]["edicion"] == "0001"
    # Con la misma edición, también.
    r = client.put("/api/publicaciones/el_nacional/ejemplares/1852-05-01?edicion=0001", content=PDF, headers=AUT)
    assert r.status_code == 409
    assert (directorios["descargas"] / "el_nacional/1852/05/el_nacional_18520501_N0001.pdf").read_bytes() == antes


def test_un_suplemento_no_choca_con_la_edicion_principal(con_clave, client):
    r = client.put("/api/publicaciones/el_nacional/ejemplares/1852-05-01?edicion=0001SUP", content=PDF,
                   headers=AUT)
    assert r.status_code == 201


def test_subir_dos_veces_el_mismo_dia(con_clave, client):
    url = "/api/publicaciones/el_nacional/ejemplares/1852-05-12"
    assert client.put(url, content=PDF, headers=AUT).status_code == 201
    r = client.put(url, content=PDF, headers=AUT)
    assert r.status_code == 409
    assert r.json()["existentes"][0]["fuente"]["sigla"] == "DIG"


def test_publicacion_nueva_solo_con_nombre(con_clave, client):
    url = "/api/publicaciones/el_progreso/ejemplares/1843-01-02"
    assert client.put(url, content=PDF, headers=AUT).status_code == 404
    r = client.put(url + "?nombre=El Progreso", content=PDF, headers=AUT)
    assert r.status_code == 201
    pubs = {p["slug"]: p for p in client.get("/api/publicaciones").json()}
    assert pubs["el_progreso"]["nombre"] == "El Progreso"


def test_rechaza_lo_que_no_es_pdf_sin_dejar_restos(con_clave, client, directorios):
    r = client.put("/api/publicaciones/el_nacional/ejemplares/1852-05-13", content=b"<html>", headers=AUT)
    assert r.status_code == 400
    assert not list((directorios["descargas"] / "el_nacional").rglob("*18520513*"))
    # Y no quedó registrado: se puede subir bien después.
    assert client.put("/api/publicaciones/el_nacional/ejemplares/1852-05-13", content=PDF,
                      headers=AUT).status_code == 201


def test_rechaza_pdf_demasiado_grande(con_clave, client, directorios):
    con_clave.max_mb_carga = 0
    r = client.put("/api/publicaciones/el_nacional/ejemplares/1852-05-14", content=PDF, headers=AUT)
    assert r.status_code == 400
    assert not list((directorios["descargas"] / "el_nacional").rglob("*18520514*"))


@pytest.mark.parametrize("url", [
    "/api/publicaciones/el_nacional/ejemplares/1852-02-30",           # fecha inexistente
    "/api/publicaciones/el_nacional/ejemplares/1852-05-15?edicion=../x",
    "/api/publicaciones/El Nacional/ejemplares/1852-05-15?nombre=X",  # slug no normalizado
])
def test_datos_invalidos(con_clave, client, url):
    assert client.put(url, content=PDF, headers=AUT).status_code in (400, 422)


def test_se_puede_subir_a_una_publicacion_con_slug_viejo(con_clave, client, directorios):
    from datetime import date

    from tests.conftest import crear_pdf
    crear_pdf(directorios["descargas"], "British_packet", date(1830, 1, 2), "001")
    client.post("/api/catalogo/sincronizar")
    r = client.put("/api/publicaciones/British_packet/ejemplares/1830-01-09", content=PDF, headers=AUT)
    assert r.status_code == 201, r.text


def test_listado_de_ejemplares_de_publicacion_inexistente(client):
    assert client.get("/api/publicaciones/no_existe/ejemplares").status_code == 404


def test_lo_subido_sobrevive_al_escaneo(con_clave, client, session, directorios):
    client.put("/api/publicaciones/el_nacional/ejemplares/1852-05-16", content=PDF, headers=AUT)
    client.post("/api/catalogo/sincronizar")
    lista = client.get("/api/publicaciones/el_nacional/ejemplares?desde=1852-05-16&hasta=1852-05-16").json()
    assert [e["fuente"]["sigla"] for e in lista["ejemplares"]] == ["DIG"]
