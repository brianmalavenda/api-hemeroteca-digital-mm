"""Modelos de la base de datos del catálogo de existencias.

- Publicacion: un diario/revista del catálogo. `slug` es el nombre de su carpeta en download/; `codigo`,
  su identificador en los nombres de archivo de las otras apps.
- FuentePublicacion: dónde se puede descargar una publicación (p. ej. Hemeroteca BN, sistema 001186482).
- Ejemplar: un fascículo que YA está en la biblioteca local (existencia).
- AnioRemoto / FasciculoRemoto: caché de lo que ofrece la fuente (reemplaza a cache/*.json).
- TrabajoDescarga: cola persistente de descargas.
- FuenteDescarga: sitios de búsqueda y descarga configurados por los administradores.
"""
from datetime import date, datetime, timezone

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def ahora() -> datetime:
    return datetime.now(timezone.utc)


def es_principal(edicion: str) -> bool:
    """Edición regular (numérica o sin número). Las que tienen sufijo son complementos:
    suplementos ("00241SUP") u otras piezas sueltas ("Ant")."""
    return edicion == "" or edicion.isdigit()


class FuenteDescarga(Base):
    """Sitio donde se buscan y descargan publicaciones (p. ej. la Hemeroteca Digital BN).

    `tipo` es el motor que sabe leer ese sitio (ver app/fuentes/motores.py): un sitio nuevo con una plataforma
    ya conocida se agrega desde la página de administración; una plataforma nueva necesita su motor en código.
    `id` queda guardado en los vínculos y en los ejemplares, por eso no se puede cambiar."""

    __tablename__ = "fuentes"

    id: Mapped[str] = mapped_column(String(50), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(100))
    sigla: Mapped[str] = mapped_column(String(6))
    tipo: Mapped[str] = mapped_column(String(50))
    url: Mapped[str] = mapped_column(String(500))
    verificar_ssl: Mapped[bool] = mapped_column(Boolean, default=True)
    activa: Mapped[bool] = mapped_column(Boolean, default=True)
    creado: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=ahora)
    actualizado: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=ahora, onupdate=ahora)


class Publicacion(Base):
    __tablename__ = "publicaciones"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    # Identificador en los nombres de archivo de las otras apps (app de fotos, Digitalizador): solo letras y
    # números, p. ej. "ElNacional". Ver app/servicios/codigos.py.
    codigo: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    nombre: Mapped[str] = mapped_column(String(500))
    creado: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=ahora)

    fuentes: Mapped[list["FuentePublicacion"]] = relationship(
        back_populates="publicacion", cascade="all, delete-orphan"
    )
    ejemplares: Mapped[list["Ejemplar"]] = relationship(
        back_populates="publicacion", cascade="all, delete-orphan"
    )


class FuentePublicacion(Base):
    __tablename__ = "fuentes_publicacion"
    __table_args__ = (UniqueConstraint("fuente", "id_remoto", name="uq_fuente_id_remoto"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    publicacion_id: Mapped[int] = mapped_column(ForeignKey("publicaciones.id", ondelete="CASCADE"), index=True)
    fuente: Mapped[str] = mapped_column(String(50))
    id_remoto: Mapped[str] = mapped_column(String(100))
    slug_remoto: Mapped[str | None] = mapped_column(String(200))
    titulo_remoto: Mapped[str | None] = mapped_column(String(500))
    anios_actualizado: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    publicacion: Mapped[Publicacion] = relationship(back_populates="fuentes")
    anios: Mapped[list["AnioRemoto"]] = relationship(
        back_populates="fuente_publicacion", cascade="all, delete-orphan"
    )


class AnioRemoto(Base):
    """Un año que la fuente declara tener. `listado_en` indica si ya se bajó su lista de fascículos."""

    __tablename__ = "anios_remotos"
    __table_args__ = (UniqueConstraint("fuente_publicacion_id", "anio", name="uq_anio_remoto"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    fuente_publicacion_id: Mapped[int] = mapped_column(
        ForeignKey("fuentes_publicacion.id", ondelete="CASCADE"), index=True
    )
    anio: Mapped[int] = mapped_column(Integer)
    listado_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    fuente_publicacion: Mapped[FuentePublicacion] = relationship(back_populates="anios")
    fasciculos: Mapped[list["FasciculoRemoto"]] = relationship(
        back_populates="anio_remoto", cascade="all, delete-orphan"
    )


class FasciculoRemoto(Base):
    __tablename__ = "fasciculos_remotos"
    __table_args__ = (UniqueConstraint("anio_remoto_id", "fecha", "edicion", name="uq_fasciculo_remoto"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    anio_remoto_id: Mapped[int] = mapped_column(ForeignKey("anios_remotos.id", ondelete="CASCADE"), index=True)
    fecha: Mapped[date] = mapped_column(Date, index=True)
    edicion: Mapped[str] = mapped_column(String(20))
    nombre: Mapped[str] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(Text)

    anio_remoto: Mapped[AnioRemoto] = relationship(back_populates="fasciculos")


class Ejemplar(Base):
    """Fascículo presente en la biblioteca local. `edicion` puede tener sufijo (p. ej. "00241SUP")."""

    __tablename__ = "ejemplares"
    __table_args__ = (UniqueConstraint("publicacion_id", "fecha", "edicion", name="uq_ejemplar"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    publicacion_id: Mapped[int] = mapped_column(ForeignKey("publicaciones.id", ondelete="CASCADE"), index=True)
    fecha: Mapped[date] = mapped_column(Date, index=True)
    edicion: Mapped[str] = mapped_column(String(20))
    ruta: Mapped[str] = mapped_column(Text)
    tamano: Mapped[int | None] = mapped_column(Integer)
    # "pdf" (un archivo) o "fotos" (carpeta del día con una foto por página, o un .rar/.zip con ellas).
    formato: Mapped[str] = mapped_column(String(10), default="pdf", server_default="pdf")
    paginas: Mapped[int | None] = mapped_column(Integer)  # cantidad de fotos, si se pueden contar
    # De qué sitio vino (p. ej. "hemeroteca_bn"). None = no se sabe (archivo cargado a mano).
    fuente: Mapped[str | None] = mapped_column(String(50), index=True)
    registrado: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=ahora)

    publicacion: Mapped[Publicacion] = relationship(back_populates="ejemplares")


class TrabajoDescarga(Base):
    __tablename__ = "trabajos_descarga"

    id: Mapped[int] = mapped_column(primary_key=True)
    publicacion_id: Mapped[int] = mapped_column(ForeignKey("publicaciones.id", ondelete="CASCADE"), index=True)
    fuente_publicacion_id: Mapped[int] = mapped_column(ForeignKey("fuentes_publicacion.id", ondelete="CASCADE"))
    anio: Mapped[int] = mapped_column(Integer)
    mes: Mapped[int | None] = mapped_column(Integer)
    # Días concretos separados por coma ("1,3,15"); vacío = todo el mes/año.
    dias: Mapped[str | None] = mapped_column(String(200))
    # pendiente | en_curso | completado | error
    estado: Mapped[str] = mapped_column(String(20), default="pendiente", index=True)
    total: Mapped[int] = mapped_column(Integer, default=0)
    descargados: Mapped[int] = mapped_column(Integer, default=0)
    omitidos: Mapped[int] = mapped_column(Integer, default=0)
    fallidos: Mapped[int] = mapped_column(Integer, default=0)
    mensaje: Mapped[str | None] = mapped_column(Text)
    creado: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=ahora)
    actualizado: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=ahora, onupdate=ahora)

    publicacion: Mapped[Publicacion] = relationship()
    fuente_publicacion: Mapped[FuentePublicacion] = relationship()
