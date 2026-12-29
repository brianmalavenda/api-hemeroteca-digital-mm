"""Inventario local: sincroniza la tabla `ejemplares` con lo que hay en la carpeta de la biblioteca.

Cada día de un diario puede estar de dos formas:
- PDF:   {slug}/{AAAA}/{MM}/{slug}_{AAAAMMDD}_N{edicion}.pdf   (un archivo por día)
- Fotos: {slug}/{AAAA}/{MM}/{DD}/*.jpg                          (una carpeta por día, una foto por página)
         o comprimidas en {slug}/{AAAA}/{MM}/{AAAA-MM-DD}.rar|.zip|.7z (o {DD}.rar)
Si un día está en PDF y en fotos, cuenta el PDF. Las carpetas de trabajo (p. ej. PROCESADO) se ignoran.
"""
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modelos import (
    AnioRemoto,
    Ejemplar,
    FasciculoRemoto,
    FuentePublicacion,
    Publicacion,
)
from app.servicios import codigos
from app.servicios.textos import nombre_desde_slug

# La edición es opcional: hay archivos viejos con el formato {slug}_{AAAAMMDD}.pdf
# La edición puede tener sufijo, p. ej. suplementos: {slug}_{AAAAMMDD}_N00241SUP.pdf
RE_PDF = re.compile(
    r"^(?P<slug>.+)_(?P<a>\d{4})(?P<m>\d{2})(?P<d>\d{2})(?:_N(?P<ed>[0-9A-Za-z]+))?\.pdf$", re.IGNORECASE
)


RE_ANIO = re.compile(r"^\d{4}$")
RE_MES_O_DIA = re.compile(r"^\d{2}$")
RE_COMPRIMIDO = re.compile(r"^(?:(?P<a>\d{4})-(?P<m>\d{2})-)?(?P<d>\d{2})\.(?:rar|zip|7z)$", re.IGNORECASE)
EXT_FOTOS = {".jpg", ".jpeg", ".png", ".heic", ".webp", ".tif", ".tiff"}


@dataclass
class EnDisco:
    ruta: Path
    formato: str = "pdf"
    paginas: int | None = None


def dias_en_fotos(carpeta_pub: Path) -> dict[date, EnDisco]:
    """Días que están en fotos: carpetas AAAA/MM/DD con imágenes, o AAAA/MM/AAAA-MM-DD.rar (o .zip/.7z)."""
    dias: dict[date, EnDisco] = {}
    for anio in (p for p in carpeta_pub.iterdir() if p.is_dir() and RE_ANIO.match(p.name)):
        for mes in (p for p in anio.iterdir() if p.is_dir() and RE_MES_O_DIA.match(p.name)):
            for item in mes.iterdir():
                try:
                    if item.is_dir() and RE_MES_O_DIA.match(item.name):
                        fotos = [f for f in item.iterdir() if f.is_file() and f.suffix.lower() in EXT_FOTOS]
                        if fotos:
                            fecha = date(int(anio.name), int(mes.name), int(item.name))
                            dias[fecha] = EnDisco(item, "fotos", len(fotos))
                    elif item.is_file() and (m := RE_COMPRIMIDO.match(item.name)):
                        if m["a"] and (m["a"], m["m"]) != (anio.name, mes.name):
                            continue  # el nombre dice otra fecha que la carpeta: no se adivina
                        fecha = date(int(anio.name), int(mes.name), int(m["d"]))
                        dias.setdefault(fecha, EnDisco(item, "fotos", None))
                except ValueError:  # p. ej. un día 31 en un mes de 30
                    continue
    return dias


def _tamano(e: EnDisco) -> int:
    if e.ruta.is_dir():
        return sum(f.stat().st_size for f in e.ruta.iterdir() if f.is_file() and f.suffix.lower() in EXT_FOTOS)
    return e.ruta.stat().st_size


def nombre_archivo(slug: str, fecha: date, edicion: str) -> str:
    """slug_AAAAMMDD_N<edición>.pdf; sin número de edición, slug_AAAAMMDD.pdf."""
    sufijo = f"_N{edicion}" if edicion else ""
    return f"{slug}_{fecha:%Y%m%d}{sufijo}.pdf"


def ruta_relativa(slug: str, fecha: date, edicion: str) -> Path:
    return Path(slug, f"{fecha:%Y}", f"{fecha:%m}", nombre_archivo(slug, fecha, edicion))


def parsear_pdf(nombre: str) -> tuple[date, str] | None:
    m = RE_PDF.match(nombre)
    if not m:
        return None
    try:
        return date(int(m["a"]), int(m["m"]), int(m["d"])), m["ed"] or ""
    except ValueError:
        return None


class Presencia:
    """¿Está en la biblioteca el fascículo (fecha, edición)?

    Un archivo sin número de edición cubre cualquier edición de esa fecha."""

    def __init__(self, ejemplares):
        self.claves = {(e.fecha, e.edicion) for e in ejemplares}
        self.fechas_sin_edicion = {e.fecha for e in ejemplares if not e.edicion}

    def __contains__(self, clave: tuple[date, str]) -> bool:
        return clave in self.claves or clave[0] in self.fechas_sin_edicion


def inferir_fuentes(session: Session, publicacion_id: int) -> int:
    """Completa la fuente de los ejemplares que no la tienen, si coinciden con un fascículo
    listado por alguna fuente vinculada. Devuelve cuántos se completaron."""
    sin_fuente = list(session.scalars(
        select(Ejemplar).where(Ejemplar.publicacion_id == publicacion_id, Ejemplar.fuente.is_(None))
    ))
    if not sin_fuente:
        return 0
    filas = session.execute(
        select(FasciculoRemoto.fecha, FasciculoRemoto.edicion, FuentePublicacion.fuente)
        .join(AnioRemoto, FasciculoRemoto.anio_remoto_id == AnioRemoto.id)
        .join(FuentePublicacion, AnioRemoto.fuente_publicacion_id == FuentePublicacion.id)
        .where(FuentePublicacion.publicacion_id == publicacion_id)
    ).all()
    por_clave = {(f, ed): fuente for f, ed, fuente in filas}
    por_fecha = {f: fuente for f, _, fuente in filas}
    completados = 0
    for e in sin_fuente:
        fuente = por_clave.get((e.fecha, e.edicion)) or (por_fecha.get(e.fecha) if not e.edicion else None)
        if fuente:
            e.fuente = fuente
            completados += 1
    return completados


@dataclass
class ResultadoEscaneo:
    publicaciones_nuevas: int = 0
    agregados: int = 0
    eliminados: int = 0
    ignorados: int = 0
    total: int = 0


def obtener_o_crear_publicacion(session: Session, slug: str, nombre: str | None = None) -> tuple[Publicacion, bool]:
    pub = session.scalar(select(Publicacion).where(Publicacion.slug == slug))
    if pub:
        return pub, False
    nombre = nombre or nombre_desde_slug(slug)
    pub = Publicacion(slug=slug, nombre=nombre, codigo=codigos.codigo_libre(session, nombre))
    session.add(pub)
    session.flush()
    return pub, True


def escanear(session: Session, directorio: Path) -> ResultadoEscaneo:
    """Recorre la biblioteca y deja la tabla de ejemplares igual a lo que hay en disco (PDF y fotos)."""
    from app.servicios.catalogo import FUENTE_FOTOS  # catalogo importa este módulo

    res = ResultadoEscaneo()
    if not directorio.is_dir():
        return res

    for carpeta in sorted(p for p in directorio.iterdir() if p.is_dir()):
        slug = carpeta.name
        en_disco: dict[tuple[date, str], EnDisco] = {}
        for pdf in carpeta.rglob("*.pdf"):
            datos = parsear_pdf(pdf.name)
            if not datos:
                res.ignorados += 1
                continue
            en_disco.setdefault(datos, EnDisco(pdf))
        con_pdf = {f for f, _ in en_disco}
        for fecha, fotos in dias_en_fotos(carpeta).items():
            if fecha not in con_pdf:
                en_disco[(fecha, "")] = fotos

        pub = session.scalar(select(Publicacion).where(Publicacion.slug == slug))
        if not pub and not en_disco:
            continue
        if not pub:
            pub, _ = obtener_o_crear_publicacion(session, slug)
            res.publicaciones_nuevas += 1

        existentes = {(e.fecha, e.edicion): e for e in session.scalars(
            select(Ejemplar).where(Ejemplar.publicacion_id == pub.id)
        )}
        for clave, item in en_disco.items():
            ruta = item.ruta.relative_to(directorio).as_posix()
            fuente = FUENTE_FOTOS if item.formato == "fotos" else None
            e = existentes.get(clave)
            if e:
                if e.formato != item.formato:  # pasó de fotos a PDF o al revés: la fuente se vuelve a deducir
                    e.fuente = fuente
                    e.tamano = _tamano(item)
                e.ruta, e.formato, e.paginas = ruta, item.formato, item.paginas
                continue
            session.add(Ejemplar(publicacion_id=pub.id, fecha=clave[0], edicion=clave[1], ruta=ruta,
                                 tamano=_tamano(item), formato=item.formato, paginas=item.paginas, fuente=fuente))
            res.agregados += 1
        for clave, ejemplar in existentes.items():
            if clave not in en_disco:
                session.delete(ejemplar)
                res.eliminados += 1
        res.total += len(en_disco)
        session.flush()
        inferir_fuentes(session, pub.id)

    # Ejemplares de publicaciones cuya carpeta ya no existe.
    carpetas = {p.name for p in directorio.iterdir() if p.is_dir()}
    for ejemplar in session.scalars(select(Ejemplar).join(Publicacion).where(Publicacion.slug.not_in(carpetas))):
        session.delete(ejemplar)
        res.eliminados += 1

    session.commit()
    return res
