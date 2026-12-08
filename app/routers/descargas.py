"""Cola de descargas."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_session
from app.modelos import TrabajoDescarga
from app.servicios import descargas

router = APIRouter(prefix="/api/descargas", tags=["descargas"])


class SolicitudDescarga(BaseModel):
    fuente: str = "hemeroteca_bn"
    anio: int = Field(ge=1500, le=2100)
    mes: int | None = Field(None, ge=1, le=12)
    dias: list[int] | None = None
    # La publicación se indica por su slug local o por su id en la fuente.
    slug: str | None = None
    id_remoto: str | None = None
    slug_remoto: str | None = None
    titulo: str | None = None

    @model_validator(mode="after")
    def _validar(self):
        if not self.slug and not self.id_remoto:
            raise ValueError("Indicar slug o id_remoto")
        if self.dias and not self.mes:
            raise ValueError("Para elegir días hay que indicar el mes")
        if self.dias and any(d < 1 or d > 31 for d in self.dias):
            raise ValueError("Días fuera de rango")
        return self


@router.post("", status_code=201)
def crear(solicitud: SolicitudDescarga, session: Session = Depends(get_session)):
    try:
        t = descargas.crear_trabajo(session, solicitud.fuente, **solicitud.model_dump(exclude={"fuente"}))
    except descargas.SolicitudInvalida as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return descargas.a_dict(t)


@router.get("")
def listar(limite: int = 50, session: Session = Depends(get_session)):
    trabajos = session.scalars(select(TrabajoDescarga).order_by(TrabajoDescarga.id.desc()).limit(limite))
    return [descargas.a_dict(t) for t in trabajos]


@router.get("/{trabajo_id}")
def obtener(trabajo_id: int, session: Session = Depends(get_session)):
    t = session.get(TrabajoDescarga, trabajo_id)
    if t is None:
        raise HTTPException(status_code=404, detail="No existe el trabajo")
    return descargas.a_dict(t)
