"""Administración de las fuentes de descarga: alta, cambios, baja y prueba de conexión.

Cada cambio rearma el registro en memoria, así la búsqueda y las descargas lo usan sin reiniciar.
"""
import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.fuentes import motores, registro
from app.fuentes.base import FuenteError
from app.modelos import Ejemplar, FuenteDescarga, FuentePublicacion, TrabajoDescarga
from app.servicios.catalogo import FUENTES_LOCALES
from app.servicios.textos import normalizar

RE_ID = re.compile(r"^[a-z0-9_]{2,50}$")
RE_SIGLA = re.compile(r"^[A-Z0-9]{1,6}$")
RE_URL = re.compile(r"^https?://[^\s/$.?#][^\s]*$", re.IGNORECASE)
# Ids que no son sitios externos (p. ej. la digitalización propia): no se pueden usar para una fuente.
RESERVADOS = set(FUENTES_LOCALES)
EDITABLES = {"nombre", "sigla", "url", "verificar_ssl", "activa"}


class DatosInvalidos(ValueError):
    pass


class Conflicto(ValueError):
    pass


class NoExiste(LookupError):
    pass


def _uso(session: Session, fuente_id: str) -> dict:
    vinculos = session.scalar(select(func.count()).select_from(FuentePublicacion)
                              .where(FuentePublicacion.fuente == fuente_id)) or 0
    ejemplares = session.scalar(select(func.count()).select_from(Ejemplar).where(Ejemplar.fuente == fuente_id)) or 0
    pendientes = session.scalar(
        select(func.count()).select_from(TrabajoDescarga).join(FuentePublicacion)
        .where(FuentePublicacion.fuente == fuente_id, TrabajoDescarga.estado.in_(("pendiente", "en_curso")))
    ) or 0
    return {"publicaciones": vinculos, "ejemplares": ejemplares, "descargas_pendientes": pendientes}


def a_dict(session: Session, f: FuenteDescarga) -> dict:
    motor = motores.MOTORES.get(f.tipo)
    return {
        "id": f.id,
        "nombre": f.nombre,
        "sigla": f.sigla,
        "tipo": f.tipo,
        "motor": motor.nombre if motor else None,
        "url": f.url,
        "verificar_ssl": f.verificar_ssl,
        "activa": f.activa,
        "en_uso": registro.obtener(f.id) is not None,
        "creado": f.creado,
        "actualizado": f.actualizado,
        "uso": _uso(session, f.id),
    }


def listar(session: Session) -> list[dict]:
    filas = session.scalars(select(FuenteDescarga).order_by(FuenteDescarga.creado, FuenteDescarga.id))
    return [a_dict(session, f) for f in filas]


def obtener(session: Session, fuente_id: str) -> FuenteDescarga:
    f = session.get(FuenteDescarga, fuente_id)
    if f is None:
        raise NoExiste(f"No existe la fuente «{fuente_id}»")
    return f


# ---------------------------------------------------------------- validación
def _texto(valor, campo: str, minimo: int, maximo: int) -> str:
    if not isinstance(valor, str) or not minimo <= len(valor.strip()) <= maximo:
        raise DatosInvalidos(f"«{campo}» tiene que tener entre {minimo} y {maximo} caracteres")
    return valor.strip()


def _url(valor) -> str:
    url = _texto(valor, "url", 8, 500).rstrip("/")
    if not RE_URL.match(url):
        raise DatosInvalidos("La URL tiene que empezar con http:// o https:// (p. ej. https://sitio.gob.ar)")
    return url


def _sigla(valor) -> str:
    sigla = _texto(valor, "sigla", 1, 6).upper()
    if not RE_SIGLA.match(sigla):
        raise DatosInvalidos("La sigla lleva solo letras y números, hasta 6 (p. ej. BN)")
    return sigla


def _bool(valor, campo: str) -> bool:
    if not isinstance(valor, bool):
        raise DatosInvalidos(f"«{campo}» tiene que ser true o false")
    return valor


def sigla_desde_nombre(nombre: str) -> str:
    palabras = [p for p in normalizar(nombre).split() if len(p) > 2] or normalizar(nombre).split()
    return ("".join(p[0] for p in palabras)[:6] or "F").upper()


def id_desde_nombre(nombre: str) -> str:
    return normalizar(nombre).replace(" ", "_")[:50]


def _repetida(session: Session, tipo: str, url: str, salvo: str | None = None) -> None:
    q = select(FuenteDescarga).where(FuenteDescarga.tipo == tipo,
                                     func.lower(FuenteDescarga.url) == url.lower())
    otra = next((f for f in session.scalars(q) if f.id != salvo), None)
    if otra:
        raise Conflicto(f"Ese sitio ya está cargado como «{otra.nombre}» ({otra.id})")


# ------------------------------------------------------------------- cambios
def crear(session: Session, datos: dict) -> FuenteDescarga:
    nombre = _texto(datos.get("nombre"), "nombre", 2, 100)
    tipo = datos.get("tipo")
    if tipo not in motores.MOTORES:
        raise DatosInvalidos(f"Motor desconocido: {tipo!r}. Disponibles: {', '.join(motores.MOTORES)}")
    url = _url(datos.get("url"))
    sigla = _sigla(datos["sigla"]) if datos.get("sigla") else sigla_desde_nombre(nombre)
    fuente_id = (datos.get("id") or "").strip().lower() or id_desde_nombre(nombre)
    if not RE_ID.match(fuente_id):
        raise DatosInvalidos("El id lleva solo minúsculas, números y _ (2 a 50), p. ej. hemeroteca_cordoba")
    if fuente_id in RESERVADOS or session.get(FuenteDescarga, fuente_id) is not None:
        raise Conflicto(f"Ya existe una fuente con el id «{fuente_id}»")
    _repetida(session, tipo, url)
    fila = FuenteDescarga(
        id=fuente_id, nombre=nombre, sigla=sigla, tipo=tipo, url=url,
        verificar_ssl=_bool(datos.get("verificar_ssl", True), "verificar_ssl"),
        activa=_bool(datos.get("activa", True), "activa"),
    )
    session.add(fila)
    session.commit()
    registro.cargar(session)
    return fila


def modificar(session: Session, fuente_id: str, cambios: dict) -> FuenteDescarga:
    fila = obtener(session, fuente_id)
    fijos = set(cambios) - EDITABLES
    if fijos:
        raise DatosInvalidos(f"No se puede cambiar: {', '.join(sorted(fijos))}. El id y el motor quedan fijos "
                             "porque los usan los vínculos y los ejemplares; para otro motor, crear otra fuente.")
    if "nombre" in cambios:
        fila.nombre = _texto(cambios["nombre"], "nombre", 2, 100)
    if "sigla" in cambios:
        fila.sigla = _sigla(cambios["sigla"])
    if "url" in cambios:
        fila.url = _url(cambios["url"])
        _repetida(session, fila.tipo, fila.url, salvo=fila.id)
    for campo in ("verificar_ssl", "activa"):
        if campo in cambios:
            setattr(fila, campo, _bool(cambios[campo], campo))
    session.commit()
    registro.cargar(session)
    return fila


def eliminar(session: Session, fuente_id: str) -> None:
    fila = obtener(session, fuente_id)
    uso = _uso(session, fuente_id)
    if uso["publicaciones"] or uso["ejemplares"]:
        raise Conflicto(f"«{fila.nombre}» tiene {uso['publicaciones']} publicaciones vinculadas y "
                        f"{uso['ejemplares']} ejemplares descargados: desactivala en lugar de borrarla.")
    session.delete(fila)
    session.commit()
    registro.cargar(session)


def probar(session: Session, fuente_id: str, consulta: str) -> dict:
    """Hace una búsqueda real en el sitio para ver si responde y el motor lo entiende."""
    fila = obtener(session, fuente_id)
    try:
        fuente = registro.construir(fila)
    except KeyError:
        return {"ok": False, "error": f"El motor {fila.tipo!r} ya no existe en esta versión"}
    try:
        resultados = fuente.buscar(consulta)
    except FuenteError as e:
        return {"ok": False, "error": str(e)}
    return {
        "ok": True,
        "resultados": len(resultados),
        "ejemplos": [r.titulo for r in resultados[:5]],
        "aviso": None if resultados else "El sitio respondió pero no encontró nada: probá con otra palabra "
                                         "o revisá que la URL y el motor sean los correctos.",
    }
