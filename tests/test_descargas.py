"""Cola de descargas: crea trabajos, baja solo lo que falta y actualiza el catálogo."""
import time
from datetime import date

import pytest

from app import db
from app.modelos import TrabajoDescarga
from app.servicios import descargas
from tests.conftest import crear_pdf


def procesar_pendientes(cfg):
    with db.SessionLocal() as s:
        while (t := descargas.siguiente_pendiente(s)) is not None:
            descargas.procesar_trabajo(s, t, cfg.directorio_descargas, pausa=0)


def test_descarga_de_mes_de_publicacion_existente(client, cfg, fuente):
    r = client.post("/api/descargas", json={"slug": "el_nacional", "anio": 1852, "mes": 6})
    assert r.status_code == 201
    trabajo = r.json()
    assert trabajo["estado"] == "pendiente"

    procesar_pendientes(cfg)
    t = client.get(f"/api/descargas/{trabajo['id']}").json()
    assert (t["estado"], t["total"], t["descargados"], t["omitidos"], t["fallidos"]) == ("completado", 2, 2, 0, 0)
    archivo = cfg.directorio_descargas / "el_nacional/1852/06/el_nacional_18520601_N0024.pdf"
    assert archivo.exists()
    # El mes ahora existe en el catálogo y ya no se propone buscarlo.
    r = client.get("/api/consulta", params={"q": "el nacional", "anio": 1852, "mes": 6}).json()
    assert r["resultados"][0]["propuesta"] is None
    assert r["resultados"][0]["existencia"]["dias"] == [1, 2]


def test_descarga_de_anio_completo_solo_baja_lo_que_falta(client, cfg, fuente):
    """Antes /descargar/anio llamaba a descargar_pdf con la firma vieja y fallaba siempre."""
    client.post("/api/descargas", json={"slug": "el_nacional", "anio": 1852})
    procesar_pendientes(cfg)
    t = client.get("/api/descargas").json()[0]
    assert (t["total"], t["descargados"], t["omitidos"]) == (5, 3, 2)
    descargadas = [c[1] for c in fuente.llamadas if c[0] == "descargar"]
    assert len(descargadas) == 3
    assert not any("18520501" in u for u in descargadas)


def test_archivo_en_disco_no_registrado_se_registra_sin_bajarlo(client, cfg, fuente):
    crear_pdf(cfg.directorio_descargas, "el_nacional", date(1852, 5, 4), "0003")  # aún no escaneado
    client.post("/api/descargas", json={"slug": "el_nacional", "anio": 1852, "mes": 5})
    procesar_pendientes(cfg)
    t = client.get("/api/descargas").json()[0]
    assert (t["descargados"], t["omitidos"]) == (0, 3)
    assert client.get("/api/publicaciones/el_nacional").json()["ejemplares"] == 4


def test_descarga_de_dias_elegidos(client, cfg, fuente):
    client.post("/api/descargas", json={"slug": "el_nacional", "anio": 1852, "mes": 6, "dias": [2]})
    procesar_pendientes(cfg)
    t = client.get("/api/descargas").json()[0]
    assert t["dias"] == [2]
    assert (t["total"], t["descargados"]) == (1, 1)


def test_descarga_de_publicacion_que_no_estaba_en_el_catalogo(client, cfg, fuente):
    r = client.post("/api/descargas", json={
        "id_remoto": "001319999", "slug_remoto": "tribuna-nacional", "titulo": "La Tribuna Nacional.",
        "anio": 1880, "mes": 3,
    })
    assert r.json()["publicacion"] == "la_tribuna_nacional"
    procesar_pendientes(cfg)
    assert (cfg.directorio_descargas / "la_tribuna_nacional/1880/03/la_tribuna_nacional_18800301_N00001.pdf").exists()
    r = client.get("/api/consulta", params={"q": "tribuna"}).json()
    assert r["propuesta"] is None
    assert r["resultados"][0]["ejemplares"] == 2


def test_fallas_parciales_y_totales(client, cfg, fuente):
    urls = {f.url for f in fuente.publicaciones["001186482"][2][1852] if f.fecha.month == 6}
    fuente.fallan = {sorted(urls)[0]}
    client.post("/api/descargas", json={"slug": "el_nacional", "anio": 1852, "mes": 6})
    procesar_pendientes(cfg)
    t = client.get("/api/descargas").json()[0]
    assert (t["estado"], t["descargados"], t["fallidos"]) == ("completado", 1, 1)
    assert "1852-06-01" in t["mensaje"]

    fuente.fallan = {f.url for f in fuente.publicaciones["001186482"][2][1853]}
    client.post("/api/descargas", json={"slug": "el_nacional", "anio": 1853})
    procesar_pendientes(cfg)
    assert client.get("/api/descargas").json()[0]["estado"] == "error"


def test_sitio_caido_marca_el_trabajo_con_error(client, cfg, fuente):
    fuente.caida = True
    client.post("/api/descargas", json={"slug": "el_nacional", "anio": 1853})
    procesar_pendientes(cfg)
    t = client.get("/api/descargas").json()[0]
    assert t["estado"] == "error" and "503" in t["mensaje"]


def test_periodo_sin_fasciculos(client, cfg):
    client.post("/api/descargas", json={"slug": "el_nacional", "anio": 1852, "mes": 12})
    procesar_pendientes(cfg)
    t = client.get("/api/descargas").json()[0]
    assert (t["estado"], t["total"]) == ("completado", 0)
    assert "no tiene fascículos" in t["mensaje"]


@pytest.mark.parametrize(
    "cuerpo,codigo",
    [
        ({"anio": 1852}, 422),  # sin slug ni id_remoto
        ({"slug": "el_nacional", "anio": 1852, "dias": [1]}, 422),  # días sin mes
        ({"slug": "el_nacional", "anio": 1852, "mes": 5, "dias": [40]}, 422),
        ({"slug": "el_nacional", "anio": 1852, "mes": 13}, 422),
        ({"slug": "no_existe", "anio": 1852}, 400),
        ({"slug": "la_nacion", "anio": 1870, "fuente": "otra"}, 400),
    ],
)
def test_validaciones(client, cuerpo, codigo):
    assert client.post("/api/descargas", json=cuerpo).status_code == codigo


def test_publicacion_sin_vinculo_con_la_fuente(client, catalogo_base):
    crear_pdf(catalogo_base, "correo_del_plata", date(1828, 1, 1), "001")
    client.post("/api/catalogo/sincronizar")
    r = client.post("/api/descargas", json={"slug": "correo_del_plata", "anio": 1828})
    assert r.status_code == 400 and "id_remoto" in r.json()["detail"]


def test_trabajo_inexistente(client):
    assert client.get("/api/descargas/999").status_code == 404


def test_trabajos_interrumpidos_se_retoman(client, session):
    client.post("/api/descargas", json={"slug": "el_nacional", "anio": 1852, "mes": 6})
    t = session.query(TrabajoDescarga).one()
    t.estado = "en_curso"
    session.commit()
    assert descargas.recuperar_interrumpidos(session) == 1
    assert descargas.siguiente_pendiente(session).id == t.id


def test_worker_en_segundo_plano(client, cfg, fuente):
    worker = descargas.Worker(db.SessionLocal, cfg.directorio_descargas, pausa=0, espera=0.05)
    worker.iniciar()
    try:
        tid = client.post("/api/descargas", json={"slug": "el_nacional", "anio": 1852, "mes": 6}).json()["id"]
        limite = time.time() + 10
        while time.time() < limite:
            estado = client.get(f"/api/descargas/{tid}").json()["estado"]
            if estado == "completado":
                break
            time.sleep(0.05)
        assert estado == "completado"
    finally:
        worker.detener()


def test_archivo_sin_edicion_cuenta_como_existente(client, cfg, fuente, catalogo_base):
    ruta = catalogo_base / "el_nacional" / "1852" / "06" / "el_nacional_18520601.pdf"
    ruta.parent.mkdir(parents=True)
    ruta.write_bytes(b"%PDF")
    client.post("/api/catalogo/sincronizar")
    client.get("/api/fuentes/hemeroteca_bn/publicaciones/001186482/anios/1852")
    d = client.get("/api/publicaciones/el_nacional/anios/1852/meses/6").json()
    assert [(e["edicion"], e["estado"]) for e in d["dias"][0]["ediciones"]] == [("0024", "en_biblioteca")]
    assert d["faltantes"] == 1

    client.post("/api/descargas", json={"slug": "el_nacional", "anio": 1852, "mes": 6})
    procesar_pendientes(cfg)
    t = client.get("/api/descargas").json()[0]
    assert (t["descargados"], t["omitidos"]) == (1, 1)
