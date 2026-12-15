"""fuentes de descarga configurables

Tabla `fuentes`: los sitios de búsqueda y descarga dejan de estar fijos en el código. La Hemeroteca Digital BN
se carga al arrancar la app (con HEMEROTECA_URL y VERIFICAR_SSL) si la tabla está vacía.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-15 12:00:00
"""
import sqlalchemy as sa
from alembic import op

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'fuentes',
        sa.Column('id', sa.String(length=50), nullable=False),
        sa.Column('nombre', sa.String(length=100), nullable=False),
        sa.Column('sigla', sa.String(length=6), nullable=False),
        sa.Column('tipo', sa.String(length=50), nullable=False),
        sa.Column('url', sa.String(length=500), nullable=False),
        sa.Column('verificar_ssl', sa.Boolean(), nullable=False),
        sa.Column('activa', sa.Boolean(), nullable=False),
        sa.Column('creado', sa.DateTime(timezone=True), nullable=False),
        sa.Column('actualizado', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )


def downgrade() -> None:
    op.drop_table('fuentes')
