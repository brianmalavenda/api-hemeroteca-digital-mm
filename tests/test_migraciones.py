"""Migraciones de esquema (Alembic)."""

from sqlalchemy import inspect, text

from app import db


def test_base_creada_por_la_version_2_0_0_se_actualiza_sin_perder_datos(engine):
    # Simula una base de la 2.0.0: esquema inicial creado con create_all, sin alembic_version.
    db.Base.metadata.drop_all(engine)
    with engine.begin() as c:
        c.execute(text("DROP TABLE alembic_version"))
    db.migrar("0001")
    with engine.begin() as c:
        c.execute(text("DROP TABLE alembic_version"))
        c.execute(text("INSERT INTO publicaciones (id, slug, nombre, creado) VALUES (1, 'la_nacion', 'La Nacion', :t)"),
                  {"t": "2026-01-01"})
        c.execute(text("INSERT INTO ejemplares (publicacion_id, fecha, edicion, ruta, registrado) "
                       "VALUES (1, :f, '00011', 'la_nacion/x.pdf', :t)"), {"f": "1870-01-16", "t": "2026-01-01"})
    assert "fuente" not in {c["name"] for c in inspect(engine).get_columns("ejemplares")}

    db.migrar()

    assert "fuente" in {c["name"] for c in inspect(engine).get_columns("ejemplares")}
    with engine.connect() as c:
        assert c.execute(text("SELECT edicion, fuente FROM ejemplares")).one() == ("00011", None)
        assert c.execute(text("SELECT codigo FROM publicaciones")).scalar() == "LaNacion"
        assert c.execute(text("SELECT version_num FROM alembic_version")).scalar() == "0005"
    assert "fuentes" in inspect(engine).get_table_names()


def test_la_migracion_del_codigo_no_repite_codigos(engine):
    db.Base.metadata.drop_all(engine)
    with engine.begin() as c:
        c.execute(text("DROP TABLE alembic_version"))
    db.migrar("0002")
    with engine.begin() as c:
        for i, slug, nombre in [(1, "el_nacional", "El Nacional"), (2, "elnacional", "ELNACIONAL"),
                                (3, "la_nacion", "La Nación : diario")]:
            c.execute(text("INSERT INTO publicaciones (id, slug, nombre, creado) VALUES (:i, :s, :n, :t)"),
                      {"i": i, "s": slug, "n": nombre, "t": "2026-01-01"})

    db.migrar()

    with engine.connect() as c:
        codigos = c.execute(text("SELECT id, codigo FROM publicaciones ORDER BY id")).all()
    assert codigos == [(1, "ElNacional"), (2, "Elnacional2"), (3, "LaNacion")]


def test_migrar_es_idempotente(engine):
    db.migrar()
    db.migrar()
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM alembic_version")).scalar() == 1


def test_modelos_y_migraciones_coinciden(engine):
    """Si se cambia un modelo sin crear la migración, este test falla."""
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    with engine.connect() as c:
        diferencias = compare_metadata(MigrationContext.configure(c), db.Base.metadata)
    assert diferencias == []
