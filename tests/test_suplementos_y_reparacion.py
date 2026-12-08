"""Suplementos ("N00241SUP") y reparación de la caché vieja.

Caso real (La Nación, 29/10/1870): la hemeroteca lista "29 de octubre (N00241)" y
"29 de octubre (N00241SUP)". La versión 1.x guardó el suplemento como edición "00001" con una URL
inexistente; la 2.0.0 lo importó así, el calendario marcaba el día como faltante aunque N00241
estaba en disco, y la descarga fallaba con "No se obtuvo un PDF (HTTP 200, text/html)"."""
import json
from datetime import date

from sqlalchemy import select

from app.fuentes.hemeroteca_bn import HemerotecaBN, parsear_fasciculo
from app.modelos import AnioRemoto, Ejemplar, FasciculoRemoto, es_principal
from app.servicios import inventario, semilla
from app.servicios.remoto import vincular
from tests.conftest import crear_pdf

BASE = "https://hemerotecadigital.bn.gob.ar/render.php?url=001197445/1870/BNA_S001197445_"
CACHE_1X = [
    {"anio": "1870", "nombre_fasciculo": "29 de octubre (N00241)", "id_sistema": "001197445", "edicion": "00241",
     "mes": "10", "url_descarga": BASE + "18701029N00241.pdf&system=001197445&download=1"},
    # Así quedó el suplemento en la caché 1.x: edición inventada y URL inexistente.
    {"anio": "1870", "nombre_fasciculo": "29 de octubre (N00241SUP)", "id_sistema": "001197445", "edicion": "00001",
     "mes": "10", "url_descarga": BASE + "18701029N00001.pdf&system=001197445&download=1"},
    {"anio": "1870", "nombre_fasciculo": "30 de octubre (N00242)", "id_sistema": "001197445", "edicion": "00242",
     "mes": "10", "url_descarga": BASE + "18701030N00242.pdf&system=001197445&download=1"},
    # Pieza sin formato de fecha legible: se descarta (se recupera al volver a consultar la fuente).
    {"anio": "1870", "nombre_fasciculo": "18701031Ant ", "id_sistema": "001197445", "edicion": "00001",
     "mes": "01", "url_descarga": BASE + "18700118N00001.pdf&system=001197445&download=1"},
]


def test_es_principal():
    assert es_principal("00241") and es_principal("0001") and es_principal("")
    assert not es_principal("00241SUP") and not es_principal("Ant")


def test_parsear_suplementos_y_piezas_con_sufijo():
    sup = parsear_fasciculo(1870, "29 de octubre (N00241SUP)", BASE + "18701029N00241SUP.pdf&system=1")
    assert (sup.fecha, sup.edicion) == (date(1870, 10, 29), "00241SUP")
    ant = parsear_fasciculo(1856, "18560322Ant ", "x/BNA_S001186482_18560322Ant.pdf&system=1")
    assert (ant.fecha, ant.edicion) == (date(1856, 3, 22), "Ant")
    assert parsear_fasciculo(1870, "29 de octubre (N00241SUP)", "").edicion == "00241SUP"


def test_scraper_no_descarta_suplementos():
    html = """<a data-name="29 de octubre (N00241)" data-url="https://h/render.php?url=1/1870/BNA_S1_18701029N00241.pdf&amp;system=1"></a>
    <a data-name="29 de octubre (N00241SUP)" data-url="https://h/render.php?url=1/1870/BNA_S1_18701029N00241SUP.pdf&amp;system=1"></a>"""

    class R:
        status_code, text, headers = 200, html, {}

    class S:
        headers = {}

        def get(self, *a, **k):
            return R()

    fasc = HemerotecaBN(url="https://h", session=S()).fasciculos("1", "x", 1870)
    assert [f.edicion for f in fasc] == ["00241", "00241SUP"]
    assert fasc[1].url.endswith("N00241SUP.pdf&system=1&download=1")


def test_inventario_reconoce_suplementos(session, directorios):
    crear_pdf(directorios["descargas"], "la_nacion", date(1870, 10, 29), "00241SUP")
    inventario.escanear(session, directorios["descargas"])
    assert session.scalar(select(Ejemplar.edicion)) == "00241SUP"


def _importar_cache_1x(directorios, session):
    carpeta = directorios["cache"] / "nacion"
    carpeta.mkdir()
    (carpeta / "1870.json").write_text(json.dumps(CACHE_1X), encoding="utf-8")
    semilla.cargar_sistemas(session, directorios["sistemas"])
    semilla.cargar_cache_json(session, directorios["cache"])


def test_cache_1x_se_importa_desde_el_nombre(session, directorios):
    _importar_cache_1x(directorios, session)
    filas = {(f.fecha.day, f.edicion): f.url for f in session.scalars(select(FasciculoRemoto))}
    assert set(filas) == {(29, "00241"), (29, "00241SUP"), (30, "00242")}
    assert filas[(29, "00241SUP")].endswith("BNA_S001197445_18701029N00241SUP.pdf&system=001197445&download=1")


def test_reparar_lo_importado_por_la_version_2_0_0(session, directorios):
    semilla.cargar_sistemas(session, directorios["sistemas"])
    fp = vincular(session, "hemeroteca_bn", "001197445")
    ar = AnioRemoto(fuente_publicacion_id=fp.id, anio=1870)
    session.add(ar)
    session.flush()
    for d in CACHE_1X:  # tal cual lo guardaba la 2.0.0 (confiando en la URL)
        f = parsear_fasciculo(1870, "", d["url_descarga"])
        session.add(FasciculoRemoto(anio_remoto_id=ar.id, fecha=f.fecha, edicion=f.edicion,
                                    nombre=d["nombre_fasciculo"].strip(), url=d["url_descarga"]))
    session.commit()

    assert semilla.reparar_fasciculos(session) == 2  # el suplemento se corrige, "Ant" se borra
    filas = {(f.fecha, f.edicion): f.url for f in session.scalars(select(FasciculoRemoto))}
    assert set(filas) == {(date(1870, 10, 29), "00241"), (date(1870, 10, 29), "00241SUP"), (date(1870, 10, 30), "00242")}
    assert "18701029N00241SUP.pdf" in filas[(date(1870, 10, 29), "00241SUP")]
    assert semilla.reparar_fasciculos(session) == 0  # idempotente


def test_dia_existente_no_se_propone_como_faltante(client, cfg, directorios, catalogo_base):
    """Regresión del caso real: N00241 en disco + suplemento en la fuente."""
    from app import db
    from tests.test_descargas import procesar_pendientes

    crear_pdf(catalogo_base, "la_nacion", date(1870, 10, 29), "00241")
    crear_pdf(catalogo_base, "la_nacion", date(1870, 10, 30), "00242")
    with db.SessionLocal() as s:
        _importar_cache_1x(directorios, s)
    client.post("/api/catalogo/sincronizar")

    d = client.get("/api/publicaciones/la_nacion/anios/1870/meses/10").json()
    dia29 = {e["edicion"]: (e["estado"], e["principal"]) for e in d["dias"][28]["ediciones"]}
    assert dia29 == {"00241": ("en_biblioteca", True), "00241SUP": ("disponible", False)}
    assert [e["estado"] for e in d["dias"][29]["ediciones"]] == ["en_biblioteca"]
    assert (d["faltantes"], d["suplementos_faltantes"]) == (0, 1)
    r = client.get("/api/publicaciones/la_nacion/anios/1870").json()
    assert (r["meses"][9]["faltantes"], r["meses"][9]["suplementos_faltantes"]) == (0, 1)

    # La descarga de esos días ya no pide la URL inventada: solo el suplemento real.
    client.post("/api/descargas", json={"slug": "la_nacion", "anio": 1870, "mes": 10, "dias": [29, 30]})
    procesar_pendientes(cfg)
    t = client.get("/api/descargas").json()[0]
    assert (t["total"], t["omitidos"], t["descargados"], t["fallidos"]) == (3, 2, 1, 0)
    assert (cfg.directorio_descargas / "la_nacion/1870/10/la_nacion_18701029_N00241SUP.pdf").exists()
