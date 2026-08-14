import os
import time
import json
import requests
import urllib3
from dotenv import load_dotenv
from typing import List, Optional
from fastapi import FastAPI, BackgroundTasks, Query
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

# Silenciar advertencias de certificados SSL
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
load_dotenv()

# Cargar mapeo de id_sistema a nombres
with open("sistemaDiarios.json", "r", encoding="utf-8") as f:
    MAPPING_DESCARGAS = json.load(f)

app = FastAPI(
    title="API Hemeroteca Digital",
    description="API para la descarga automatizada de documentos históricos en PDF",
    version="1.0.0"
)

# Configuración base
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Referer": "https://hemerotecadigital.bn.gob.ar/"
}
DIRECTORIO_BASE = os.getenv("DIRECTORIO_DESCARGAS","./download")

# Función core para descargar un solo PDF
def descargar_pdf(id_sistema: str, anio: str, mes: str, dia: str, edicion: str = "00001") -> dict:
    fecha_str = f"{anio}{mes}{dia}"
    # Obtener nombre de la publicación desde el sistemaDiarios.json
    nombre_publicacion = MAPPING_DESCARGAS.get(id_sistema, id_sistema)

    nombre_archivo = f"BNA_S{id_sistema}_{fecha_str}N{edicion}.pdf"

    url_descarga = (
        f"https://hemerotecadigital.bn.gob.ar/render.php?"
        f"url={id_sistema}/{anio}/{nombre_archivo}&system={id_sistema}&download=1"
    )

    print(f"url_descarga = {url_descarga}")

    nombre_archivo_destino = f"{nombre_publicacion}_{fecha_str}.pdf"
    carpeta_destino = os.path.join(DIRECTORIO_BASE, nombre_publicacion, anio, mes)
    os.makedirs(carpeta_destino, exist_ok=True)
    ruta_local = os.path.join(carpeta_destino, nombre_archivo_destino)

    if os.path.exists(ruta_local):
        return {"fecha": fecha_str, "estado": "omitido", "mensaje": "El archivo ya existe"}

    try:
        response = requests.get(
            url_descarga,
            headers=HEADERS,
            stream=True,
            timeout=15,
            verify=False
        )

        if response.status_code == 200 and "application/pdf" in response.headers.get("Content-Type", "").lower():
            with open(ruta_local, "wb") as f:
                for chunk in response.iter_content(chunk_size=8192):
                    f.write(chunk)
            return {"fecha": fecha_str, "estado": "exito", "archivo": nombre_archivo}
        else:
            return {"fecha": fecha_str, "estado": "no_encontrado", "http_code": response.status_code}

    except Exception as e:
        return {"fecha": fecha_str, "estado": "error", "detalle": str(e)}


# Función auxiliar para recorrer días de un mes
def procesar_mes(id_sistema: str, anio: str, mes: str, edicion: str = "00001", digitos_edicion: int = 5) -> List[dict]:
    resultados = []
    # Genera días del 01 al 31
    for d in range(1, 32):
        dia_str = f"{d:02d}"
        print(f"id_sistema= {id_sistema} --- anio = {anio} --- mes = {mes} --- dia_str = {dia_str} ... edicion = {edicion}")
        res = descargar_pdf(id_sistema, anio, mes, dia_str, edicion)
        if res["estado"] == "exito":
            resultados.append(res)
            edicion = str(int(edicion) + 1).zfill(digitos_edicion)  # Incrementar el número de edición
            print(f"edicion - {edicion}")
        time.sleep(0.5)  # Pausa de cortesía
    return resultados


# ==========================================================
# ENDPOINTS
# ==========================================================

@app.get("/api/status")
def status():
    return {"mensaje": "API Hemeroteca Digital activa. Visita /docs para probar los endpoints."}


# 1. Todos los archivos de un año X
@app.post("/api/v1/descargar/anio")
def descargar_por_anio(
    id_sistema: str,
    anio: str,
    edicion: str = "00001",
    background_tasks: BackgroundTasks = None,
    digitos_edicion: int = 5
):
    """
    Descarga todos los archivos disponibles para un año en particular (recorre los 12 meses).
    """
    def tarea_lote():
        for m in range(1, 13):
            mes_str = f"{m:02d}"
            procesar_mes(id_sistema, anio, mes_str, edicion,digitos_edicion)

    # Se ejecuta en segundo plano para no congelar la petición HTTP
    background_tasks.add_task(tarea_lote)
    return {
        "estado": "iniciado",
        "mensaje": f"Se ha iniciado la descarga en segundo plano para el año {anio}",
        "id_sistema": id_sistema
    }


# 2. Todos los archivos de un año X y un mes Y
@app.get("/api/v1/descargar/mes")
def descargar_por_mes(
    id_sistema: str,
    anio: str,
    mes: str,
    edicion: str = "00001",
    digitos_edicion: int = 5
):
    """
    Descarga sincrónica de todos los días de un mes específico (ej: mes='01' para Enero).
    """
    mes_formatted = f"{int(mes):02d}"
    resultados = procesar_mes(id_sistema, anio, mes_formatted, edicion, digitos_edicion)
    return {
        "id_sistema": id_sistema,
        "anio": anio,
        "mes": mes_formatted,
        "total_descargados": len(resultados),
        "detalle": resultados
    }

# 3. Todos los archivos de varios años a la vez
@app.post("/api/v1/descargar/anios-multiples")
def descargar_por_varios_anios(
    id_sistema: str,
    anios: List[str] = Query(..., description="Lista de años, ej: ?anios=1870&anios=1871&anios=1872"),
    edicion: str = "00001",
    background_tasks: BackgroundTasks = None,
    digitos_edicion: int = 5
):
    """
    Recibe una lista de años y los descarga consecutivamente en segundo plano.
    """
    def tarea_lote_multianio():
        for anio in anios:
            for m in range(1, 13):
                mes_str = f"{m:02d}"
                procesar_mes(id_sistema, anio, mes_str, edicion,digitos_edicion)

    background_tasks.add_task(tarea_lote_multianio)
    return {
        "estado": "iniciado",
        "mensaje": f"Se inició la descarga en segundo plano para los años: {', '.join(anios)}",
        "id_sistema": id_sistema
    }


# ==========================================================
# FRONTEND ESTÁTICO
# ==========================================================
# Se monta al final, después de todas las rutas /api/..., para que
# las rutas explícitas tengan prioridad y "/" sirva el index.html.
app.mount("/", StaticFiles(directory="static", html=True), name="frontend")
