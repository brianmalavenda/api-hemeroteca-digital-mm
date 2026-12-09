"""código de cada publicación

Identificador en los nombres de archivo de las otras apps (app de fotos, Digitalizador): solo letras y
números, único sin distinguir mayúsculas. A las publicaciones existentes se les asigna a partir del nombre
(«El Nacional» → «ElNacional»).

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-09 18:00:00
"""
import re
import unicodedata

import sqlalchemy as sa
from alembic import op

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None

# Copia congelada de app/servicios/textos.py (codigo_desde_texto y codigo_con_sufijo): si esas funciones
# cambian más adelante, esta migración tiene que seguir dando el mismo resultado.
LARGO = 30


def _codigo(texto: str) -> str:
    def normalizar(t: str) -> str:
        t = unicodedata.normalize("NFKD", t or "")
        t = "".join(c for c in t if not unicodedata.combining(c)).lower()
        t = re.sub(r"[_\-]+", " ", t)
        t = re.sub(r"[^a-z0-9 ]+", " ", t)
        return re.sub(r"\s+", " ", t).strip()

    palabras = (normalizar(texto.split(":")[0]) or normalizar(texto)).split()
    codigo = "".join(p.capitalize() for p in palabras)[:LARGO]
    return codigo if len(codigo) >= 2 else f"Publicacion{codigo}"


def _libre(base: str, ocupados: set[str]) -> str:
    if base.lower() not in ocupados:
        return base
    n = 2
    while True:
        codigo = base[: LARGO - len(str(n))] + str(n)
        if codigo.lower() not in ocupados:
            return codigo
        n += 1


def upgrade() -> None:
    with op.batch_alter_table('publicaciones', schema=None) as batch_op:
        batch_op.add_column(sa.Column('codigo', sa.String(length=30), nullable=True))

    conexion = op.get_bind()
    ocupados: set[str] = set()
    for id_, nombre, slug in conexion.execute(sa.text("SELECT id, nombre, slug FROM publicaciones ORDER BY id")):
        codigo = _libre(_codigo(nombre or slug), ocupados)
        ocupados.add(codigo.lower())
        conexion.execute(sa.text("UPDATE publicaciones SET codigo = :c WHERE id = :i"), {"c": codigo, "i": id_})

    with op.batch_alter_table('publicaciones', schema=None) as batch_op:
        batch_op.alter_column('codigo', existing_type=sa.String(length=30), nullable=False)
        batch_op.create_index(batch_op.f('ix_publicaciones_codigo'), ['codigo'], unique=True)


def downgrade() -> None:
    with op.batch_alter_table('publicaciones', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_publicaciones_codigo'))
        batch_op.drop_column('codigo')
