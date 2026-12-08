"""esquema inicial

Revision ID: 0001
Revises: 
Create Date: 2026-12-08 12:30:06.803304
"""
from alembic import op
import sqlalchemy as sa


revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('publicaciones',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('slug', sa.String(length=200), nullable=False),
    sa.Column('nombre', sa.String(length=500), nullable=False),
    sa.Column('creado', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('publicaciones', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_publicaciones_slug'), ['slug'], unique=True)

    op.create_table('ejemplares',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('publicacion_id', sa.Integer(), nullable=False),
    sa.Column('fecha', sa.Date(), nullable=False),
    sa.Column('edicion', sa.String(length=20), nullable=False),
    sa.Column('ruta', sa.Text(), nullable=False),
    sa.Column('tamano', sa.Integer(), nullable=True),
    sa.Column('registrado', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['publicacion_id'], ['publicaciones.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('publicacion_id', 'fecha', 'edicion', name='uq_ejemplar')
    )
    with op.batch_alter_table('ejemplares', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_ejemplares_fecha'), ['fecha'], unique=False)
        batch_op.create_index(batch_op.f('ix_ejemplares_publicacion_id'), ['publicacion_id'], unique=False)

    op.create_table('fuentes_publicacion',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('publicacion_id', sa.Integer(), nullable=False),
    sa.Column('fuente', sa.String(length=50), nullable=False),
    sa.Column('id_remoto', sa.String(length=100), nullable=False),
    sa.Column('slug_remoto', sa.String(length=200), nullable=True),
    sa.Column('titulo_remoto', sa.String(length=500), nullable=True),
    sa.Column('anios_actualizado', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['publicacion_id'], ['publicaciones.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('fuente', 'id_remoto', name='uq_fuente_id_remoto')
    )
    with op.batch_alter_table('fuentes_publicacion', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_fuentes_publicacion_publicacion_id'), ['publicacion_id'], unique=False)

    op.create_table('anios_remotos',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('fuente_publicacion_id', sa.Integer(), nullable=False),
    sa.Column('anio', sa.Integer(), nullable=False),
    sa.Column('listado_en', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['fuente_publicacion_id'], ['fuentes_publicacion.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('fuente_publicacion_id', 'anio', name='uq_anio_remoto')
    )
    with op.batch_alter_table('anios_remotos', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_anios_remotos_fuente_publicacion_id'), ['fuente_publicacion_id'], unique=False)

    op.create_table('trabajos_descarga',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('publicacion_id', sa.Integer(), nullable=False),
    sa.Column('fuente_publicacion_id', sa.Integer(), nullable=False),
    sa.Column('anio', sa.Integer(), nullable=False),
    sa.Column('mes', sa.Integer(), nullable=True),
    sa.Column('dias', sa.String(length=200), nullable=True),
    sa.Column('estado', sa.String(length=20), nullable=False),
    sa.Column('total', sa.Integer(), nullable=False),
    sa.Column('descargados', sa.Integer(), nullable=False),
    sa.Column('omitidos', sa.Integer(), nullable=False),
    sa.Column('fallidos', sa.Integer(), nullable=False),
    sa.Column('mensaje', sa.Text(), nullable=True),
    sa.Column('creado', sa.DateTime(timezone=True), nullable=False),
    sa.Column('actualizado', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['fuente_publicacion_id'], ['fuentes_publicacion.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['publicacion_id'], ['publicaciones.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('trabajos_descarga', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_trabajos_descarga_estado'), ['estado'], unique=False)
        batch_op.create_index(batch_op.f('ix_trabajos_descarga_publicacion_id'), ['publicacion_id'], unique=False)

    op.create_table('fasciculos_remotos',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('anio_remoto_id', sa.Integer(), nullable=False),
    sa.Column('fecha', sa.Date(), nullable=False),
    sa.Column('edicion', sa.String(length=20), nullable=False),
    sa.Column('nombre', sa.String(length=200), nullable=False),
    sa.Column('url', sa.Text(), nullable=False),
    sa.ForeignKeyConstraint(['anio_remoto_id'], ['anios_remotos.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('anio_remoto_id', 'fecha', 'edicion', name='uq_fasciculo_remoto')
    )
    with op.batch_alter_table('fasciculos_remotos', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_fasciculos_remotos_anio_remoto_id'), ['anio_remoto_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_fasciculos_remotos_fecha'), ['fecha'], unique=False)



def downgrade() -> None:
    with op.batch_alter_table('fasciculos_remotos', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_fasciculos_remotos_fecha'))
        batch_op.drop_index(batch_op.f('ix_fasciculos_remotos_anio_remoto_id'))

    op.drop_table('fasciculos_remotos')
    with op.batch_alter_table('trabajos_descarga', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_trabajos_descarga_publicacion_id'))
        batch_op.drop_index(batch_op.f('ix_trabajos_descarga_estado'))

    op.drop_table('trabajos_descarga')
    with op.batch_alter_table('anios_remotos', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_anios_remotos_fuente_publicacion_id'))

    op.drop_table('anios_remotos')
    with op.batch_alter_table('fuentes_publicacion', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_fuentes_publicacion_publicacion_id'))

    op.drop_table('fuentes_publicacion')
    with op.batch_alter_table('ejemplares', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_ejemplares_publicacion_id'))
        batch_op.drop_index(batch_op.f('ix_ejemplares_fecha'))

    op.drop_table('ejemplares')
    with op.batch_alter_table('publicaciones', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_publicaciones_slug'))

    op.drop_table('publicaciones')
