"""Compatibilidad: `uvicorn main:app` sigue funcionando. La aplicación vive en app/."""
from app.main import app  # noqa: F401
