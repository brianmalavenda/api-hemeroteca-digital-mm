"""Administración de las fuentes de descarga (/api/admin/fuentes)."""
import logging
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import db
from app.fuentes import motores, registro
from app.modelos import FuenteDescarga
from tests.conftest import FuenteFalsa

URL = "/api/admin/fuentes"
NUEVA = {"nombre": "Hemeroteca de Córdoba", "tipo": "hemeroteca_bn", "url": "https://hemeroteca.cba.test/"}


@pytest.fixture
def creadas(monkeypatch, fuente):
    """Reemplaza el motor real por uno falso, sin red. La fuente "hemeroteca_bn" sigue siendo la del fixture."""
    creadas = {}

    def crear(id_fuente, nombre, sigla, url, verificar_ssl):
        f = fuente if id_fuente == fuente.id else FuenteFalsa()
        if f is not fuente:
            f.agregar("900", "los-andes", "Los Andes", {1890: [(date(1890, 1, 2), "00001")]})
        f.id, f.nombre, f.sigla, f.url = id_fuente, nombre, sigla, url
        creadas[id_fuente] = f
        return f

    original = motores.MOTORES["hemeroteca_bn"]
    monkeypatch.setitem(motores.MOTORES, "hemeroteca_bn", motores.Motor(
        id=original.id, nombre=original.nombre, descripcion=original.descripcion,
        url_ejemplo=original.url_ejemplo, crear=crear))
    return creadas


def test_al_arrancar_se_carga_la_hemeroteca_bn(client, cfg):
    filas = client.get(URL).json()
    assert [(f["id"], f["sigla"], f["tipo"], f["activa"], f["url"]) for f in filas] == [
        ("hemeroteca_bn", "BN", "hemeroteca_bn", True, cfg.hemeroteca_url)]
    assert filas[0]["uso"] == {"publicaciones": 2, "ejemplares": 0, "descargas_pendientes": 0}
    motores_ = client.get(f"{URL}/motores").json()
    assert [m["id"] for m in motores_] == ["hemeroteca_bn"]


def test_agregar_una_fuente_la_deja_lista_para_buscar(client, creadas):
    r = client.post(URL, json=NUEVA)
    assert r.status_code == 201, r.text
    nueva = r.json()
    assert (nueva["id"], nueva["sigla"], nueva["url"], nueva["activa"], nueva["en_uso"]) == (
        "hemeroteca_de_cordoba", "HC", "https://hemeroteca.cba.test", True, True)

    publicas = client.get("/api/fuentes").json()
    assert [f["id"] for f in publicas] == ["hemeroteca_bn", "hemeroteca_de_cordoba"]
    encontrados = client.get("/api/fuentes/hemeroteca_de_cordoba/buscar", params={"q": "andes"}).json()
    assert [e["titulo"] for e in encontrados] == ["Los Andes"]
    # La propuesta de "buscar en otro sitio" ofrece las dos.
    propuesta = client.get("/api/consulta", params={"q": "Los Andes"}).json()["propuesta"]
    assert [f["id"] for f in propuesta["fuentes"]] == ["hemeroteca_bn", "hemeroteca_de_cordoba"]


def test_agregar_con_id_y_sigla_propios(client, creadas):
    r = client.post(URL, json={**NUEVA, "id": "cba", "sigla": "cba1", "verificar_ssl": False})
    assert r.status_code == 201
    assert (r.json()["id"], r.json()["sigla"], r.json()["verificar_ssl"]) == ("cba", "CBA1", False)


@pytest.mark.parametrize("datos, codigo, texto", [
    ({**NUEVA, "url": "hemeroteca.cba.test"}, 422, "http"),
    ({**NUEVA, "tipo": "otro"}, 422, "Motor desconocido"),
    ({**NUEVA, "sigla": "B-N"}, 422, "sigla"),
    ({**NUEVA, "id": "Con Espacios"}, 422, "id"),
    ({**NUEVA, "nombre": "x"}, 422, "nombre"),
    ({**NUEVA, "id": "hemeroteca_bn"}, 409, "Ya existe"),
    ({**NUEVA, "id": "digitalizacion_propia"}, 409, "Ya existe"),
    ({**NUEVA, "url": "https://HEMEROTECADIGITAL.bn.gob.ar/"}, 409, "ya está cargado"),
])
def test_datos_invalidos(client, creadas, datos, codigo, texto):
    r = client.post(URL, json=datos)
    assert r.status_code == codigo
    assert texto in r.json()["detail"]


def test_desactivar_la_saca_de_la_busqueda_pero_conserva_su_nombre(client, creadas, catalogo_base):
    r = client.patch(f"{URL}/hemeroteca_bn", json={"activa": False, "nombre": "BN vieja"})
    assert r.status_code == 200 and r.json()["activa"] is False and r.json()["en_uso"] is False
    assert client.get("/api/fuentes").json() == []
    assert client.get("/api/fuentes/hemeroteca_bn/buscar", params={"q": "nacional"}).status_code == 404
    pedido = client.post("/api/descargas", json={"fuente": "hemeroteca_bn", "slug": "el_nacional", "anio": 1852})
    assert pedido.status_code == 400 and "desactivada" in pedido.json()["detail"]
    # Los vínculos existentes se siguen viendo con su nombre.
    ficha = client.get("/api/publicaciones/el_nacional").json()
    assert ficha["fuentes"][0]["nombre"] == "BN vieja" and ficha["fuentes"][0]["activa"] is False

    assert client.patch(f"{URL}/hemeroteca_bn", json={"activa": True}).json()["en_uso"] is True
    assert [f["id"] for f in client.get("/api/fuentes").json()] == ["hemeroteca_bn"]


def test_el_id_y_el_motor_no_se_cambian(client, creadas):
    assert client.patch(f"{URL}/hemeroteca_bn", json={"tipo": "otro"}).status_code == 422
    assert client.patch(f"{URL}/hemeroteca_bn", json={"id": "otra"}).status_code == 422
    assert client.patch(f"{URL}/no_existe", json={"activa": False}).status_code == 404
    assert client.patch(f"{URL}/hemeroteca_bn", json={"url": "ftp://x"}).status_code == 422


def test_borrar_solo_si_nunca_se_uso(client, creadas):
    r = client.delete(f"{URL}/hemeroteca_bn")
    assert r.status_code == 409 and "desactivala" in r.json()["detail"]
    client.post(URL, json=NUEVA)
    assert client.delete(f"{URL}/hemeroteca_de_cordoba").status_code == 204
    assert client.delete(f"{URL}/hemeroteca_de_cordoba").status_code == 404
    assert [f["id"] for f in client.get("/api/fuentes").json()] == ["hemeroteca_bn"]


def test_probar_conexion(client, creadas, fuente):
    r = client.post(f"{URL}/hemeroteca_bn/probar", json={"consulta": "tribuna"}).json()
    assert r["ok"] is True and r["resultados"] == 1 and r["ejemplos"] == ["La Tribuna Nacional"]
    sin_nada = client.post(f"{URL}/hemeroteca_bn/probar", json={"consulta": "zzzz"}).json()
    assert sin_nada["ok"] is True and sin_nada["resultados"] == 0 and sin_nada["aviso"]
    fuente.caida = True
    caida = client.post(f"{URL}/hemeroteca_bn/probar", json={"consulta": "nacional"}).json()
    assert caida["ok"] is False and "503" in caida["error"]


@pytest.fixture
def client_con_clave(engine, cfg, fuente, catalogo_base):
    from app.main import crear_app

    cfg.clave_admin = "secreta"
    with TestClient(crear_app(cfg)) as c:
        yield c


def test_con_clave_admin_solo_entran_los_administradores(client_con_clave):
    c = client_con_clave
    assert c.get(URL).status_code == 401
    assert c.get(URL, headers={"Authorization": "Bearer otra"}).status_code == 401
    assert c.post(URL, json=NUEVA).status_code == 401
    assert c.get(URL, headers={"Authorization": "Bearer secreta"}).status_code == 200
    # La lista pública de fuentes (para buscar y descargar) no pide clave.
    assert c.get("/api/fuentes").status_code == 200


def test_cargar_ignora_motores_que_ya_no_existen(session, caplog):
    session.add_all([
        FuenteDescarga(id="vieja", nombre="Vieja", sigla="VJ", tipo="motor_borrado", url="https://v.test",
                       verificar_ssl=True, activa=True),
        FuenteDescarga(id="apagada", nombre="Apagada", sigla="AP", tipo="hemeroteca_bn", url="https://a.test",
                       verificar_ssl=True, activa=False),
    ])
    session.commit()
    with caplog.at_level(logging.ERROR):
        registro.cargar(session)
    assert registro.todas() == []
    assert "motor_borrado" in caplog.text
    assert registro.datos("vieja") == {"nombre": "Vieja", "sigla": "VJ"}
    assert registro.datos("apagada") == {"nombre": "Apagada", "sigla": "AP"}
    registro.limpiar()


def test_la_fuente_inicial_se_carga_una_sola_vez(session, cfg):
    registro.asegurar_por_defecto(session, cfg)
    session.get(FuenteDescarga, "hemeroteca_bn").activa = False
    session.commit()
    registro.asegurar_por_defecto(session, cfg)
    assert session.get(FuenteDescarga, "hemeroteca_bn").activa is False
    assert session.query(FuenteDescarga).count() == 1
    assert db.engine is not None
