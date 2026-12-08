"""Utilidades de texto: normalización para búsquedas y armado de slugs."""
import re
import unicodedata


def normalizar(texto: str) -> str:
    """Minúsculas, sin tildes, con '_' y '-' como espacios y espacios simples."""
    texto = unicodedata.normalize("NFKD", texto or "")
    texto = "".join(c for c in texto if not unicodedata.combining(c)).lower()
    texto = re.sub(r"[_\-]+", " ", texto)
    texto = re.sub(r"[^a-z0-9 ]+", " ", texto)
    return re.sub(r"\s+", " ", texto).strip()


def slugificar(texto: str) -> str:
    """'El Nacional : periódico...' → 'el_nacional_periodico'. Formato de carpeta de download/."""
    base = normalizar(texto.split(":")[0]) or normalizar(texto)
    return base.replace(" ", "_")[:120] or "publicacion"


def nombre_desde_slug(slug: str) -> str:
    """'la_nacion_argentina' → 'La Nacion Argentina'."""
    return " ".join(p.capitalize() for p in re.split(r"[_\-]+", slug) if p)


def coincide(consulta: str, *textos: str) -> bool:
    """True si todas las palabras de la consulta aparecen en alguno de los textos."""
    palabras = normalizar(consulta).split()
    if not palabras:
        return True
    pajar = " ".join(normalizar(t) for t in textos if t)
    return all(p in pajar for p in palabras)
