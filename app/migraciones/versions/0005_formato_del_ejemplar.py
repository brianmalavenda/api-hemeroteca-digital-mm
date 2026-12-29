"""formato de cada ejemplar: PDF o fotos

Un día del diario puede estar como PDF (un archivo) o como fotos (una carpeta por día con una foto por página,
o un .rar/.zip con esas fotos). `paginas` es la cantidad de fotos cuando se pueden contar.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-18 12:00:00
"""
import sqlalchemy as sa
from alembic import op

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('ejemplares') as b:
        b.add_column(sa.Column('formato', sa.String(length=10), nullable=False, server_default='pdf'))
        b.add_column(sa.Column('paginas', sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('ejemplares') as b:
        b.drop_column('paginas')
        b.drop_column('formato')
