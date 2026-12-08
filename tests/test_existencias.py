"""Vista consolidada de existencias: no se compara con ninguna fuente, junta todo lo que tenemos."""
from datetime import date

from tests.conftest import crear_pdf
from tests.test_descargas import procesar_pendientes


def test_matriz_de_anios_y_meses(client, catalogo_base):
    crear_pdf(catalogo_base, "el_nacional", date(1854, 2, 10), "0300")  # deja 1853 vacío en el medio
    client.post("/api/catalogo/sincronizar")
    r = client.get("/api/publicaciones/el_nacional/existencias").json()
    assert [a["anio"] for a in r["anios"]] == [1852, 1853, 1854]
    a1852 = r["anios"][0]
    mayo = a1852["meses"][4]
    # Días 1 y 3 cubiertos (el 3 tiene dos ediciones: cuenta un día y dos ediciones)
    assert (mayo["dias"], mayo["dias_con_existencia"], mayo["dias_sin_existencia"], mayo["ediciones"]) == (31, 2, 29, 3)
    assert (a1852["dias"], a1852["dias_con_existencia"], a1852["ediciones"]) == (366, 2, 3)
    assert r["anios"][1]["dias_con_existencia"] == 0
    assert r["anios"][2]["meses"][1]["dias_con_existencia"] == 1
    # Totales absolutos de todos los años: 1852 (bisiesto) + 1853 + 1854
    assert r["totales"] == {
        "dias": 366 + 365 + 365, "dias_con_existencia": 3, "dias_sin_existencia": 1093,
        "porcentaje": 0.3, "ediciones": 4, "suplementos": 0, "anios": 3, "anios_sin_existencia": 1,
        "aportes": [{"id": None, "nombre": "Sin fuente registrada", "sigla": "?", "dias": 3}],
    }


def test_totales_como_la_nacion_real(client, catalogo_base):
    """Ejemplo del pedido: 271 días en 1870 y 414 en total, con suplementos aparte."""
    from datetime import timedelta

    inicio = date(1870, 1, 16)
    for i in range(271):
        crear_pdf(catalogo_base, "la_nacion", inicio + timedelta(days=i), f"{i + 11:05d}")
    for i in range(143):  # 1871 y 1872 (sumados, 143 días)
        crear_pdf(catalogo_base, "la_nacion", date(1871, 1, 1) + timedelta(days=i * 3), f"{i + 400:05d}")
    crear_pdf(catalogo_base, "la_nacion", date(1870, 10, 29), "00241SUP")
    client.post("/api/catalogo/sincronizar")
    r = client.get("/api/publicaciones/la_nacion/existencias").json()
    assert r["anios"][0]["dias_con_existencia"] == 271
    t = r["totales"]
    assert (t["dias_con_existencia"], t["ediciones"], t["suplementos"], t["anios"]) == (414, 414, 1, 3)
    assert t["dias"] == 365 + 365 + 366
    assert t["dias_sin_existencia"] == 1096 - 414


def test_publicacion_sin_ejemplares(client):
    client.post("/api/descargas", json={"id_remoto": "001319999", "titulo": "La Tribuna", "anio": 1880})
    r = client.get("/api/publicaciones/la_tribuna/existencias").json()
    assert r["anios"] == [] and r["fuentes"] == []


def test_fuente_de_cada_dia(client, cfg, catalogo_base):
    # Sin consultar la fuente, los PDFs del disco no tienen fuente conocida.
    m = client.get("/api/publicaciones/el_nacional/existencias/1852/5").json()
    assert m["dias"][0]["ejemplares"][0]["fuente"] == {"id": None, "nombre": "Sin fuente registrada", "sigla": "?"}

    # Al listar la fuente, los que coinciden con un fascículo de la hemeroteca se le atribuyen.
    client.get("/api/fuentes/hemeroteca_bn/publicaciones/001186482/anios/1852")
    m = client.get("/api/publicaciones/el_nacional/existencias/1852/5").json()
    dia3 = {e["edicion"]: e["fuente"]["sigla"] for e in m["dias"][2]["ejemplares"]}
    assert dia3 == {"0002": "BN", "0099": "?"}  # 0099 no figura en la hemeroteca

    # Lo descargado queda registrado con su fuente.
    client.post("/api/descargas", json={"slug": "el_nacional", "anio": 1852, "mes": 6})
    procesar_pendientes(cfg)
    j = client.get("/api/publicaciones/el_nacional/existencias/1852/6").json()
    assert j["dias_con_existencia"] == 2
    assert j["dias_sin_existencia"] == list(range(3, 31))
    assert j["fuentes"] == [{"id": "hemeroteca_bn", "nombre": "Hemeroteca Digital BN", "sigla": "BN", "dias": 2}]
    r = client.get("/api/publicaciones/el_nacional/existencias").json()
    # Un día con ejemplares de dos fuentes cuenta para cada una (el 3/5 tiene BN y "?").
    assert {f["sigla"]: f["dias"] for f in r["fuentes"]} == {"BN": 4, "?": 1}


def test_dia_con_solo_suplemento_no_cuenta_como_cubierto(client, catalogo_base):
    crear_pdf(catalogo_base, "el_nacional", date(1852, 5, 10), "0008SUP")
    client.post("/api/catalogo/sincronizar")
    m = client.get("/api/publicaciones/el_nacional/existencias/1852/5").json()
    dia10 = m["dias"][9]
    assert dia10["cubierto"] is False
    assert dia10["ejemplares"][0]["principal"] is False
    assert 10 in m["dias_sin_existencia"]


def test_validaciones_y_404(client):
    assert client.get("/api/publicaciones/no_existe/existencias").status_code == 404
    assert client.get("/api/publicaciones/el_nacional/existencias/1852/13").status_code == 422
