"""Cobertura general por fecha: qué días tienen alguna publicación y cuáles no tiene ninguna."""
from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.db import get_session
from app.servicios import cobertura

router = APIRouter(prefix="/api/cobertura", tags=["cobertura"])

FiltroPublicaciones = Query(
    None, description="Slugs separados por coma para limitar a esas publicaciones (por defecto, todas)"
)


def _slugs(publicaciones: str | None) -> list[str] | None:
    lista = [s.strip() for s in (publicaciones or "").split(",") if s.strip()]
    return lista or None


@router.get("")
def general(publicaciones: str | None = FiltroPublicaciones, session: Session = Depends(get_session)):
    """Años × meses: días cubiertos por al menos una publicación, con totales y aporte de cada una."""
    return cobertura.cobertura(session, _slugs(publicaciones))


@router.get("/{anio}/{mes}")
def mes(
    anio: int = Path(ge=1500, le=2100),
    mes: int = Path(ge=1, le=12),
    publicaciones: str | None = FiltroPublicaciones,
    session: Session = Depends(get_session),
):
    """Calendario del mes: qué publicaciones cubren cada día y qué días no cubre ninguna."""
    return cobertura.cobertura_mes(session, anio, mes, _slugs(publicaciones))
