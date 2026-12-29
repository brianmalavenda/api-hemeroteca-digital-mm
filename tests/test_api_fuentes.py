"""Búsqueda en la fuente externa desde la web."""


def test_listar_fuentes(client):
    assert client.get("/api/fuentes").json() == [
        {"id": "hemeroteca_bn", "nombre": "Hemeroteca Digital BN", "sigla": "BN", "url": "https://hemeroteca.test"}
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
    assert r["en_catalogo"] == "el_nacional"
    assert (r["total"], r["faltantes"]) == (5, 3)
    r = client.get(url, params={"mes": 6}).json()
    assert [f["fecha"] for f in r["fasciculos"]] == ["1852-06-01", "1852-06-02"]
    assert all(not f["en_biblioteca"] for f in r["fasciculos"])
    assert fuente.llamadas.count(("fasciculos", "001186482", 1852)) == 1


def test_consultar_fasciculos_no_modifica_el_catalogo(client, fuente):
    """El GET es de solo lectura: consultar una publicación remota no la agrega al catálogo."""
    url = "/api/fuentes/hemeroteca_bn/publicaciones/001319999/anios/1880"
    for _ in range(2):
        r = client.get(url, params={"slug_remoto": "tribuna-nacional"}).json()
    assert r["en_catalogo"] is None
    assert (r["total"], r["faltantes"]) == (3, 3)
    assert len(client.get("/api/publicaciones").json()) == 2
    assert client.get("/api/publicaciones/la_tribuna_nacional").status_code == 404
    # Sin vínculo no hay dónde cachear: cada consulta va a la fuente.
    assert fuente.llamadas.count(("fasciculos", "001319999", 1880)) == 2


def test_la_descarga_es_la_que_vincula_la_publicacion(client):
    client.post("/api/descargas", json={
        "id_remoto": "001319999", "slug_remoto": "tribuna-nacional", "titulo": "La Tribuna Nacional :", "anio": 1880,
    })
    ficha = client.get("/api/publicaciones/la_tribuna_nacional").json()
    assert ficha["nombre"] == "La Tribuna Nacional"
    assert ficha["ejemplares"] == 0
    r = client.get("/api/fuentes/hemeroteca_bn/publicaciones/001319999/anios/1880").json()
    assert r["en_catalogo"] == "la_tribuna_nacional"


def test_sitio_caido_da_502(client, fuente):
    fuente.caida = True
    r = client.get("/api/fuentes/hemeroteca_bn/buscar", params={"q": "nacional"})
    assert r.status_code == 502
    assert "503" in r.json()["detail"]


def test_anio_cacheado_vacio_se_vuelve_a_consultar_con_el_slug_real(client, fuente):
    """Un vínculo sin slug pedía /collection/{id}/-/year/{anio}: el sitio redirige a la ficha y el año
    quedaba cacheado sin fascículos, así que no se ofrecía descargar nada aunque el sitio los tuviera."""
    url = "/api/fuentes/hemeroteca_bn/publicaciones/001186482/anios/1853"
    slug, titulo, por_anio = fuente.publicaciones["001186482"]
    reales = por_anio[1853]
    por_anio[1853] = []  # primer listado fallido
    assert client.get(url).json()["total"] == 0

    por_anio[1853] = reales
    pedidos = []
    original = fuente.fasciculos
    fuente.fasciculos = lambda i, s, a: pedidos.append(s) or original(i, s, a)
    fuente.slug_real = lambda id_remoto, slug_remoto=None: "nacional"
    r = client.get(url).json()
    assert (r["total"], r["faltantes"]) == (1, 1)
    assert pedidos == ["nacional"]
    # Con fascículos en la caché ya no se consulta de nuevo.
    client.get(url)
    assert pedidos == ["nacional"]
