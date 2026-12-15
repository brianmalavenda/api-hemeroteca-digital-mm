"""Configuración de la aplicación, leída de variables de entorno (o de un .env)."""
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

RAIZ_PROYECTO = Path(__file__).resolve().parent.parent


def _bool(valor: str | None, defecto: bool) -> bool:
    if valor is None:
        return defecto
    return valor.strip().lower() in {"1", "true", "si", "sí", "yes", "on"}


@dataclass
class Config:
    # Postgres en docker; SQLite como alternativa para desarrollo local sin docker.
    database_url: str = field(
        default_factory=lambda: os.getenv(
            "DATABASE_URL", f"sqlite:///{RAIZ_PROYECTO / 'hemeroteca.db'}"
        )
    )
    directorio_descargas: Path = field(
        default_factory=lambda: Path(os.getenv("DIRECTORIO_DESCARGAS", str(RAIZ_PROYECTO / "download")))
    )
    # Datos para la carga inicial del catálogo (sistemaDiarios.json y la caché JSON vieja).
    archivo_sistemas: Path = field(
        default_factory=lambda: Path(os.getenv("ARCHIVO_SISTEMAS", str(RAIZ_PROYECTO / "sistemaDiarios.json")))
    )
    directorio_cache_json: Path = field(
        default_factory=lambda: Path(os.getenv("DIRECTORIO_CACHE_JSON", str(RAIZ_PROYECTO / "cache")))
    )
    hemeroteca_url: str = field(
        default_factory=lambda: os.getenv("HEMEROTECA_URL", "https://hemerotecadigital.bn.gob.ar").rstrip("/")
    )
    verificar_ssl: bool = field(default_factory=lambda: _bool(os.getenv("VERIFICAR_SSL"), True))
    # Pausa de cortesía entre descargas para no saturar el sitio de origen (segundos).
    pausa_descarga: float = field(default_factory=lambda: float(os.getenv("PAUSA_DESCARGA", "0.5")))
    # Si es False no se arranca el worker de descargas (útil para tests).
    worker_activo: bool = field(default_factory=lambda: _bool(os.getenv("WORKER_ACTIVO"), True))
    # Al arrancar: crear tablas, cargar semillas y escanear el disco.
    inicializar_al_arrancar: bool = field(
        default_factory=lambda: _bool(os.getenv("INICIALIZAR_AL_ARRANCAR"), True)
    )
    # Clave que deben mandar las apps que suben ejemplares digitalizados (el Digitalizador).
    # Vacía = la carga está deshabilitada. Se reemplaza por el módulo de autenticación cuando exista.
    clave_carga: str = field(default_factory=lambda: os.getenv("CLAVE_CARGA", ""))
    # Clave de administración (alta, cambios y baja de fuentes de descarga). Vacía = sin restricción, solo para
    # desarrollo. Es provisoria: cuando exista el módulo de autenticación pasa a pedirse un usuario administrador.
    clave_admin: str = field(default_factory=lambda: os.getenv("CLAVE_ADMIN", ""))
    # Tamaño máximo de un PDF subido (MB).
    max_mb_carga: int = field(default_factory=lambda: int(os.getenv("MAX_MB_CARGA", "500")))


config = Config()
