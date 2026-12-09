"""Código de cada publicación: su identificador en los nombres de archivo de las otras apps.

La web es la fuente de verdad del catálogo. La app de fotos y la App Digitalizador toman el código de
`GET /api/publicaciones` y lo usan para nombrar archivos y carpetas (`ElNacional_18530514_...`). El `slug`
no sirve para eso: lleva `_`, que en esos nombres separa los parámetros.

Reglas: solo letras y números (2 a 30), único sin distinguir mayúsculas. Se asigna solo al crear la
publicación a partir de su nombre (`El Nacional` → `ElNacional`) y un administrador puede corregirlo.
"""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modelos import Publicacion
from app.servicios.textos import RE_CODIGO, codigo_con_sufijo, codigo_desde_texto


class CodigoInvalido(ValueError):
    pass


class CodigoOcupado(ValueError):
    def __init__(self, mensaje: str, slug: str):
        super().__init__(mensaje)
        self.slug = slug


def _ocupados(session: Session, excluir_id: int | None = None) -> set[str]:
    q = select(func.lower(Publicacion.codigo)).where(Publicacion.codigo.is_not(None))
    if excluir_id is not None:
        q = q.where(Publicacion.id != excluir_id)
    return set(session.scalars(q))


def codigo_libre(session: Session, texto: str) -> str:
    """Código propuesto para una publicación nueva, sin chocar con los existentes."""
    return codigo_con_sufijo(codigo_desde_texto(texto), _ocupados(session))


def cambiar(session: Session, pub: Publicacion, codigo: str) -> Publicacion:
    """Corrige el código de una publicación. ⚠️ Los archivos ya nombrados con el código anterior no cambian."""
    codigo = (codigo or "").strip()
    if not RE_CODIGO.match(codigo):
        raise CodigoInvalido("El código solo puede tener letras y números, sin espacios ni «_» (de 2 a 30)")
    otra = session.scalar(
        select(Publicacion).where(func.lower(Publicacion.codigo) == codigo.lower(), Publicacion.id != pub.id)
    )
    if otra is not None:
        raise CodigoOcupado(f"El código «{codigo}» ya lo usa «{otra.nombre}»", otra.slug)
    pub.codigo = codigo
    session.commit()
    return pub
