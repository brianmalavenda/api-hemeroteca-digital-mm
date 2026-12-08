"""fuente de cada ejemplar

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-08 12:30:17.708976
"""
from alembic import op
import sqlalchemy as sa


revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('ejemplares', schema=None) as batch_op:
        batch_op.add_column(sa.Column('fuente', sa.String(length=50), nullable=True))
        batch_op.create_index(batch_op.f('ix_ejemplares_fuente'), ['fuente'], unique=False)



def downgrade() -> None:
    with op.batch_alter_table('ejemplares', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_ejemplares_fuente'))
        batch_op.drop_column('fuente')

