import os
import time
import requests
import urllib3

# Silenciar las advertencias por certificados no verificados
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ==========================================
# CONFIGURACIÓN Y PARÁMETROS
# ==========================================
DIARIO = "La_gaceta_mercantil"
ID_SISTEMA = "001196977"
ANIO = "1852"
MESES = ["01"]            # '01' para Enero
DIAS = []       # Días específicos o [] para todo el mes
NUMERO_EDICION = "8447"   # '00001' por defecto

CARPETA_DESTINO = f"./descargas_hemeroteca/{DIARIO}/{ANIO}/{MESES[0]}"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Referer": "https://hemerotecadigital.bn.gob.ar/"
}

def descargar_pdf(id_sistema, anio, mes, dia, edicion="00001"):
    fecha_str = f"{anio}{mes}{dia}"
    nombre_archivo = f"BNA_S{id_sistema}_{fecha_str}N{edicion}.pdf"
    
    url_descarga = (
        f"https://hemerotecadigital.bn.gob.ar/render.php?"
        f"url={id_sistema}/{anio}/{nombre_archivo}&system={id_sistema}&download=1"
    )

    os.makedirs(CARPETA_DESTINO, exist_ok=True)
    ruta_local = os.path.join(CARPETA_DESTINO, nombre_archivo)

    if os.path.exists(ruta_local):
        print(f"[Omitido] {nombre_archivo} ya existe.")
        return 0

    print(f"[Descargando] {fecha_str}...")
    try:
        # verify=False desactiva la comprobación SSL que causa el error
        response = requests.get(
            url_descarga, 
            headers=HEADERS, 
            stream=True, 
            timeout=30, 
            verify=False
        )
        
        if response.status_code == 200 and "application/pdf" in response.headers.get("Content-Type", "").lower():
            with open(ruta_local, "wb") as f:
                for chunk in response.iter_content(chunk_size=8192):
                    f.write(chunk)
            print(f"  └─ ✔ Guardado exitosamente en {ruta_local}")
            return 1
        else:
            print(f"  └─ ✖ No disponible o respuesta no válida (HTTP {response.status_code})")
            return 0

    except Exception as e:
        print(f"  └─ ✖ Error en la descarga: {e}")
        return 0

if __name__ == "__main__":
    print("Iniciando descargas automatizadas...")
    for mes in MESES:
        dias_a_procesar = DIAS if DIAS else [f"{d:02d}" for d in range(1, 32)]

        for dia in dias_a_procesar:
            if descargar_pdf(ID_SISTEMA, ANIO, mes, dia, NUMERO_EDICION) > 0:
                NUMERO_EDICION = str(int(NUMERO_EDICION) + 1).zfill(4)  # Incrementar el número de edición
                print(f" └─ Próxima edición: {NUMERO_EDICION}")
            time.sleep(1)
            
    print("\nProceso finalizado.")