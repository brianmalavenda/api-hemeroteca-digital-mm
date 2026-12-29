"""Cola persistente de descargas y el worker que la procesa.

Los trabajos se guardan en la base, así que sobreviven a un reinicio (lo que estaba
"en_curso" vuelve a "pendiente" al arrancar). Hay un único worker con pausa de
cortesía entre descargas; solo baja los fascículos que faltan en la biblioteca.
"""
import logging
import threading
import time
from collections.abc import Callable
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from app.fuentes import registro
from app.fuentes.base import FuenteError
from app.modelos import Ejemplar, FuentePublicacion, Publicacion, TrabajoDescarga
from app.servicios.inventario import Presencia, ruta_relativa
from app.servicios.remoto import fasciculos_remotos, vincular

log = logging.getLogger(__name__)


class SolicitudInvalida(ValueError):
    pass


def crear_trabajo(
    session: Session,
    fuente_id: str,
    anio: int,
    mes: int | None = None,
    dias: list[int] | None = None,
    slug: str | None = None,
    id_remoto: str | None = None,
    slug_remoto: str | None = None,
    titulo: str | None = None,
) -> TrabajoDescarga:
    """Crea un trabajo. Se identifica la publicación por `slug` local o por `id_remoto` en la fuente."""
    if registro.obtener(fuente_id) is None:
        raise SolicitudInvalida(f"Fuente desconocida o desactivada: {fuente_id}")
    if dias and not mes:
        raise SolicitudInvalida("Para elegir días hay que indicar el mes")

    if id_remoto:
        fp = vincular(session, fuente_id, id_remoto, slug_remoto=slug_remoto, titulo=titulo)
    elif slug:
        pub = session.scalar(select(Publicacion).where(Publicacion.slug == slug))
        if pub is None:
            raise SolicitudInvalida(f"No existe la publicación {slug}")
        fp = next((f for f in pub.fuentes if f.fuente == fuente_id), None)
        if fp is None:
            raise SolicitudInvalida(f"{pub.nombre} no está vinculada con {fuente_id}; indicar id_remoto")
    else:
        raise SolicitudInvalida("Indicar slug o id_remoto")

    trabajo = TrabajoDescarga(
        publicacion_id=fp.publicacion_id,
        fuente_publicacion_id=fp.id,
        anio=anio,
        mes=mes,
        dias=",".join(str(d) for d in sorted(set(dias))) if dias else None,
        estado="pendiente",
    )
    session.add(trabajo)
    session.commit()
    session.refresh(trabajo)
    despertar()
    return trabajo


def a_dict(t: TrabajoDescarga) -> dict:
    return {
        "id": t.id,
        "publicacion": t.publicacion.slug,
        "nombre": t.publicacion.nombre,
        "fuente": t.fuente_publicacion.fuente,
        "anio": t.anio,
        "mes": t.mes,
        "dias": [int(d) for d in t.dias.split(",")] if t.dias else None,
        "estado": t.estado,
        "total": t.total,
        "descargados": t.descargados,
        "omitidos": t.omitidos,
        "fallidos": t.fallidos,
        "mensaje": t.mensaje,
        "creado": t.creado,
        "actualizado": t.actualizado,
    }


def procesar_trabajo(
    session: Session,
    trabajo: TrabajoDescarga,
    directorio: Path,
    pausa: float = 0.5,
    dormir: Callable[[float], None] = time.sleep,
) -> TrabajoDescarga:
    fp: FuentePublicacion = trabajo.fuente_publicacion
    pub: Publicacion = trabajo.publicacion
    fuente = registro.obtener(fp.fuente)
    trabajo.estado = "en_curso"
    trabajo.mensaje = None
    session.commit()

    if fuente is None:
        trabajo.estado, trabajo.mensaje = "error", f"Fuente {fp.fuente} no disponible"
        session.commit()
        return trabajo

    try:
        fasciculos = fasciculos_remotos(session, fuente, fp, trabajo.anio)
    except FuenteError as e:
        trabajo.estado, trabajo.mensaje = "error", str(e)
        session.commit()
        return trabajo

    dias = {int(d) for d in trabajo.dias.split(",")} if trabajo.dias else None
    seleccion = [
        f for f in fasciculos
        if (trabajo.mes is None or f.fecha.month == trabajo.mes) and (dias is None or f.fecha.day in dias)
    ]
    trabajo.total = len(seleccion)
    trabajo.descargados = trabajo.omitidos = trabajo.fallidos = 0
    session.commit()

    todos = list(session.scalars(select(Ejemplar).where(Ejemplar.publicacion_id == pub.id)))
    existentes = {(e.fecha, e.edicion): e for e in todos}
    # Los días que solo tenemos en fotos no frenan la descarga: si la fuente tiene el PDF, conviene bajarlo.
    sin_edicion = Presencia([e for e in todos if e.formato == "pdf"]).fechas_sin_edicion
    errores = []
    for f in seleccion:
        rel = ruta_relativa(pub.slug, f.fecha, f.edicion)
        destino = directorio / rel
        ejemplar = existentes.get((f.fecha, f.edicion))
        if f.fecha in sin_edicion and ejemplar is None:  # ya está, en un archivo sin número de edición
            trabajo.omitidos += 1
            continue
        if destino.exists() or (ejemplar and (directorio / ejemplar.ruta).exists()):
            if ejemplar is None:
                session.add(Ejemplar(publicacion_id=pub.id, fecha=f.fecha, edicion=f.edicion,
                                     ruta=str(rel), tamano=destino.stat().st_size, fuente=fp.fuente))
            trabajo.omitidos += 1
            session.commit()
            continue
        try:
            fuente.descargar(f.url, destino)
        except (FuenteError, OSError) as e:
            trabajo.fallidos += 1
            errores.append(f"{f.fecha:%Y-%m-%d} N{f.edicion}: {e}")
            log.warning("Falló %s: %s", f.url, e)
        else:
            if ejemplar is None:
                session.add(Ejemplar(publicacion_id=pub.id, fecha=f.fecha, edicion=f.edicion,
                                     ruta=str(rel), tamano=destino.stat().st_size, fuente=fp.fuente))
            else:
                ejemplar.ruta = str(rel)
                ejemplar.fuente = fp.fuente
            trabajo.descargados += 1
        session.commit()
        if pausa:
            dormir(pausa)

    if trabajo.total == 0:
        trabajo.mensaje = "La fuente no tiene fascículos para el período pedido"
    elif errores:
        trabajo.mensaje = f"{len(errores)} fallaron. " + "; ".join(errores[:5])
    trabajo.estado = "error" if trabajo.total and trabajo.fallidos == trabajo.total else "completado"
    session.commit()
    return trabajo


def recuperar_interrumpidos(session: Session) -> int:
    r = session.execute(
        update(TrabajoDescarga).where(TrabajoDescarga.estado == "en_curso").values(estado="pendiente")
    )
    session.commit()
    return r.rowcount or 0


def siguiente_pendiente(session: Session) -> TrabajoDescarga | None:
    return session.scalar(
        select(TrabajoDescarga).where(TrabajoDescarga.estado == "pendiente").order_by(TrabajoDescarga.id).limit(1)
    )


# ---------------------------------------------------------------- worker
_evento = threading.Event()


def despertar() -> None:
    _evento.set()


class Worker:
    def __init__(self, fabrica_sesion: sessionmaker, directorio: Path, pausa: float, espera: float = 5.0):
        self.fabrica_sesion = fabrica_sesion
        self.directorio = directorio
        self.pausa = pausa
        self.espera = espera
        self._detener = threading.Event()
        self._hilo: threading.Thread | None = None

    def iniciar(self) -> None:
        with self.fabrica_sesion() as s:
            n = recuperar_interrumpidos(s)
            if n:
                log.info("Se retoman %d trabajos interrumpidos", n)
        self._hilo = threading.Thread(target=self._bucle, name="worker-descargas", daemon=True)
        self._hilo.start()

    def detener(self) -> None:
        self._detener.set()
        despertar()
        if self._hilo:
            self._hilo.join(timeout=10)

    def _bucle(self) -> None:
        while not self._detener.is_set():
            try:
                with self.fabrica_sesion() as s:
                    trabajo = siguiente_pendiente(s)
                    if trabajo:
                        try:
                            procesar_trabajo(s, trabajo, self.directorio, self.pausa, dormir=self._detener.wait)
                        except Exception as e:
                            log.exception("Error procesando el trabajo %s", trabajo.id)
                            s.rollback()
                            trabajo.estado, trabajo.mensaje = "error", f"Error inesperado: {e}"
                            s.commit()
                        continue
            except Exception:
                log.exception("Error en el worker de descargas")
            _evento.wait(self.espera)
            _evento.clear()
