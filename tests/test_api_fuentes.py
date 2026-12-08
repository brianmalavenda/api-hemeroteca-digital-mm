"""Búsqueda en la fuente externa desde la web."""


def test_listar_fuentes(client):
    assert client.get("/api/fuentes").json() == [
        {"id": "hemeroteca_bn", "nombre": "Hemeroteca Digital BN", "url": "https://hemeroteca.test"}
    ]


def test_buscar_marca_lo_que_ya_esta_en_catalogo(client):
    r = {x["id_remoto"]: x for x in client.get("/api/fuentes/hemeroteca_bn/buscar", params={"q": "nacional"}).json()}
    assert r["001186482"]["en_catalogo"] == "el_nacional"
    assert r["001319999"]["en_catalogo"] is None
    assert r["001319999"]["titulo"] == "La Tribuna Nacional"


def test_fuente_desconocida(client):
    assert client.get("/api/fuentes/otra/buscar", params={"q": "xx"}).status_code == 404


def test_anios_de_publicacion_no_catalogada_no_crea_nada(client):
    r = client.get("/api/fuentes/hemeroteca_bn/publicaciones/001319999/anios").json()
    assert r == {"en_catalogo": None, "anios": [{"anio": 1880, "en_biblioteca": 0}]}
    assert len(client.get("/api/publicaciones").json()) == 2


def test_anios_se_cachean_en_la_base(client, fuente):
    for _ in range(3):
        r = client.get("/api/fuentes/hemeroteca_bn/publicaciones/001186482/anios").json()
    assert r["anios"] == [{"anio": 1852, "en_biblioteca": 3}, {"anio": 1853, "en_biblioteca": 0}]
    assert fuente.llamadas.count(("anios", "001186482")) == 1
    client.get("/api/fuentes/hemeroteca_bn/publicaciones/001186482/anios", params={"refrescar": True})
    assert fuente.llamadas.count(("anios", "001186482")) == 2


def test_fasciculos_sin_cache_previa_se_obtienen_y_cachean(client, fuente):
    """Antes, sin caché previa, la descarga por mes devolvía None y no hacía nada."""
    url = "/api/fuentes/hemeroteca_bn/publicaciones/001186482/anios/1852"
    r = client.get(url).json()
    assert r["publicacion"] == "el_nacional"
    assert (r["total"], r["faltantes"]) == (5, 3)
    r = client.get(url, params={"mes": 6}).json()
    assert [f["fecha"] for f in r["fasciculos"]] == ["1852-06-01", "1852-06-02"]
    assert all(not f["en_biblioteca"] for f in r["fasciculos"])
    assert fuente.llamadas.count(("fasciculos", "001186482", 1852)) == 1


def test_fasciculos_de_publicacion_nueva_la_vincula_al_catalogo(client):
    r = client.get(
        "/api/fuentes/hemeroteca_bn/publicaciones/001319999/anios/1880",
        params={"slug_remoto": "tribuna-nacional", "titulo": "La Tribuna Nacional :"},
    ).json()
    assert r["publicacion"] == "la_tribuna_nacional"
    assert r["total"] == 3
    ficha = client.get("/api/publicaciones/la_tribuna_nacional").json()
    assert ficha["nombre"] == "La Tribuna Nacional"
    assert ficha["ejemplares"] == 0


def test_sitio_caido_da_502(client, fuente):
    fuente.caida = True
    r = client.get("/api/fuentes/hemeroteca_bn/buscar", params={"q": "nacional"})
    assert r.status_code == 502
    assert "503" in r.json()["detail"]
