"""Código de cada publicación: el identificador que usan las otras apps en los nombres de archivo."""
import re

import pytest

from app.servicios import inventario, remoto
from app.servicios.textos import RE_CODIGO, codigo_con_sufijo, codigo_desde_texto

CLAVE = "clave-de-prueba"
AUT = {"Authorization": f"Bearer {CLAVE}"}
# Formato de nombre de las fotos (planificación de la app Android): <codigo>_<yyyyMMdd>_<M|P>_...
RE_FOTO = re.compile(r"^(?P<codigo>[^_]+)_(?P<fecha>\d{8})_(?P<material>[MP])_(?:CARA|p\d{2}_\d-\d)_\d{4}\.jpg$")


@pytest.fixture
def con_clave(cfg):
    cfg.clave_carga = CLAVE
    return cfg


@pytest.mark.parametrize("texto, esperado", [
    ("El Nacional", "ElNacional"),
    ("el_nacional", "ElNacional"),
    ("La Nación Argentina : diario de la mañana", "LaNacionArgentina"),
    ("La Tribuna-Nacional", "LaTribunaNacional"),
    ("El Mosquito (2ª época)", "ElMosquito2aEpoca"),
    ("", "Publicacion"),
    ("X", "PublicacionX"),
])
def test_codigo_desde_texto(texto, esperado):
    assert codigo_desde_texto(texto) == esperado
    assert RE_CODIGO.match(codigo_desde_texto(texto))


def test_codigo_largo_se_recorta_a_30():
    codigo = codigo_desde_texto("El Correo Nacional de las Provincias Unidas del Río de la Plata")
    assert len(codigo) == 30 and RE_CODIGO.match(codigo)


def test_sufijo_sin_distinguir_mayusculas():
    assert codigo_con_sufijo("ElNacional", set()) == "ElNacional"
    assert codigo_con_sufijo("ElNacional", {"elnacional"}) == "ElNacional2"
    assert codigo_con_sufijo("ElNacional", {"elnacional", "elnacional2"}) == "ElNacional3"
    assert len(codigo_con_sufijo("A" * 30, {"a" * 30})) == 30


def test_el_codigo_sirve_para_nombrar_las_fotos():
    nombre = f"{codigo_desde_texto('El Nacional')}_18530514_M_p02_1-1_0111.jpg"
    assert RE_FOTO.match(nombre)["codigo"] == "ElNacional"


def test_el_listado_incluye_el_codigo(client):
    pubs = {p["slug"]: p["codigo"] for p in client.get("/api/publicaciones").json()}
    assert pubs == {"el_nacional": "ElNacional", "la_nacion": "LaNacion"}
    lista = client.get("/api/publicaciones/el_nacional/ejemplares").json()
    assert lista["codigo"] == "ElNacional"


def test_publicaciones_nuevas_reciben_codigo_unico(session):
    a, _ = inventario.obtener_o_crear_publicacion(session, "el_nacional", "El Nacional")
    b, _ = inventario.obtener_o_crear_publicacion(session, "elnacional_bis", "ELNACIONAL")
    fp = remoto.vincular(session, "hemeroteca_bn", "999", titulo="El Nacional : periódico")
    assert (a.codigo, b.codigo, fp.publicacion.codigo) == ("ElNacional", "Elnacional2", "ElNacional3")


def test_crear_publicacion_al_subir_le_asigna_codigo(con_clave, client):
    r = client.put("/api/publicaciones/la_tribuna/ejemplares/1880-03-01", params={"nombre": "La Tribuna"},
                   content=b"%PDF-1.4\n%%EOF\n", headers={**AUT, "Content-Type": "application/pdf"})
    assert r.status_code == 201, r.text
    pubs = {p["slug"]: p["codigo"] for p in client.get("/api/publicaciones").json()}
    assert pubs["la_tribuna"] == "LaTribuna"


def test_cambiar_codigo(con_clave, client):
    r = client.patch("/api/publicaciones/el_nacional/codigo", json={"codigo": "Nacional"}, headers=AUT)
    assert r.status_code == 200, r.text
    assert r.json() == {"slug": "el_nacional", "codigo": "Nacional", "nombre": "El Nacional"}
    pubs = {p["slug"]: p["codigo"] for p in client.get("/api/publicaciones").json()}
    assert pubs["el_nacional"] == "Nacional"


def test_cambiar_codigo_pide_la_clave(con_clave, client):
    assert client.patch("/api/publicaciones/el_nacional/codigo", json={"codigo": "Nacional"}).status_code == 401


@pytest.mark.parametrize("codigo", ["El_Nacional", "El Nacional", "Nación", "N", "A" * 31, ""])
def test_codigo_invalido(con_clave, client, codigo):
    r = client.patch("/api/publicaciones/el_nacional/codigo", json={"codigo": codigo}, headers=AUT)
    assert r.status_code == 422


def test_codigo_ocupado_aunque_cambien_las_mayusculas(con_clave, client):
    r = client.patch("/api/publicaciones/el_nacional/codigo", json={"codigo": "LANACION"}, headers=AUT)
    assert r.status_code == 409
    assert r.json()["detail"]["slug"] == "la_nacion"
    # Volver a poner el mismo código (con otras mayúsculas) en la misma publicación sí se puede.
    r = client.patch("/api/publicaciones/el_nacional/codigo", json={"codigo": "ELNacional"}, headers=AUT)
    assert r.status_code == 200


def test_cambiar_codigo_de_publicacion_inexistente(con_clave, client):
    r = client.patch("/api/publicaciones/no_existe/codigo", json={"codigo": "NoExiste"}, headers=AUT)
    assert r.status_code == 404
