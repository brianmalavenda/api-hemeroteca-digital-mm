"""Utilidades de texto: normalización para búsquedas y armado de slugs y códigos."""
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


LARGO_CODIGO = 30
RE_CODIGO = re.compile(r"^[A-Za-z0-9]{2,30}$")


def codigo_desde_texto(texto: str) -> str:
    """'El Nacional : periódico comercial' → 'ElNacional'.

    El código identifica a la publicación en los nombres de archivo de las otras apps (fotos, Digitalizador):
    `ElNacional_18530514_M_p01_1-1_0102.jpg`. Por eso solo lleva letras y números, nunca `_`."""
    palabras = (normalizar(texto.split(":")[0]) or normalizar(texto)).split()
    codigo = "".join(p.capitalize() for p in palabras)[:LARGO_CODIGO]
    return codigo if len(codigo) >= 2 else f"Publicacion{codigo}"


def codigo_con_sufijo(base: str, ocupados: set[str]) -> str:
    """`base`, o `base2`, `base3`… si ya está usado. `ocupados` va en minúsculas: dos códigos que solo difieren
    en mayúsculas chocarían en Windows, donde los nombres de archivo no distinguen mayúsculas."""
    if base.lower() not in ocupados:
        return base
    n = 2
    while True:
        sufijo = str(n)
        codigo = base[: LARGO_CODIGO - len(sufijo)] + sufijo
        if codigo.lower() not in ocupados:
            return codigo
        n += 1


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
