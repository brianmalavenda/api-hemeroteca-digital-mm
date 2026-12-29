"""Permisos de las rutas de administración.

Es provisorio hasta que exista el módulo de autenticación (ver iteracion_2.md): entonces `solo_administradores`
pasa a pedir un usuario con rol de administrador y las rutas que la usan no cambian.
"""
import secrets

from fastapi import HTTPException, Request


def solo_administradores(request: Request) -> None:
    """Con CLAVE_ADMIN configurada exige `Authorization: Bearer <CLAVE_ADMIN>`. Sin clave no restringe
    (solo para desarrollo: al arrancar se avisa en el log)."""
    clave = request.app.state.config.clave_admin
    if not clave:
        return
    tipo, _, recibida = request.headers.get("authorization", "").partition(" ")
    if tipo.lower() != "bearer" or not secrets.compare_digest(recibida.strip().encode(), clave.encode()):
        raise HTTPException(status_code=401, detail="Hace falta la clave de administración",
                            headers={"WWW-Authenticate": "Bearer"})
