FROM python:3.12-slim

WORKDIR /app

# Certificados para las requests salientes a hemerotecadigital.bn.gob.ar
RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Instalar dependencias primero (cache de capas: solo se reinstala si cambia pyproject)
COPY pyproject.toml ./
# Si versionás un lockfile, copialo también para builds reproducibles:
# COPY poetry.lock ./
# COPY uv.lock ./
RUN pip install --no-cache-dir .

# Código de la aplicación
COPY main.py sistemaDiarios.json ./
COPY static ./static

# Directorio de descargas dentro del contenedor (se monta como volumen en compose)
ENV DIRECTORIO_DESCARGAS=/download
RUN mkdir -p /download

# Usuario sin privilegios
RUN useradd --create-home appuser \
    && chown -R appuser:appuser /app /download
USER appuser

EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
