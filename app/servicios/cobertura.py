"""Cobertura de días: qué fechas tienen al menos una edición en la biblioteca.

Se usa en dos vistas:
- existencias de UNA publicación (de todas sus fuentes), y
- cobertura general por fecha: qué publicaciones cubren cada día y qué días no cubre ninguna.

Un día está cubierto si tiene al menos una edición regular (un suplemento solo no alcanza).
"""
import calendar
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import date

from sqlalchemy import extract, select
from sqlalchemy.orm import Session

from app.modelos import Ejemplar, Publicacion, es_principal

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
         "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
CONECTORES = {"de", "del", "y", "e", "the", "and", "of"}


def _pct(parte: int, total: int) -> float:
    return round(100 * parte / total, 1) if total else 0.0


def totales(dias: int, cubiertos: int, ediciones: int, suplementos: int) -> dict:
    """Bloque de totales absolutos que comparten año, mes y el total general."""
    return {
        "dias": dias,
        "dias_con_existencia": cubiertos,
        "dias_sin_existencia": dias - cubiertos,
        "porcentaje": _pct(cubiertos, dias),
        "ediciones": ediciones,      # ediciones regulares (un día puede tener más de una)
        "suplementos": suplementos,  # suplementos u otras piezas con sufijo
    }


def matriz(ejemplares: list[tuple[date, str, object]], agrupador=None) -> dict:
    """Matriz años × meses a partir de (fecha, edicion, clave) de cada ejemplar.

    `clave` identifica quién aporta el ejemplar (una fuente o una publicación). Si se pasa
    `agrupador(claves_por_dia) -> list[dict]`, cada mes, año y el total llevan además el detalle
    de cuántos días aporta cada clave (campo "aportes").

    El rango va del primer al último año con ejemplares, incluidos los años intermedios sin nada,
    para que los huecos se vean."""
    cubiertos: dict[date, set] = defaultdict(set)  # fecha -> claves con edición regular ese día
    ediciones: Counter = Counter()
    suplementos: Counter = Counter()
    fechas = set()
    for fecha, edicion, clave in ejemplares:
        fechas.add(fecha)
        if es_principal(edicion):
            cubiertos[fecha].add(clave)
            ediciones[fecha] += 1
        else:
            suplementos[fecha] += 1
    if not fechas:
        return {"anios": [], "totales": totales(0, 0, 0, 0), "aportes": []}

    def bloque(filtro, dias: int) -> dict:
        dias_sel = {f: c for f, c in cubiertos.items() if filtro(f)}
        b = totales(
            dias, len(dias_sel),
            sum(n for f, n in ediciones.items() if filtro(f)),
            sum(n for f, n in suplementos.items() if filtro(f)),
        )
        if agrupador:
            b["aportes"] = agrupador(dias_sel)
        return b

    anios = []
    desde, hasta = min(fechas).year, max(fechas).year
    for anio in range(desde, hasta + 1):
        meses = [
            {"mes": mes, "nombre": MESES[mes - 1],
             **bloque(lambda f, a=anio, m=mes: f.year == a and f.month == m, calendar.monthrange(anio, mes)[1])}
            for mes in range(1, 13)
        ]
        dias_anio = 366 if calendar.isleap(anio) else 365
        anios.append({"anio": anio, **bloque(lambda f, a=anio: f.year == a, dias_anio), "meses": meses})

    total = bloque(lambda f: True, sum(a["dias"] for a in anios))
    total["anios"] = len(anios)
    total["anios_sin_existencia"] = sum(1 for a in anios if a["dias_con_existencia"] == 0)
    return {"anios": anios, "totales": total}


def calendario_mes(anio: int, mes: int, por_dia: dict[date, list[dict]], cubierto) -> dict:
    """Días del mes con su lista de aportes; `cubierto(lista) -> bool`."""
    dias, sin = [], []
    for d in range(1, calendar.monthrange(anio, mes)[1] + 1):
        fecha = date(anio, mes, d)
        items = por_dia.get(fecha, [])
        ok = cubierto(items)
        if not ok:
            sin.append(d)
        dias.append({"dia": d, "fecha": fecha, "cubierto": ok, "items": items})
    return {"dias": dias, "dias_sin_existencia": sin, "dias_con_existencia": len(dias) - len(sin)}


# ------------------------------------------------------- cobertura general
def sigla_publicacion(nombre: str) -> str:
    """Iniciales para el calendario: 'La Nacion' → 'LN', 'El Nacional' → 'EN',
    'La Nacion Argentina' → 'LNA', 'Correo del Domingo' → 'CD', 'Tribuna' → 'TRI'."""
    texto = unicodedata.normalize("NFKD", nombre)
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    palabras = re.findall(r"[A-Za-z0-9]+", texto)
    significativas = [p for p in palabras if p.lower() not in CONECTORES] or palabras or ["?"]
    if len(significativas) == 1:
        return significativas[0][:3].upper()
    return "".join(p[0] for p in significativas).upper()[:4]


def _siglas(pubs: list[Publicacion]) -> dict[int, str]:
    usadas: Counter = Counter()
    salida = {}
    for p in pubs:
        s = sigla_publicacion(p.nombre)
        usadas[s] += 1
        salida[p.id] = s if usadas[s] == 1 else f"{s}{usadas[s]}"
    return salida


def _publicaciones(session: Session, slugs: list[str] | None) -> list[Publicacion]:
    q = select(Publicacion).order_by(Publicacion.nombre)
    if slugs:
        q = q.where(Publicacion.slug.in_(slugs))
    return list(session.scalars(q))


def cobertura(session: Session, slugs: list[str] | None = None) -> dict:
    """Cobertura de todas las publicaciones (o de las elegidas) por año y mes."""
    pubs = _publicaciones(session, slugs)
    ids = [p.id for p in pubs]
    siglas = _siglas(pubs)
    filas = session.execute(
        select(Ejemplar.fecha, Ejemplar.edicion, Ejemplar.publicacion_id).where(Ejemplar.publicacion_id.in_(ids))
    ).all() if ids else []
    por_id = {p.id: p for p in pubs}

    def aportes(dias_sel: dict[date, set]) -> list[dict]:
        conteo = Counter(pid for claves in dias_sel.values() for pid in claves)
        return [{"slug": por_id[pid].slug, "dias": n} for pid, n in conteo.most_common()]

    m = matriz([tuple(f) for f in filas], aportes)
    total_por_pub = {a["slug"]: a["dias"] for a in m["totales"].get("aportes", [])}
    ediciones_por_pub = Counter(pid for _, ed, pid in filas if es_principal(ed))
    m["publicaciones"] = [
        {"slug": p.slug, "nombre": p.nombre, "sigla": siglas[p.id],
         "dias": total_por_pub.get(p.slug, 0), "ediciones": ediciones_por_pub.get(p.id, 0)}
        for p in pubs
    ]
    return m


def cobertura_mes(session: Session, anio: int, mes: int, slugs: list[str] | None = None) -> dict:
    """Calendario del mes: para cada día, qué publicaciones lo cubren (puede ser más de una)."""
    pubs = _publicaciones(session, slugs)
    siglas = _siglas(pubs)
    por_id = {p.id: p for p in pubs}
    filas = session.execute(
        select(Ejemplar.fecha, Ejemplar.edicion, Ejemplar.publicacion_id).where(
            Ejemplar.publicacion_id.in_(list(por_id)),
            extract("year", Ejemplar.fecha) == anio,
            extract("month", Ejemplar.fecha) == mes,
        )
    ).all() if por_id else []
    agrupado: dict[date, dict[int, list[str]]] = defaultdict(lambda: defaultdict(list))
    for fecha, edicion, pid in filas:
        agrupado[fecha][pid].append(edicion)
    por_dia = {
        fecha: [
            {"slug": por_id[pid].slug, "nombre": por_id[pid].nombre, "sigla": siglas[pid],
             "ediciones": sorted(eds, key=lambda e: (not es_principal(e), e)),
             "solo_suplemento": not any(es_principal(e) for e in eds)}
            for pid, eds in sorted(pubs_dia.items(), key=lambda x: por_id[x[0]].nombre)
        ]
        for fecha, pubs_dia in agrupado.items()
    }
    cal = calendario_mes(anio, mes, por_dia, lambda items: any(not i["solo_suplemento"] for i in items))
    conteo = Counter(i["slug"] for d in cal["dias"] for i in d["items"] if not i["solo_suplemento"])
    return {
        "anio": anio,
        "mes": mes,
        "nombre_mes": MESES[mes - 1],
        "dias_mes": len(cal["dias"]),
        "dias_con_existencia": cal["dias_con_existencia"],
        "dias_sin_existencia": cal["dias_sin_existencia"],
        "publicaciones": [
            {"slug": p.slug, "nombre": p.nombre, "sigla": siglas[p.id], "dias": conteo.get(p.slug, 0)}
            for p in pubs
        ],
        "dias": [
            {"dia": d["dia"], "fecha": d["fecha"], "cubierto": d["cubierto"], "publicaciones": d["items"]}
            for d in cal["dias"]
        ],
    }
