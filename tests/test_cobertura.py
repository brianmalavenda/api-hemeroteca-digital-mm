"""Cobertura general por fecha, juntando todas las publicaciones."""
from datetime import date

import pytest

from app.servicios.cobertura import sigla_publicacion
from tests.conftest import crear_pdf


@pytest.fixture
def biblioteca(client, catalogo_base):
    # catalogo_base: El Nacional 1852-05-01, 05-03 (dos ediciones); La Nación 1870-01-16.
    crear_pdf(catalogo_base, "la_nacion", date(1852, 5, 3), "00001")   # mismo día que El Nacional
    crear_pdf(catalogo_base, "la_nacion", date(1852, 5, 4), "00002")
    crear_pdf(catalogo_base, "la_nacion", date(1852, 5, 5), "00003SUP")  # solo suplemento
    client.post("/api/catalogo/sincronizar")
    return client


def test_matriz_general(biblioteca):
    r = biblioteca.get("/api/cobertura").json()
    assert [a["anio"] for a in r["anios"]] == list(range(1852, 1871))  # incluye años sin nada
    mayo = r["anios"][0]["meses"][4]
    assert (mayo["dias"], mayo["dias_con_existencia"], mayo["ediciones"], mayo["suplementos"]) == (31, 3, 5, 1)
    assert {a["slug"]: a["dias"] for a in mayo["aportes"]} == {"el_nacional": 2, "la_nacion": 2}
    t = r["totales"]
    assert (t["anios"], t["anios_sin_existencia"]) == (19, 17)
    assert t["dias_con_existencia"] == 4  # 1, 3 y 4 de mayo de 1852 + 16 de enero de 1870
    assert {p["slug"]: (p["sigla"], p["dias"], p["ediciones"]) for p in r["publicaciones"]} == {
        "el_nacional": ("EN", 2, 3), "la_nacion": ("LN", 3, 3),
    }


def test_calendario_del_mes_con_publicaciones_por_dia(biblioteca):
    r = biblioteca.get("/api/cobertura/1852/5").json()
    assert r["dias_con_existencia"] == 3
    assert r["dias_sin_existencia"] == [2] + list(range(5, 32))
    dia3 = r["dias"][2]["publicaciones"]
    assert [(p["slug"], p["ediciones"]) for p in dia3] == [("el_nacional", ["0002", "0099"]), ("la_nacion", ["00001"])]
    dia5 = r["dias"][4]
    assert dia5["cubierto"] is False and dia5["publicaciones"][0]["solo_suplemento"] is True
    assert {p["slug"]: p["dias"] for p in r["publicaciones"]} == {"el_nacional": 2, "la_nacion": 2}


def test_filtrar_publicaciones(biblioteca):
    r = biblioteca.get("/api/cobertura", params={"publicaciones": "la_nacion"}).json()
    assert [p["slug"] for p in r["publicaciones"]] == ["la_nacion"]
    assert r["totales"]["dias_con_existencia"] == 3
    m = biblioteca.get("/api/cobertura/1852/5", params={"publicaciones": "el_nacional"}).json()
    assert m["dias_con_existencia"] == 2


def test_catalogo_vacio(client, catalogo_base):
    r = client.get("/api/cobertura", params={"publicaciones": "no_existe"}).json()
    assert r["anios"] == [] and r["publicaciones"] == [] and r["totales"]["dias"] == 0
    assert client.get("/api/cobertura/1852/5", params={"publicaciones": "no_existe"}).json()["dias_con_existencia"] == 0


def test_validaciones(client):
    assert client.get("/api/cobertura/1852/13").status_code == 422


@pytest.mark.parametrize("nombre,sigla", [
    ("La Nacion", "LN"), ("El Nacional", "EN"), ("La Nacion Argentina", "LNA"),
    ("Correo del Domingo", "CD"), ("Tribuna", "TRI"), ("La Nación", "LN"),
])
def test_siglas(nombre, sigla):
    assert sigla_publicacion(nombre) == sigla
