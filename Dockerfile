FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

# Dependencias primero (capa cacheada: solo se reinstala si cambia pyproject.toml)
COPY pyproject.toml ./
RUN python -c "import tomllib, subprocess, sys; deps = tomllib.load(open('pyproject.toml', 'rb'))['project']['dependencies']; subprocess.check_call([sys.executable, '-m', 'pip', 'install', '--no-cache-dir', *deps])"

# Código de la aplicación y datos para la carga inicial del catálogo
COPY app ./app
COPY static ./static
COPY main.py sistemaDiarios.json ./
COPY cache ./cache

ENV DIRECTORIO_DESCARGAS=/download
RUN mkdir -p /download \
    && useradd --create-home --uid 1000 appuser \
    && chown -R appuser:appuser /app /download
USER appuser

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/status')" || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
