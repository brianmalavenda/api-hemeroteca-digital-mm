"""Entorno de Alembic. Se usa desde app.db.migrar() con una conexión ya abierta,
o desde la línea de comandos (`alembic -c alembic.ini ...`) leyendo DATABASE_URL."""
from alembic import context
from sqlalchemy import engine_from_config, pool

from app import modelos  # noqa: F401  (registra los modelos)
from app.config import config as app_config
from app.db import Base

cfg = context.config
target_metadata = Base.metadata


def _configurar(connection):
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=True,  # SQLite necesita "batch" para alterar tablas
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


conexion = cfg.attributes.get("connection")
if conexion is not None:
    _configurar(conexion)
else:
    url = cfg.get_main_option("sqlalchemy.url") or app_config.database_url
    engine = engine_from_config({"sqlalchemy.url": url}, prefix="sqlalchemy.", poolclass=pool.NullPool)
    with engine.connect() as c:
        _configurar(c)
