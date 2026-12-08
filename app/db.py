"""Conexión a la base de datos (PostgreSQL en producción, SQLite en desarrollo/tests)."""
from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool


class Base(DeclarativeBase):
    pass


def crear_engine(url: str) -> Engine:
    if url.startswith("sqlite"):
        kwargs: dict = {"connect_args": {"check_same_thread": False}}
        if url in ("sqlite://", "sqlite:///:memory:"):
            kwargs["poolclass"] = StaticPool
        return create_engine(url, **kwargs)
    return create_engine(url, pool_pre_ping=True)


engine: Engine | None = None
SessionLocal: sessionmaker[Session] = sessionmaker(autoflush=False, expire_on_commit=False)


def configurar(url: str) -> Engine:
    """Crea el engine y deja SessionLocal apuntando a él. Devuelve el engine."""
    global engine
    engine = crear_engine(url)
    SessionLocal.configure(bind=engine)
    return engine


DIRECTORIO_MIGRACIONES = Path(__file__).parent / "migraciones"
REVISION_INICIAL = "0001"


def _config_alembic():
    from alembic.config import Config as AlembicConfig

    cfg = AlembicConfig()
    cfg.set_main_option("script_location", str(DIRECTORIO_MIGRACIONES))
    return cfg


def migrar(revision: str = "head") -> None:
    """Lleva la base a la última versión del esquema (migraciones de Alembic).

    Una base creada por la versión 2.0.0 (con `create_all`, sin tabla `alembic_version`)
    se marca primero como revisión inicial y después se actualiza, sin perder datos."""
    from alembic import command

    assert engine is not None, "Llamar a configurar() antes"
    cfg = _config_alembic()
    with engine.begin() as conexion:
        cfg.attributes["connection"] = conexion
        tablas = set(inspect(conexion).get_table_names())
        if "publicaciones" in tablas and "alembic_version" not in tablas:
            command.stamp(cfg, REVISION_INICIAL)
        command.upgrade(cfg, revision)


def crear_tablas() -> None:
    """Alias de migrar(), por compatibilidad."""
    migrar()


def get_session() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session
