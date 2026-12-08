"""Conexión a la base de datos (PostgreSQL en producción, SQLite en desarrollo/tests)."""
from collections.abc import Iterator

from sqlalchemy import create_engine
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


def crear_tablas() -> None:
    from app import modelos  # noqa: F401  (registra los modelos en Base.metadata)

    assert engine is not None, "Llamar a configurar() antes"
    Base.metadata.create_all(engine)


def get_session() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session
