"""El frontend se sirve y su JavaScript se ejecuta sin errores (contra un DOM mínimo, con node)."""
import shutil
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent


def test_index_y_estaticos(client):
    r = client.get("/")
    assert r.status_code == 200 and "app.js" in r.text
    js = client.get("/app.js")
    assert js.status_code == 200
    assert "localhost" not in js.text  # la URL de la API es relativa al sitio


def test_frontend_sin_cache(client):
    """Sin esto el navegador puede usar un app.js viejo contra la API nueva (undefined / NaN%)."""
    for ruta in ("/", "/app.js", "/style.css"):
        assert client.get(ruta).headers["cache-control"] == "no-cache"
    etag = client.get("/app.js").headers["etag"]
    assert client.get("/app.js", headers={"If-None-Match": etag}).status_code == 304
    assert 'class="solapas"' in client.get("/").text


@pytest.mark.skipif(shutil.which("node") is None, reason="node no está instalado")
def test_app_js_con_node():
    r = subprocess.run(
        ["node", str(RAIZ / "tests" / "frontend_smoke.mjs"), str(RAIZ / "static" / "app.js")],
        capture_output=True, text=True, timeout=60,
    )
    assert r.returncode == 0, r.stdout + r.stderr
