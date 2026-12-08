"""Consulta del catálogo local y propuestas de búsqueda en la Hemeroteca."""


def test_status(client):
    assert client.get("/api/status").json()["estado"] == "ok"


def test_listado_publicaciones(client):
    pubs = {p["slug"]: p for p in client.get("/api/publicaciones").json()}
    assert set(pubs) == {"el_nacional", "la_nacion"}
    nac = pubs["el_nacional"]
    assert nac["ejemplares"] == 3
    assert (nac["desde"], nac["hasta"]) == ("1852-05-01", "1852-05-03")
    assert nac["fuentes"][0]["id_remoto"] == "001186482"


def test_busqueda_sin_tildes_ni_mayusculas(client):
    r = client.get("/api/consulta", params={"q": "LA NACIÓN"}).json()
    assert [x["slug"] for x in r["resultados"]] == ["la_nacion"]
    assert r["propuesta"] is None


def test_publicacion_inexistente_propone_buscar_en_hemeroteca(client):
    r = client.get("/api/consulta", params={"q": "Tribuna Nacional"}).json()
    assert r["resultados"] == []
    p = r["propuesta"]
    assert p["motivo"] == "sin_publicacion"
    assert "no está en el catálogo" in p["mensaje"]
    [f] = p["fuentes"]
    assert f["id"] == "hemeroteca_bn"
    assert f["buscar"] == "Tribuna Nacional"
    assert f["vinculo"] is None


def test_anio_inexistente_propone_la_fuente_vinculada(client):
    r = client.get("/api/consulta", params={"q": "el nacional", "anio": 1853}).json()
    [res] = r["resultados"]
    assert res["existencia"]["ejemplares"] == 0
    p = res["propuesta"]
    assert p["motivo"] == "sin_anio" and p["anio"] == 1853
    [f] = p["fuentes"]
    # Ya está vinculada: no hace falta buscar por nombre, se va directo a la publicación remota.
    assert f["buscar"] is None
    assert f["vinculo"]["id_remoto"] == "001186482"


def test_mes_inexistente_propone_buscar(client):
    r = client.get("/api/consulta", params={"q": "el nacional", "anio": 1852, "mes": 6}).json()
    p = r["resultados"][0]["propuesta"]
    assert p["motivo"] == "sin_mes" and p["mes"] == 6
    assert "junio de 1852" in p["mensaje"]


def test_mes_existente_no_propone_nada(client):
    r = client.get("/api/consulta", params={"q": "el nacional", "anio": 1852, "mes": 5}).json()
    res = r["resultados"][0]
    assert res["propuesta"] is None
    assert res["existencia"]["ejemplares"] == 3
    assert res["existencia"]["dias"] == [1, 3]


def test_publicacion_local_sin_fuente_propone_buscar_por_nombre(client, catalogo_base):
    from tests.conftest import crear_pdf
    from datetime import date

    crear_pdf(catalogo_base, "correo_del_plata", date(1828, 1, 1), "001")
    assert client.post("/api/catalogo/sincronizar").json()["publicaciones_nuevas"] == 1
    r = client.get("/api/consulta", params={"q": "correo", "anio": 1829}).json()
    f = r["resultados"][0]["propuesta"]["fuentes"][0]
    assert f["buscar"] == "Correo Del Plata"


def test_validaciones(client):
    assert client.get("/api/consulta", params={"q": "x", "mes": 5}).status_code == 422
    assert client.get("/api/consulta", params={"q": "x", "anio": 1852, "mes": 13}).status_code == 422
    assert client.get("/api/publicaciones/el_nacional/anios/1852/meses/0").status_code == 422


def test_publicacion_inexistente_da_404_con_mensaje(client):
    r = client.get("/api/publicaciones/no_existe")
    assert r.status_code == 404
    assert "no está en el catálogo" in r.json()["detail"]


def test_ficha(client):
    f = client.get("/api/publicaciones/el_nacional").json()
    assert f["anios"] == [{"anio": 1852, "en_biblioteca": 3, "en_fuentes": []}]
    # Después de consultar la fuente, la ficha muestra también los años remotos.
    client.get("/api/fuentes/hemeroteca_bn/publicaciones/001186482/anios")
    f = client.get("/api/publicaciones/el_nacional").json()
    assert [(a["anio"], a["en_fuentes"]) for a in f["anios"]] == [(1852, ["hemeroteca_bn"]), (1853, ["hemeroteca_bn"])]


def test_resumen_anio_sin_y_con_listado_de_fuente(client):
    r = client.get("/api/publicaciones/el_nacional/anios/1852").json()
    assert r["fuente_listada"] is False and r["faltantes"] is None
    assert r["meses"][4]["en_biblioteca"] == 3

    client.get("/api/fuentes/hemeroteca_bn/publicaciones/001186482/anios/1852")
    r = client.get("/api/publicaciones/el_nacional/anios/1852").json()
    assert r["fuente_listada"] is True
    mayo, junio = r["meses"][4], r["meses"][5]
    assert (mayo["en_fuente"], mayo["faltantes"]) == (3, 1)
    assert (junio["en_biblioteca"], junio["en_fuente"], junio["faltantes"]) == (0, 2, 2)
    assert r["propuesta"] is None

    r = client.get("/api/publicaciones/el_nacional/anios/1853").json()
    assert r["propuesta"]["motivo"] == "sin_anio"


def test_detalle_mes_estados_por_dia(client):
    client.get("/api/fuentes/hemeroteca_bn/publicaciones/001186482/anios/1852")
    r = client.get("/api/publicaciones/el_nacional/anios/1852/meses/5").json()
    assert len(r["dias"]) == 31
    dias = {d["dia"]: d["ediciones"] for d in r["dias"]}
    assert [e["estado"] for e in dias[1]] == ["en_biblioteca"]
    # Dos ediciones el mismo día: una está en la fuente, la otra solo en la biblioteca.
    assert {e["edicion"]: e["estado"] for e in dias[3]} == {"0002": "en_biblioteca", "0099": "solo_biblioteca"}
    assert [e["estado"] for e in dias[4]] == ["disponible"]
    assert dias[2] == []
    assert r["faltantes"] == 1

    r = client.get("/api/publicaciones/el_nacional/anios/1852/meses/2").json()
    assert len(r["dias"]) == 29  # 1852 es bisiesto
    assert r["propuesta"]["motivo"] == "sin_mes"


def test_publicacion_vinculada_sin_ejemplares_propone_descargar(client):
    # Pedir una descarga vincula la publicación (todavía sin ejemplares: el trabajo no se procesó).
    client.post("/api/descargas", json={"id_remoto": "001319999", "titulo": "La Tribuna Nacional", "anio": 1880})
    r = client.get("/api/consulta", params={"q": "tribuna"}).json()
    p = r["resultados"][0]["propuesta"]
    assert p["motivo"] == "sin_ejemplares"
    assert p["fuentes"][0]["vinculo"]["id_remoto"] == "001319999"
