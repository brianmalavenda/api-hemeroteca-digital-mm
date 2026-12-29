"""Consultas sobre el catálogo local de existencias.

La búsqueda del usuario siempre se resuelve contra la base local. Cuando no existe la
publicación, o existe pero no tiene ejemplares del año/mes pedido, se devuelve una
`propuesta` para buscarlo en una fuente externa (por ahora, la Hemeroteca Digital BN).
"""
import calendar
from collections import Counter, defaultdict
from datetime import date

from sqlalchemy import extract, func, select
from sqlalchemy.orm import Session, selectinload

from app.fuentes import registro
from app.modelos import Ejemplar, FuentePublicacion, Publicacion, es_principal
from app.servicios import cobertura
from app.servicios.inventario import Presencia
from app.servicios.remoto import anios_cacheados, fasciculos_cacheados
from app.servicios.textos import coincide

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
         "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


# ------------------------------------------------------------------ helpers
def _fuente_info(fp: FuentePublicacion) -> dict:
    fuente = registro.obtener(fp.fuente)  # None si la fuente está desactivada
    conocida = registro.datos(fp.fuente)
    return {
        "fuente": fp.fuente,
        "nombre": conocida["nombre"] if conocida else fp.fuente,
        "activa": fuente is not None,
        "id_remoto": fp.id_remoto,
        "slug_remoto": fp.slug_remoto,
        "titulo_remoto": fp.titulo_remoto,
        "url": fuente.url_publicacion(fp.id_remoto, fp.slug_remoto or "-") if fuente else None,
    }


def fuentes_disponibles() -> list[dict]:
    """Fuentes activas: donde se puede buscar y descargar."""
    return [{"id": f.id, "nombre": f.nombre, "sigla": getattr(f, "sigla", None), "url": f.url}
            for f in registro.todas()]


# Fuentes que no son un sitio externo: no se buscan ni se descargan, solo identifican el origen.
FUENTE_PROPIA = "digitalizacion_propia"
FUENTE_FOTOS = "fotos_propias"
FUENTES_LOCALES = {FUENTE_PROPIA: {"nombre": "Digitalización propia", "sigla": "DIG"},
                   FUENTE_FOTOS: {"nombre": "Fotos propias", "sigla": "FOT"}}


def datos_fuente(fuente_id: str | None) -> dict:
    """Nombre y sigla de la fuente de un ejemplar. None = sin fuente registrada."""
    if fuente_id is None:
        return {"id": None, "nombre": "Sin fuente registrada", "sigla": "?"}
    if fuente_id in FUENTES_LOCALES:
        return {"id": fuente_id, **FUENTES_LOCALES[fuente_id]}
    f = registro.datos(fuente_id) or {}  # también las fuentes desactivadas
    return {
        "id": fuente_id,
        "nombre": f.get("nombre") or fuente_id,
        "sigla": f.get("sigla") or fuente_id[:3].upper(),
    }


def _faltan(claves, presentes) -> tuple[int, int]:
    """(principales que faltan, suplementos u otras piezas que faltan)."""
    faltan = [c for c in claves if c not in presentes]
    principales = sum(1 for c in faltan if es_principal(c[1]))
    return principales, len(faltan) - principales


def _periodo(anio: int | None, mes: int | None) -> str:
    if anio and mes:
        return f"{MESES[mes - 1]} de {anio}"
    if anio:
        return f"el año {anio}"
    return ""


def propuesta(motivo: str, consulta: str, pub: Publicacion | None = None,
              anio: int | None = None, mes: int | None = None) -> dict:
    """Arma la propuesta de buscar en las fuentes externas lo que falta en el catálogo."""
    if motivo == "sin_publicacion":
        mensaje = f"«{consulta}» no está en el catálogo local. ¿Querés buscarlo en otro sitio para descargarlo?"
    elif motivo == "sin_ejemplares":
        mensaje = (f"{pub.nombre} todavía no tiene ejemplares en la biblioteca. "
                   "¿Querés buscarlo en otro sitio para descargarlo?")
    else:
        mensaje = (f"{pub.nombre} no tiene ejemplares de {_periodo(anio, mes)} en la biblioteca. "
                   "¿Querés buscarlo en otro sitio para descargarlo?")
    vinculos = [_fuente_info(fp) for fp in pub.fuentes] if pub else []
    vinculadas = {v["fuente"] for v in vinculos}
    fuentes = []
    for f in fuentes_disponibles():
        item = dict(f)
        item["vinculo"] = next((v for v in vinculos if v["fuente"] == f["id"]), None)
        # Si la publicación ya está vinculada con la fuente se va directo; si no, se busca por nombre.
        item["buscar"] = None if f["id"] in vinculadas else (pub.nombre if pub else consulta)
        fuentes.append(item)
    return {"motivo": motivo, "mensaje": mensaje, "anio": anio, "mes": mes, "fuentes": fuentes}


def _contar(session: Session, pub_ids: list[int]) -> dict[int, dict]:
    filas = session.execute(
        select(Ejemplar.publicacion_id, func.count(), func.min(Ejemplar.fecha), func.max(Ejemplar.fecha))
        .where(Ejemplar.publicacion_id.in_(pub_ids))
        .group_by(Ejemplar.publicacion_id)
    ).all()
    return {pid: {"ejemplares": n, "desde": d, "hasta": h} for pid, n, d, h in filas}


def _ejemplares(session: Session, pub: Publicacion, anio: int, mes: int | None = None) -> list[Ejemplar]:
    q = select(Ejemplar).where(Ejemplar.publicacion_id == pub.id, extract("year", Ejemplar.fecha) == anio)
    if mes:
        q = q.where(extract("month", Ejemplar.fecha) == mes)
    return list(session.scalars(q.order_by(Ejemplar.fecha, Ejemplar.edicion)))


def resumen_publicacion(pub: Publicacion, conteo: dict | None) -> dict:
    conteo = conteo or {"ejemplares": 0, "desde": None, "hasta": None}
    return {
        "slug": pub.slug,
        "codigo": pub.codigo,
        "nombre": pub.nombre,
        "ejemplares": conteo["ejemplares"],
        "desde": conteo["desde"],
        "hasta": conteo["hasta"],
        "fuentes": [_fuente_info(fp) for fp in pub.fuentes],
    }


# ---------------------------------------------------------------- consultas
def obtener_publicacion(session: Session, slug: str) -> Publicacion | None:
    return session.scalar(
        select(Publicacion).options(selectinload(Publicacion.fuentes)).where(Publicacion.slug == slug)
    )


def buscar_publicaciones(session: Session, q: str = "") -> list[dict]:
    pubs = session.scalars(
        select(Publicacion).options(selectinload(Publicacion.fuentes)).order_by(Publicacion.nombre)
    ).all()
    encontradas = [
        p for p in pubs
        if coincide(q, p.nombre, p.slug, *[fp.titulo_remoto or "" for fp in p.fuentes])
    ]
    conteos = _contar(session, [p.id for p in encontradas]) if encontradas else {}
    return [resumen_publicacion(p, conteos.get(p.id)) for p in encontradas]


def consultar(session: Session, q: str, anio: int | None = None, mes: int | None = None) -> dict:
    """Búsqueda del usuario: catálogo local + propuesta de buscar afuera lo que falta."""
    resultados = buscar_publicaciones(session, q)
    salida = {"consulta": q, "anio": anio, "mes": mes, "resultados": [], "propuesta": None}
    if not resultados:
        salida["propuesta"] = propuesta("sin_publicacion", q, anio=anio, mes=mes)
        return salida
    for r in resultados:
        if anio:
            pub = obtener_publicacion(session, r["slug"])
            ejemplares = _ejemplares(session, pub, anio, mes)
            r["existencia"] = {
                "anio": anio,
                "mes": mes,
                "ejemplares": len(ejemplares),
                "dias": sorted({e.fecha.day for e in ejemplares}) if mes else None,
                "meses": sorted({e.fecha.month for e in ejemplares}) if not mes else None,
            }
            r["propuesta"] = (
                None if ejemplares
                else propuesta("sin_mes" if mes else "sin_anio", q, pub, anio, mes)
            )
        else:
            r["existencia"] = None
            r["propuesta"] = (
                propuesta("sin_ejemplares", q, obtener_publicacion(session, r["slug"]))
                if r["ejemplares"] == 0 else None
            )
        salida["resultados"].append(r)
    return salida


def ficha(session: Session, pub: Publicacion) -> dict:
    conteo = _contar(session, [pub.id]).get(pub.id)
    datos = resumen_publicacion(pub, conteo)
    por_anio = Counter(
        int(a) for (a,) in session.execute(
            select(extract("year", Ejemplar.fecha)).where(Ejemplar.publicacion_id == pub.id)
        )
    )
    remotos: dict[int, list[str]] = defaultdict(list)
    for fp in pub.fuentes:
        for a in anios_cacheados(fp):
            remotos[a].append(fp.fuente)
    anios = sorted(set(por_anio) | set(remotos))
    datos["anios"] = [
        {"anio": a, "en_biblioteca": por_anio.get(a, 0), "en_fuentes": remotos.get(a, [])} for a in anios
    ]
    return datos


def _estado(en_bib: bool, en_fuente: bool) -> str:
    if en_bib and en_fuente:
        return "en_biblioteca"
    if en_bib:
        return "solo_biblioteca"
    return "disponible"


def resumen_anio(session: Session, pub: Publicacion, anio: int) -> dict:
    """Por mes: cuántos hay en la biblioteca, cuántos ofrece la fuente (si ya se listó) y cuántos faltan."""
    locales = _ejemplares(session, pub, anio)
    claves_locales = {(e.fecha, e.edicion) for e in locales}
    presentes = Presencia(locales)
    remotos_por_fuente = {fp.fuente: fasciculos_cacheados(session, fp, anio) for fp in pub.fuentes}
    claves_remotas = {
        (f.fecha, f.edicion) for lista in remotos_por_fuente.values() if lista for f in lista
    }
    listado = any(v is not None for v in remotos_por_fuente.values())
    meses = []
    for m in range(1, 13):
        loc = {c for c in claves_locales if c[0].month == m}
        rem = {c for c in claves_remotas if c[0].month == m}
        faltan, sup = _faltan(rem, presentes)
        meses.append({
            "mes": m,
            "nombre": MESES[m - 1],
            "en_biblioteca": sum(1 for c in loc if es_principal(c[1])),
            "en_fuente": sum(1 for c in rem if es_principal(c[1])) if listado else None,
            "faltantes": faltan if listado else None,
            "suplementos_faltantes": sup if listado else None,
        })
    faltan, sup = _faltan(claves_remotas, presentes)
    return {
        "slug": pub.slug,
        "anio": anio,
        "fuente_listada": listado,
        "en_biblioteca": sum(1 for c in claves_locales if es_principal(c[1])),
        "en_fuente": sum(1 for c in claves_remotas if es_principal(c[1])) if listado else None,
        "faltantes": faltan if listado else None,
        "suplementos_faltantes": sup if listado else None,
        "meses": meses,
        "propuesta": None if locales else propuesta("sin_anio", pub.nombre, pub, anio),
    }


def detalle_mes(session: Session, pub: Publicacion, anio: int, mes: int) -> dict:
    """Estado de cada día del mes combinando biblioteca y fuente."""
    lista_locales = _ejemplares(session, pub, anio, mes)
    locales = {(e.fecha, e.edicion): e for e in lista_locales}
    presentes = Presencia(lista_locales)
    remotos: dict[tuple[date, str], dict] = {}
    listado = False
    for fp in pub.fuentes:
        lista = fasciculos_cacheados(session, fp, anio)
        if lista is None:
            continue
        listado = True
        for f in lista:
            if f.fecha.month == mes:
                remotos.setdefault((f.fecha, f.edicion), {"fuente": fp.fuente, "url": f.url, "nombre": f.nombre})
    dias = []
    for d in range(1, calendar.monthrange(anio, mes)[1] + 1):
        fecha = date(anio, mes, d)
        eds_locales = {c[1] for c in locales if c[0] == fecha}
        eds_remotas = {c[1] for c in remotos if c[0] == fecha}
        ediciones = eds_remotas | (eds_locales - {""})
        if "" in eds_locales and not eds_remotas:  # archivo sin número de edición
            ediciones.add("")
        archivo_sin_ed = locales.get((fecha, ""))
        dias.append({
            "dia": d,
            "fecha": fecha,
            "ediciones": [
                {
                    "edicion": ed,
                    "principal": es_principal(ed),
                    "estado": _estado((fecha, ed) in presentes, (fecha, ed) in remotos or not listado),
                    "archivo": (locales.get((fecha, ed)) or archivo_sin_ed).ruta
                    if (fecha, ed) in presentes else None,
                    "fuente": remotos.get((fecha, ed), {}).get("fuente"),
                }
                for ed in sorted(ediciones, key=lambda e: (not es_principal(e), e))
            ],
        })
    return {
        "slug": pub.slug,
        "anio": anio,
        "mes": mes,
        "nombre_mes": MESES[mes - 1],
        "fuente_listada": listado,
        "en_biblioteca": len(locales),
        "faltantes": _faltan(remotos, presentes)[0],
        "suplementos_faltantes": _faltan(remotos, presentes)[1],
        "dias": dias,
        "propuesta": None if locales else propuesta("sin_mes", pub.nombre, pub, anio, mes),
    }


# ------------------------------------------------- existencias consolidadas
# Vista que NO se compara con ninguna fuente: muestra qué días tenemos cubiertos,
# juntando los ejemplares de todas las fuentes, para detectar huecos de un vistazo.

def _cubiertos(ejemplares: list[Ejemplar]) -> dict[date, list[Ejemplar]]:
    por_dia: dict[date, list[Ejemplar]] = defaultdict(list)
    for e in ejemplares:
        por_dia[e.fecha].append(e)
    return por_dia


def _dia_cubierto(eds: list[Ejemplar]) -> bool:
    """Un día está cubierto si tiene al menos una edición regular (no solo un suplemento)."""
    return any(es_principal(e.edicion) for e in eds)


def _por_fuente(por_dia: dict[date, list[Ejemplar]]) -> list[dict]:
    """Cuántos días cubre cada fuente (un día con varias fuentes cuenta para cada una)."""
    conteo: Counter = Counter()
    for eds in por_dia.values():
        if _dia_cubierto(eds):
            for fuente in {e.fuente for e in eds if es_principal(e.edicion)}:
                conteo[fuente] += 1
    return [{**datos_fuente(f), "dias": n} for f, n in sorted(conteo.items(), key=lambda x: -x[1])]


def existencias(session: Session, pub: Publicacion) -> dict:
    """Matriz años × meses con los días cubiertos por cualquier fuente, y totales absolutos por mes,
    por año y en total (días cubiertos, días sin existencia, ediciones y suplementos)."""
    filas = session.execute(
        select(Ejemplar.fecha, Ejemplar.edicion, Ejemplar.fuente).where(Ejemplar.publicacion_id == pub.id)
    ).all()

    def aportes(dias_sel: dict) -> list[dict]:
        conteo = Counter(f for fuentes in dias_sel.values() for f in fuentes)
        return [{**datos_fuente(f), "dias": n} for f, n in conteo.most_common()]

    m = cobertura.matriz([tuple(f) for f in filas], aportes)
    return {
        "slug": pub.slug,
        "nombre": pub.nombre,
        "fuentes": m["totales"].get("aportes", []),
        "totales": m["totales"],
        "anios": m["anios"],
    }


def existencias_mes(session: Session, pub: Publicacion, anio: int, mes: int) -> dict:
    """Calendario del mes con los ejemplares de cada día y de qué fuente vienen."""
    por_dia = _cubiertos(_ejemplares(session, pub, anio, mes))
    dias = []
    sin = []
    for d in range(1, calendar.monthrange(anio, mes)[1] + 1):
        fecha = date(anio, mes, d)
        eds = sorted(por_dia.get(fecha, []), key=lambda e: (not es_principal(e.edicion), e.edicion))
        cubierto = _dia_cubierto(eds)
        if not cubierto:
            sin.append(d)
        dias.append({
            "dia": d,
            "fecha": fecha,
            "cubierto": cubierto,
            "ejemplares": [
                {"edicion": e.edicion, "principal": es_principal(e.edicion), "archivo": e.ruta,
                 "formato": e.formato, "paginas": e.paginas,
                 "fuente": datos_fuente(e.fuente)}
                for e in eds
            ],
        })
    return {
        "slug": pub.slug,
        "anio": anio,
        "mes": mes,
        "nombre_mes": MESES[mes - 1],
        "dias_mes": len(dias),
        "dias_con_existencia": len(dias) - len(sin),
        "dias_sin_existencia": sin,
        "fuentes": _por_fuente(por_dia),
        "dias": dias,
    }
