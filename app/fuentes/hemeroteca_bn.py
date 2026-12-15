"""Fuente: Hemeroteca Digital de la Biblioteca Nacional Mariano Moreno.

Páginas que se usan:
- /results?query=...&filter=title&page=N  → buscador de colecciones (12 por página)
- /collection/{sistema}/{slug}             → ficha con los años disponibles
- /collection/{sistema}/{slug}/year/{anio} → lista de fascículos con `data-url` del PDF
"""
import re
from datetime import date
from pathlib import Path
from urllib.parse import quote

import requests
import urllib3
from bs4 import BeautifulSoup

from app.fuentes.base import FasciculoInfo, FuenteError, PublicacionRemota

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

MESES = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7,
    "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12,
}

RE_COLECCION = re.compile(r"/collection/(\d+)/([^/?#\"]+)/?$")
RE_ANIO = re.compile(r"/year/(\d{4})/?$")
# BNA_S001186482_18520501N0001.pdf → fecha 18520501, edición 0001 (4 o 5 dígitos, según el diario).
# Hay ediciones con sufijo: suplementos (BNA_S..._18701029N00241SUP.pdf) y casos como 18560322Ant.pdf.
RE_ARCHIVO = re.compile(r"_(\d{4})(\d{2})(\d{2})N?([0-9A-Za-z]*)\.pdf", re.IGNORECASE)
RE_NOMBRE = re.compile(r"^\s*(\d{1,2})\s+de\s+([a-záéíóú]+).*?\(N([0-9A-Za-z]+)\)", re.IGNORECASE)


def parsear_fasciculo(anio: int, nombre: str, url: str) -> FasciculoInfo | None:
    """Obtiene fecha y edición de un fascículo. Devuelve None si no tiene fecha válida."""
    m = RE_ARCHIVO.search(url)
    if m:
        a, mes, dia, edicion = int(m.group(1)), int(m.group(2)), int(m.group(3)), m.group(4)
    else:
        m = RE_NOMBRE.search(nombre)
        if not m:
            return None
        a, dia, edicion = anio, int(m.group(1)), m.group(3)
        mes = MESES.get(m.group(2).lower(), 0)
    try:
        fecha = date(a, mes, dia)
    except ValueError:  # "Sin fecha (N0000)", día 00, etc.
        return None
    if edicion.isdigit() and int(edicion) == 0:
        return None
    return FasciculoInfo(fecha=fecha, edicion=edicion, nombre=nombre.strip(), url=url)


def url_con_fasciculo(url: str, fecha: date, edicion: str) -> str:
    """Corrige la fecha y edición de una URL de PDF de la hemeroteca."""
    return RE_ARCHIVO.sub(f"_{fecha:%Y%m%d}N{edicion}.pdf", url, count=1)


class HemerotecaBN:
    id = "hemeroteca_bn"
    nombre = "Hemeroteca Digital BN"
    sigla = "BN"

    def __init__(
        self,
        url: str = "https://hemerotecadigital.bn.gob.ar",
        verificar_ssl: bool = True,
        session: requests.Session | None = None,
        timeout: float = 30,
        max_paginas_busqueda: int = 5,
        id_fuente: str | None = None,
        nombre: str | None = None,
        sigla: str | None = None,
    ):
        # Un mismo motor puede usarse para otro sitio con la misma plataforma: id, nombre y sigla son de cada sitio.
        self.id = id_fuente or type(self).id
        self.nombre = nombre or type(self).nombre
        self.sigla = sigla or type(self).sigla
        self.url = url.rstrip("/")
        self.verificar_ssl = verificar_ssl
        self.timeout = timeout
        self.max_paginas_busqueda = max_paginas_busqueda
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT, "Referer": self.url + "/"})
        if not verificar_ssl:
            urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

    # ---------------------------------------------------------------- HTTP
    def _get(self, url: str, **kwargs) -> requests.Response:
        try:
            r = self.session.get(url, timeout=self.timeout, verify=self.verificar_ssl, **kwargs)
        except requests.RequestException as e:
            raise FuenteError(f"No se pudo conectar con {self.nombre}: {e}") from e
        if r.status_code != 200:
            raise FuenteError(f"{self.nombre} respondió {r.status_code} para {url}")
        return r

    def _html(self, url: str, **kwargs) -> BeautifulSoup:
        return BeautifulSoup(self._get(url, **kwargs).text, "html.parser")

    # ------------------------------------------------------------- consultas
    def url_publicacion(self, id_remoto: str, slug_remoto: str) -> str:
        return f"{self.url}/collection/{quote(id_remoto)}/{quote(slug_remoto)}"

    def buscar(self, consulta: str) -> list[PublicacionRemota]:
        consulta = consulta.strip()
        if not consulta:
            return []
        resultados: dict[str, PublicacionRemota] = {}
        for pagina in range(1, self.max_paginas_busqueda + 1):
            params = {"query": consulta, "filter": "title"}
            if pagina > 1:
                params["page"] = str(pagina)
            soup = self._html(f"{self.url}/results", params=params)
            nuevos = 0
            for articulo in soup.find_all("article"):
                enlace = articulo.find("a", href=RE_COLECCION)
                if not enlace:
                    continue
                m = RE_COLECCION.search(enlace["href"])
                id_remoto, slug = m.group(1), m.group(2)
                if id_remoto in resultados:
                    continue
                titulo_tag = articulo.find(class_="card-title")
                titulo = (titulo_tag.get("title") or titulo_tag.get_text()).strip() if titulo_tag else slug
                datos = {}
                for div in articulo.select(".card-text div"):
                    texto = div.get_text(" ", strip=True)
                    if ":" in texto:
                        k, v = texto.split(":", 1)
                        datos[k.strip().lower()] = v.strip() or None
                resultados[id_remoto] = PublicacionRemota(
                    id_remoto=id_remoto,
                    slug_remoto=slug,
                    titulo=titulo,
                    url=self.url_publicacion(id_remoto, slug),
                    lugar=datos.get("lugar de publicación"),
                    editor=datos.get("editor"),
                )
                nuevos += 1
            if nuevos < 12:  # última página
                break
        return list(resultados.values())

    def titulo(self, id_remoto: str, slug_remoto: str) -> str | None:
        soup = self._html(self.url_publicacion(id_remoto, slug_remoto))
        h1 = soup.find("h1")
        return h1.get_text(strip=True) if h1 else None

    def slug_real(self, id_remoto: str, slug_remoto: str | None = None) -> str | None:
        """Slug que usa el sitio para la publicación (p. ej. "nacional-argentino").

        Sin el slug correcto, /collection/{id}/-/year/{anio} redirige a la ficha general y no trae
        fascículos. El sitio acepta cualquier slug en la ficha: se lee el real de la URL final
        (tras la redirección) o de los enlaces a los años."""
        if slug_remoto and slug_remoto != "-":
            return slug_remoto
        r = self._get(self.url_publicacion(id_remoto, "-"))
        m = RE_COLECCION.search(getattr(r, "url", "") or "")
        if m and m.group(1) == id_remoto and m.group(2) != "-":
            return m.group(2)
        soup = BeautifulSoup(r.text, "html.parser")
        patron = re.compile(rf'/collection/{re.escape(id_remoto)}/([^/?#"]+)/year/')
        for a in soup.find_all("a", href=patron):
            slug = patron.search(a["href"]).group(1)
            if slug != "-":
                return slug
        return None

    def anios_disponibles(self, id_remoto: str, slug_remoto: str) -> list[int]:
        soup = self._html(self.url_publicacion(id_remoto, slug_remoto))
        anios = set()
        for a in soup.find_all("a", href=RE_ANIO):
            if f"/collection/{id_remoto}/" in a["href"]:
                anios.add(int(RE_ANIO.search(a["href"]).group(1)))
        return sorted(anios)

    def fasciculos(self, id_remoto: str, slug_remoto: str, anio: int) -> list[FasciculoInfo]:
        slug_remoto = self.slug_real(id_remoto, slug_remoto) or slug_remoto
        soup = self._html(f"{self.url_publicacion(id_remoto, slug_remoto)}/year/{anio}")
        resultado: dict[tuple, FasciculoInfo] = {}
        for tag in soup.find_all("a", attrs={"data-name": True}):
            url = tag.get("data-url")
            if not url:
                continue
            if "download=1" not in url:
                url += "&download=1"
            f = parsear_fasciculo(anio, tag["data-name"], url)
            if f and f.fecha.year == anio:
                resultado.setdefault((f.fecha, f.edicion), f)
        return sorted(resultado.values(), key=lambda f: (f.fecha, f.edicion))

    def descargar(self, url: str, destino: Path) -> None:
        try:
            r = self.session.get(url, timeout=max(self.timeout, 60), verify=self.verificar_ssl, stream=True)
        except requests.RequestException as e:
            raise FuenteError(f"Error de conexión: {e}") from e
        with r:
            tipo = r.headers.get("Content-Type", "").lower()
            if r.status_code != 200 or "application/pdf" not in tipo:
                raise FuenteError(f"No se obtuvo un PDF (HTTP {r.status_code}, {tipo or 'sin tipo'})")
            destino.parent.mkdir(parents=True, exist_ok=True)
            temporal = destino.with_suffix(destino.suffix + ".part")
            try:
                with open(temporal, "wb") as f:
                    for chunk in r.iter_content(chunk_size=65536):
                        f.write(chunk)
                temporal.replace(destino)
            except Exception:
                temporal.unlink(missing_ok=True)
                raise
