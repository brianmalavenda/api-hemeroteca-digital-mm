"""Administración de las fuentes de descarga (sitios donde se buscan publicaciones para bajar).

Todas las rutas pasan por `solo_administradores`: hoy, la clave CLAVE_ADMIN; más adelante, un usuario
administrador del módulo de autenticación.
"""
from fastapi import APIRouter, Body, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.db import get_session
from app.fuentes import motores
from app.seguridad import solo_administradores
from app.servicios import fuentes as servicio

router = APIRouter(prefix="/api/admin/fuentes", tags=["administración"],
                   dependencies=[Depends(solo_administradores)])


class FuenteNueva(BaseModel):
    nombre: str = Field(..., description="Nombre visible, p. ej. «Hemeroteca de Córdoba»")
    tipo: str = Field(..., description="Motor que sabe leer el sitio (ver /api/admin/fuentes/motores)")
    url: str = Field(..., description="Dirección del sitio, p. ej. https://hemeroteca.cba.gob.ar")
    sigla: str | None = Field(None, description="Abreviatura para los calendarios (hasta 6). Vacía = se arma del nombre")
    id: str | None = Field(None, description="Identificador interno. Vacío = se arma del nombre")
    verificar_ssl: bool = True
    activa: bool = True


class CambiosFuente(BaseModel):
    # El id y el motor no se pueden cambiar: mandarlos da 422 en lugar de ignorarlos en silencio.
    model_config = ConfigDict(extra="forbid")

    nombre: str | None = None
    sigla: str | None = None
    url: str | None = None
    verificar_ssl: bool | None = None
    activa: bool | None = None


def _error(e: Exception):
    codigo = 404 if isinstance(e, servicio.NoExiste) else 409 if isinstance(e, servicio.Conflicto) else 422
    raise HTTPException(status_code=codigo, detail=str(e)) from e


@router.get("/motores")
def listar_motores():
    """Plataformas que la app sabe leer. Una fuente nueva tiene que usar una de estas."""
    return motores.listar()


@router.get("")
def listar(session: Session = Depends(get_session)):
    """Todas las fuentes, activas e inactivas, con cuántas publicaciones y ejemplares dependen de cada una."""
    return servicio.listar(session)


@router.post("", status_code=201)
def crear(datos: FuenteNueva, session: Session = Depends(get_session)):
    try:
        fila = servicio.crear(session, datos.model_dump())
    except (servicio.DatosInvalidos, servicio.Conflicto) as e:
        _error(e)
    return servicio.a_dict(session, fila)


@router.patch("/{fuente_id}")
def modificar(fuente_id: str, cambios: CambiosFuente, session: Session = Depends(get_session)):
    """Cambia nombre, sigla, URL, verificación SSL o si está activa. El id y el motor no se cambian."""
    try:
        fila = servicio.modificar(session, fuente_id, cambios.model_dump(exclude_unset=True))
    except (servicio.DatosInvalidos, servicio.Conflicto, servicio.NoExiste) as e:
        _error(e)
    return servicio.a_dict(session, fila)


@router.delete("/{fuente_id}", status_code=204)
def eliminar(fuente_id: str, session: Session = Depends(get_session)):
    """Borra una fuente que nunca se usó. Si ya tiene publicaciones o ejemplares, hay que desactivarla."""
    try:
        servicio.eliminar(session, fuente_id)
    except (servicio.Conflicto, servicio.NoExiste) as e:
        _error(e)
    return Response(status_code=204)


@router.post("/{fuente_id}/probar")
def probar(fuente_id: str, consulta: str = Body("nacion", embed=True, min_length=2),
           session: Session = Depends(get_session)):
    """Busca `consulta` en el sitio para comprobar que responde. Funciona también con fuentes inactivas."""
    try:
        return servicio.probar(session, fuente_id, consulta)
    except servicio.NoExiste as e:
        _error(e)
