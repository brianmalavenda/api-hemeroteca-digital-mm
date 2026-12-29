"""Inventario del disco y carga inicial: un solo nombre por diario."""
import json
from datetime import date

from sqlalchemy import func, select

from app.modelos import AnioRemoto, Ejemplar, FasciculoRemoto, FuentePublicacion, Publicacion
from app.servicios import inventario, semilla
from tests.conftest import crear_pdf


def contar(session, modelo):
    return session.scalar(select(func.count()).select_from(modelo))


def test_escanear_registra_ejemplares(session, directorios):
    d = directorios["descargas"]
    crear_pdf(d, "el_nacional", date(1852, 5, 1), "0001")
    crear_pdf(d, "el_nacional", date(1852, 5, 3), "0002")
    crear_pdf(d, "la_nacion", date(1870, 1, 16), "00011")
    (d / "el_nacional" / "1852" / "05" / "notas.pdf").write_bytes(b"x")  # nombre que no respeta el formato

    res = inventario.escanear(session, d)
    assert (res.publicaciones_nuevas, res.agregados, res.ignorados, res.total) == (2, 3, 1, 3)
    pub = session.scalar(select(Publicacion).where(Publicacion.slug == "la_nacion"))
    assert pub.nombre == "La Nacion"
    e = session.scalar(select(Ejemplar).where(Ejemplar.publicacion_id == pub.id))
    assert (e.fecha, e.edicion, e.ruta) == (date(1870, 1, 16), "00011", "la_nacion/1870/01/la_nacion_18700116_N00011.pdf")


def test_escanear_es_idempotente_y_detecta_borrados(session, directorios):
    d = directorios["descargas"]
    a = crear_pdf(d, "el_nacional", date(1852, 5, 1), "0001")
    crear_pdf(d, "el_nacional", date(1852, 5, 3), "0002")
    inventario.escanear(session, d)
    res = inventario.escanear(session, d)
    assert (res.agregados, res.eliminados) == (0, 0)

    a.unlink()
    res = inventario.escanear(session, d)
    assert res.eliminados == 1
    assert contar(session, Ejemplar) == 1


def test_carpeta_borrada_elimina_sus_ejemplares(session, directorios):
    import shutil

    d = directorios["descargas"]
    crear_pdf(d, "la_nacion", date(1870, 1, 16), "00011")
    inventario.escanear(session, d)
    shutil.rmtree(d / "la_nacion")
    assert inventario.escanear(session, d).eliminados == 1


def test_semilla_unifica_nombres(session, directorios):
    """sistemaDiarios.json (001186482 → el_nacional), la caché vieja (cache/nacional/) y la carpeta
    download/el_nacional terminan siendo UNA sola publicación."""
    cache = directorios["cache"] / "nacional"
    cache.mkdir()
    (cache / "1852.json").write_text(json.dumps([
        {"anio": "1852", "nombre_fasciculo": "01 de mayo (N0001)", "id_sistema": "001186482", "edicion": "0001",
         "mes": "05", "url_descarga": "https://h/render.php?url=001186482/1852/BNA_S001186482_18520501N0001.pdf&download=1"},
        {"anio": "1852", "nombre_fasciculo": "01 de junio (N0024)", "id_sistema": "001186482", "edicion": "0024",
         "mes": "06", "url_descarga": "https://h/render.php?url=001186482/1852/BNA_S001186482_18520601N0024.pdf&download=1"},
    ]), encoding="utf-8")
    (cache / "roto.json").write_text("no es json", encoding="utf-8")
    crear_pdf(directorios["descargas"], "el_nacional", date(1852, 5, 1), "0001")

    for _ in range(2):  # idempotente
        semilla.cargar_sistemas(session, directorios["sistemas"])
        semilla.cargar_cache_json(session, directorios["cache"])
        inventario.escanear(session, directorios["descargas"])

    assert sorted(session.scalars(select(Publicacion.slug))) == ["el_nacional", "la_nacion"]
    fp = session.scalar(select(FuentePublicacion).where(FuentePublicacion.id_remoto == "001186482"))
    assert fp.publicacion.slug == "el_nacional"
    assert fp.slug_remoto == "nacional"
    assert contar(session, AnioRemoto) == 1
    assert contar(session, FasciculoRemoto) == 2
    assert contar(session, Ejemplar) == 1


def test_archivos_sin_numero_de_edicion(session, directorios):
    """Hay PDFs viejos con el formato {slug}_{AAAAMMDD}.pdf: también son existencias."""
    d = directorios["descargas"]
    ruta = d / "la_nacion_argentina" / "1867" / "04" / "la_nacion_argentina_18670418.pdf"
    ruta.parent.mkdir(parents=True)
    ruta.write_bytes(b"%PDF")
    res = inventario.escanear(session, d)
    assert (res.agregados, res.ignorados) == (1, 0)
    e = session.scalar(select(Ejemplar))
    assert (e.fecha, e.edicion) == (date(1867, 4, 18), "")
    presentes = inventario.Presencia([e])
    assert (date(1867, 4, 18), "00123") in presentes
    assert (date(1867, 4, 19), "00124") not in presentes


def crear_dia_en_fotos(d, slug, fecha, n=3):
    carpeta = d / slug / f"{fecha:%Y}" / f"{fecha:%m}" / f"{fecha:%d}"
    carpeta.mkdir(parents=True, exist_ok=True)
    for i in range(n):
        (carpeta / f"IMG_{i}.jpg").write_bytes(b"\xff\xd8foto")
    return carpeta


def test_escanear_reconoce_dias_en_fotos(session, directorios):
    """1853 en PDF (archivo por día) y 1855 en fotos (carpeta por día, o un .rar con el día)."""
    d = directorios["descargas"]
    crear_pdf(d, "el_nacional", date(1853, 1, 3), "0188")
    crear_dia_en_fotos(d, "el_nacional", date(1855, 5, 11), 4)
    crear_dia_en_fotos(d, "el_nacional", date(1855, 5, 12), 2)
    (d / "el_nacional" / "1855" / "05" / "1855-05-01.rar").write_bytes(b"rar")
    procesado = d / "el_nacional" / "1855" / "05" / "PROCESADO"
    procesado.mkdir()
    (procesado / "11_TRANSCRIPCION.md").write_text("texto")
    (d / "el_nacional" / "1855" / "05" / "13").mkdir()  # carpeta de día vacía: no cuenta

    res = inventario.escanear(session, d)
    assert (res.agregados, res.total) == (4, 4)
    ej = {e.fecha: e for e in session.scalars(select(Ejemplar))}
    assert (ej[date(1853, 1, 3)].formato, ej[date(1853, 1, 3)].paginas) == ("pdf", None)
    f = ej[date(1855, 5, 11)]
    assert (f.formato, f.paginas, f.edicion, f.fuente, f.ruta) == (
        "fotos", 4, "", "fotos_propias", "el_nacional/1855/05/11")
    assert (ej[date(1855, 5, 1)].formato, ej[date(1855, 5, 1)].paginas) == ("fotos", None)
    assert date(1855, 5, 13) not in ej

    # Idempotente; si el día aparece también en PDF, cuenta el PDF.
    assert inventario.escanear(session, d).agregados == 0
    crear_pdf(d, "el_nacional", date(1855, 5, 12), "0500")
    res = inventario.escanear(session, d)
    assert (res.agregados, res.eliminados) == (1, 1)
    ej = [e for e in session.scalars(select(Ejemplar)) if e.fecha == date(1855, 5, 12)]
    assert [(e.formato, e.edicion) for e in ej] == [("pdf", "0500")]
