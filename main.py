import os
import time
import json
import requests
import urllib3
import re
from dotenv import load_dotenv
from typing import List, Optional
from fastapi import FastAPI, BackgroundTasks, Query
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from bs4 import BeautifulSoup
from pathlib import Path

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
def descargar_pdf(url_descarga: str, id_sistema: str, anio: str, mes: str, dia: str, edicion: str, diario: str) -> dict:
    fecha_str = f"{anio}{mes}{dia}"
    nombre_publicacion = MAPPING_DESCARGAS.get(id_sistema, diario)

    # Nombre de archivo limpio y profesional
    nombre_archivo = f"{nombre_publicacion}_{anio}{mes}{dia}_N{edicion}.pdf"
    
    carpeta_destino = os.path.join(DIRECTORIO_BASE, nombre_publicacion, anio, mes)
    os.makedirs(carpeta_destino, exist_ok=True)
    ruta_local = os.path.join(carpeta_destino, nombre_archivo)

    if os.path.exists(ruta_local):
        return {"fecha": fecha_str, "edicion": edicion, "estado": "omitido", "mensaje": "El archivo ya existe"}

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
            return {"fecha": fecha_str, "edicion": edicion, "estado": "exito", "archivo": nombre_archivo}
        else:
            return {"fecha": fecha_str, "edicion": edicion, "estado": "no_encontrado", "http_code": response.status_code}

    except Exception as e:
        return {"fecha": fecha_str, "edicion": edicion, "estado": "error", "detalle": str(e)}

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

def parsear_mes_a_numero(nombre_mes: str) -> str:
    """Convierte el nombre del mes en español a su número de dos dígitos."""
    meses = {
        "enero": "01",
        "febrero": "02",
        "marzo": "03",
        "abril": "04",
        "mayo": "05",
        "junio": "06",
        "julio": "07",
        "agosto": "08",
        "septiembre": "09",
        "octubre": "10",
        "noviembre": "11",
        "diciembre": "12",
    }
    # Limpiamos tildes y espacios por seguridad
    nombre_limpio = nombre_mes.strip().lower()
    for k, v in meses.items():
        if k in nombre_limpio:
            return v
    return "01"  # Fallback por defecto


def obtener_o_cargar_fasciculos(anio: str, mes: str, diario: str) -> list:
    mes_formatted = f"{int(mes):02d}"
    nombre_archivo = f"{anio}.json"
    path_archivo = Path("cache", diario, nombre_archivo)

    fasciculos_anuales = []
    cache_existia = False

    # ==========================================
    # PUNTO 1: Verificar si ya existe la caché
    # ==========================================
    if path_archivo.exists():
        cache_existia = True
        print(f"[Caché Encontrada] Leyendo archivo local: {path_archivo}")
        
        try:
            with open(path_archivo, "r", encoding="utf-8") as f:
                fasciculos_anuales = json.load(f)
                return fasciculos_anuales
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Error al leer la caché existente: {str(e)}")
        

# 0. Obtener la lista de todos los fasciculos disponibles de un mes
@app.get("/api/v1/descargar/obtenerlistadoanio")
def obtener_listado_por_anio(
        id_sistema: str,
        anio: str,
        mes: str,
        diario: str
    ):

    mes_formatted = f"{int(mes):02d}"
    nombre_archivo = f"{anio}.json"
    path_archivo = Path("cache", diario, nombre_archivo)

    fasciculos_anuales = []
    cache_existia = False

    # ==========================================
    # PUNTO 1: Verificar si ya existe la caché
    # ==========================================
    if path_archivo.exists():
        cache_existia = True
        print(f"[Caché Encontrada] Leyendo archivo local: {path_archivo}")
        
        fasciculos_anuales = obtener_o_cargar_fasciculos(anio, mes_formatted)
        
        # Filtrar para comprobar si el mes buscado tiene fascículos en esta caché
        fasciculos_mes = [f for f in fasciculos_anuales if f["mes"] == mes_formatted]
        tiene_fasciculos = len(fasciculos_mes) > 0

        return {
            "estado_cache": "existia",
            "mensaje_cache": f"El archivo de caché para el año {anio} ya existía.",
            "id_sistema": id_sistema,
            "anio": anio,
            "mes": mes_formatted,
            "diario": diario,
            "tiene_fasciculos_en_mes": tiene_fasciculos,
            "total_fasciculos_mes": len(fasciculos_mes),
            "fasciculos": fasciculos_mes
        }
    # ==========================================
    # PUNTO 2: Si NO existe la caché, se genera
    # ==========================================
    else:
        cache_existia = False
        print(f"[Caché No Encontrada] Generando listado vía Web Scraping para {anio}...")
        
        # Llamamos a tu función de scraping (asegúrate de que devuelva la lista de objetos)
        fasciculos_anuales = obtener_fasciculos_desde_web(id_sistema, anio, mes, diario) # O tu función correspondiente
        
        if not fasciculos_anuales:
            return {
                "estado_cache": "creada_vacia",
                "mensaje_cache": f"No se pudo extraer información de la web o no hay registros para el año {anio}.",
                "id_sistema": id_sistema,
                "anio": anio,
                "mes": mes_formatted,
                "diario": diario,
                "tiene_fasciculos_en_mes": False,
                "total_fasciculos_mes": 0,
                "fasciculos": []
            }

        # Crear carpetas padre automáticamente si no existen
        path_archivo.parent.mkdir(parents=True, exist_ok=True)

        # Guardar el archivo JSON de caché recién creado
        try:
            with open(path_archivo, "w", encoding="utf-8") as f:
                json.dump(fasciculos_anuales, f, ensure_ascii=False, indent=4)
            print(f"[Caché Creada] Archivo guardado exitosamente en: {path_archivo}")
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Error al guardar el nuevo archivo de caché: {str(e)}")

        # Filtrar los fascículos del mes recién generado
        fasciculos_mes = [f for f in fasciculos_anuales if f["mes"] == mes_formatted]
        tiene_fasciculos = len(fasciculos_mes) > 0

        return {
            "estado_cache": "creada_nueva",
            "mensaje_cache": f"La caché no existía, se ha creado el archivo del año {anio} exitosamente.",
            "id_sistema": id_sistema,
            "anio": anio,
            "mes": mes_formatted,
            "diario": diario,
            "tiene_fasciculos_en_mes": tiene_fasciculos,
            "total_fasciculos_mes": len(fasciculos_mes),
            "fasciculos": fasciculos_mes
        }


def obtener_fasciculos_desde_web(
        id_sistema: str,
        anio: str,
        mes: str,
        diario: str
    ):
    
    url_coleccion = f"https://hemerotecadigital.bn.gob.ar/collection/{id_sistema}/{diario}/year/{anio}"
    
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    }
    
    response = requests.get(url_coleccion, headers=headers, verify=False)
    if response.status_code != 200:
        return {"error": f"No se pudo acceder a la página. Status: {response.status_code}"}
    
    soup = BeautifulSoup(response.text, 'html.parser')
    
    # Buscamos todos los elementos 'a' que tengan la clase que descubriste en el inspector
    enlaces_fasciculos = soup.find_all('a', class_="d-block text-decoration-none text-secondary fw-medium fs-5")
    
    resultados = []
    for tag in enlaces_fasciculos:
        data_year = tag.get('data-year')
        data_name = tag.get('data-name')  # Ej: "01 de mayo (N0001)"
        
        if not data_name:
            continue

        if "sin fecha" in data_name.lower() or "n0000" in data_name.lower():
            continue

        # 1. Extraer la edición usando Regex (busca una 'N' seguida de dígitos dentro de paréntesis)
        match_edicion = re.search(r"\(N(\d+)\)", data_name)
        edicion = match_edicion.group(1) if match_edicion else "00001"

        # 2. Extraer el día del texto (ej: "01" de "01 de mayo")
        match_dia = re.search(r"^(\d{1,2})", data_name)
        dia = match_dia.group(1).zfill(2) if match_dia else "01"

        # 3. Extraer el mes del texto y pasarlo a número de 2 dígitos (ej: "mayo" -> "05")
        # El texto suele ser "DD de [mes]"
        partes_texto = data_name.split(" de ")
        nombre_mes = partes_texto[1].split("(")[0].strip() if len(partes_texto) > 1 else ""
        mes = parsear_mes_a_numero(nombre_mes)

        # 4. Construir la URL final con el formato exacto que pediste
        url_descarga = (
            f"https://hemerotecadigital.bn.gob.ar/render.php?url="
            f"{id_sistema}/{anio}/BNA_S{id_sistema}_{anio}{mes}{dia}N{edicion}.pdf&"
            f"system={id_sistema}&download=1"
        )

        # 5. Armar el objeto estructurado
        fasciculo_obj = {
            "anio": anio,
            "nombre_fasciculo": data_name,
            "id_sistema": id_sistema,
            "edicion": edicion,
            "mes": mes,
            "url_descarga": url_descarga,
        }

        resultados.append(fasciculo_obj)

    return resultados


def filtrar_por_mes(fasciculos, mes_buscado="05"):
    meses_texto = {
        "01": "enero", "02": "febrero", "03": "marzo", "04": "abril",
        "05": "mayo", "06": "junio", "07": "julio", "08": "agosto",
        "09": "septiembre", "10": "octubre", "11": "noviembre", "12": "diciembre"
    }
    nombre_mes = meses_texto.get(mes_buscado, "")
    
    filtrados = []
    for f in fasciculos:
        # Puedes filtrar por el texto del mes en data-name (ej. "mayo") 
        # o inspeccionando la URL que contiene la fecha (ej. "_185205...")
        if nombre_mes in f["nombre_fasciculo"].lower() or f"1852{mes_buscado}" in f["url_descarga"]:
            filtrados.append(f)
            
    return filtrados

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
# @app.get("/api/v1/descargar/mes")
# def descargar_por_mes(
#     id_sistema: str,
#     anio: str,
#     mes: str,
#     edicion: str = "00001",
#     digitos_edicion: int = 5
# ):
#     """
#     Descarga sincrónica de todos los días de un mes específico (ej: mes='01' para Enero).
#     """
#     mes_formatted = f"{int(mes):02d}"
#     resultados = procesar_mes(id_sistema, anio, mes_formatted, edicion, digitos_edicion)
#     return {
#         "id_sistema": id_sistema,
#         "anio": anio,
#         "mes": mes_formatted,
#         "total_descargados": len(resultados),
#         "detalle": resultados
#     }

# 2b. Todos los archivos de un año X y un mes Y
@app.get("/api/v1/descargar/mes")
def descargar_por_mes(
    id_sistema: str,
    anio: str,
    mes: str,
    diario: str  # Necesitamos el nombre del diario para ubicar la carpeta de caché y descargas
):
    """
    Descarga sincrónica de todos los fascículos disponibles de un mes específico 
    utilizando la lista de caché o generándola si no existe.
    """
    mes_formatted = f"{int(mes):02d}"
    
    # 1. Obtenemos el listado anual (aprovechando la caché que ya implementamos)
    fasciculos_anuales = obtener_o_cargar_fasciculos(anio, mes_formatted, diario)
    
    if not fasciculos_anuales:
        return {
            "id_sistema": id_sistema,
            "anio": anio,
            "mes": mes_formatted,
            "total_descargados": 0,
            "detalle": [],
            "mensaje": f"No se encontraron registros para el año {anio}."
        }
    
    # 2. Filtramos usando tu función para quedarnos solo con los fascículos del mes
    fasciculos_mes = filtrar_por_mes(fasciculos_anuales, mes_formatted)
    
    if not fasciculos_mes:
        return {
            "id_sistema": id_sistema,
            "anio": anio,
            "mes": mes_formatted,
            "total_descargados": 0,
            "detalle": [],
            "mensaje": f"No hay fascículos disponibles para el mes {mes_formatted} en el año {anio}."
        }

    # 3. Iteramos por cada fascículo filtrado y ejecutamos la descarga
    resultados = []
    
    for fasciculo in fasciculos_mes:
        url_descarga = fasciculo["url_descarga"]
        edicion = fasciculo["edicion"]
        
        # Extraemos el día directamente del nombre del fasciculo o de la URL para pasarlo a la función
        # (Ej: "01 de mayo (N0001)" -> Día "01")
        match_dia = re.search(r"^(\d{1,2})", fasciculo["nombre_fasciculo"])
        dia = match_dia.group(1).zfill(2) if match_dia else "01"
        
        print(f"Descargando fascículo: {fasciculo['nombre_fasciculo']} (Edición N{edicion})")
        
        # Llamamos a tu función de descarga adaptada
        res = descargar_pdf(
            url_descarga=url_descarga,
            id_sistema=id_sistema,
            anio=anio,
            mes=mes_formatted,
            dia=dia,
            edicion=edicion,
            diario=diario
        )
        
        resultados.append(res)
        time.sleep(0.5)  # Pausa de cortesía para no saturar el servidor de la biblioteca

    return {
        "id_sistema": id_sistema,
        "anio": anio,
        "mes": mes_formatted,
        "total_procesados": len(resultados),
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
