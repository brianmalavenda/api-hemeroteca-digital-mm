"""
Digitalizador Automático de Archivos - Proceso Completo para un Mes
--------------------------------------------------------------------
Automatiza el proceso de renombrado, conversión a PDF y unificación
para todo un mes a partir de un path de inicio.

Autor: Versión automatizada para meses
"""

import os
import re
import csv
import sys
from datetime import datetime
from pathlib import Path

try:
    from PIL import Image
    from pypdf import PdfReader, PdfWriter
except ImportError:
    print("Error: Faltan librerías requeridas.")
    print("Por favor instale: pip install Pillow pypdf")
    sys.exit(1)

APP_TITLE = "Digitalizador Automático - Mes Completo"

INVALID_CHARS = r'\/:*?"<>|'


def sanitize(text: str) -> str:
    """Limpia un string para que sea válido como nombre de archivo."""
    text = text.strip()
    for ch in INVALID_CHARS:
        text = text.replace(ch, "")
    text = re.sub(r"\s+", "_", text)
    return text


def natural_sort_key(s: str):
    """Key de ordenamiento natural: 'pagina2' antes que 'pagina10'."""
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def build_rename_plan(files, diario, fecha, orden_inicial):
    """Genera el plan de renombrado para una fecha específica."""
    max_num = orden_inicial + len(files) - 1
    width = max(4, len(str(max_num)))

    plan = []
    used_names = set()
    for i, filename in enumerate(files):
        ext = os.path.splitext(filename)[1]
        num = orden_inicial + i
        new_name = f"{diario}_{fecha}_{num:0{width}d}{ext}"

        candidate = new_name
        suffix = 1
        while candidate in used_names or (
            candidate != filename and os.path.exists(os.path.join(files[0], candidate))
        ):
            candidate = f"{diario}_{fecha}_{num:0{width}d}_{suffix}{ext}"
            suffix += 1
        used_names.add(candidate)

        plan.append((filename, candidate))
    return plan


def validate_date(year, month):
    """Valida que la fecha sea válida."""
    try:
        datetime(int(year), int(month), 1)
        return True
    except ValueError:
        return False


def process_date_folder(base_path, diario, year, month, dia, orden_inicial, log_file):
    """Procesa una fecha específica: renombrado, conversión y unificación."""
    fecha_str = f"{int(year):04d}{int(month):02d}{dia:02d}"
    folder_path = os.path.join(base_path, f"{year}-{month}-{dia}")

    if not os.path.exists(folder_path):
        with open(log_file, "a", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["FECHA", "ERROR", "MENSAJE"])
            writer.writerow([fecha_str, "NO_EXISTE", f"Carpeta no encontrada: {folder_path}"])
        print(f"  [SKIP] {year}-{month}-{dia} - Carpeta no encontrada")
        return False

    if not os.path.isdir(folder_path):
        with open(log_file, "a", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["FECHA", "ERROR", "MENSAJE"])
            writer.writerow([fecha_str, "NO_CARPETA", f"La ruta no es una carpeta: {folder_path}"])
        print(f"  [SKIP] {year}-{month}-{dia} - No es una carpeta")
        return False

    print(f"  [Processing] {year}-{month}-{dia}")
    
    try:
        files = [
            f for f in os.listdir(folder_path)
            if os.path.isfile(os.path.join(folder_path, f)) and not f.endswith(".csv")
        ]
        files.sort(key=natural_sort_key)
    except Exception as e:
        with open(log_file, "a", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["FECHA", "ERROR", "MENSAJE"])
            writer.writerow([fecha_str, "LECTURA_ARCHIVOS", str(e)])
        print(f"    [ERROR] No se pudieron leer los archivos: {e}")
        return False

    if not files:
        with open(log_file, "a", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["FECHA", "AVISO", "MENSAJE"])
            writer.writerow([fecha_str, "SIN_ARCHIVOS", "No hay archivos en la carpeta"])
        print(f"    [SKIP] No hay archivos")
        return False

    renamed = 0
    converted = 0
    merged = False

    for file_name in files:
        file_path = os.path.join(folder_path, file_name)
        base_name = os.path.splitext(file_name)[0]
        old_name = file_name
        new_name = base_name

    plan = build_rename_plan(folder_path, files, diario, fecha_str, orden_inicial)
    
    temp_rename_map = []
    for old, new in plan:
        temp = os.path.join(folder_path, old) + ".__tmp_rename__"
        source = os.path.join(folder_path, old)
        target = os.path.join(folder_path, new)
        os.rename(source, temp)
        temp_rename_map.append((temp, target, old))

    for temp, target, original in temp_rename_map:
        os.rename(temp, target)
        renamed += 1

    plan_finished_files = []
    for x, y in temp_rename_map:
        plan_finished_files.append(x.replace(".__tmp_rename__", ""))

    pdf_dir = os.path.join(folder_path, "versiones_pdf")
    os.makedirs(pdf_dir, exist_ok=True)
    
    check_after = []
    
    for file in plan_finished_files:
        if file.lower().endswith(".pdf"):
            writer_add = PdfWriter()
            with open(file, "rb") as f:
                reader = PdfReader(f)
                for page in reader.pages:
                    writer_add.add_page(page)
            output_path = os.path.join(pdf_dir, os.path.basename(file))
            with open(output_path, "wb") as f_out:
                writer_add.write(f_out)
            converted += 1
            check_after.append(file)
        else:
            temp_pdf = file + ".__tmp_conv__.pdf"
            img_obj = Image.open(file)
            if img_obj.mode != "RGB":
                img_obj = img_obj.convert("RGB")
            img_obj.save(temp_pdf, "PDF", resolution=100.0)
            
            reader_check = PdfReader(temp_pdf)
            writer_check = PdfWriter()
            for page in reader_check.pages:
                writer_check.add_page(page)
            
            output_path = os.path.join(pdf_dir, os.path.splitext(os.path.basename(file))[0] + ".pdf")
            with open(output_path, "wb") as f_out:
                writer_check.write(f_out)
            
            os.remove(temp_pdf)
            converted += 1
            check_after.append(file)

    if check_after:
        merger = PdfWriter()
        for x in check_after:
            merger.append(x)
        
        output_file = os.path.join(folder_path, f"{diario}_{fecha_str}.pdf")
        with open(output_file, "wb") as f_out:
            merger.write(f_out)
        merger.close()
        merged = True

    log_entry = [
        fecha_str, "EXITO", 
        f"Renombrado:{renamed}  Conversión:{converted}  Unificación:{1 if merged else 0}"
    ]
    with open(log_file, "a", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(log_entry)

    print(f"  [OK] {year}-{month}-{dia}  Renombrado:{renamed}  Conversión:{converted}  Unificado:{merged}")
    return True


def main():
    if len(sys.argv) < 2:
        print("Uso: python digitalizador_automatico.py <path_inicial> [diario] [año] [mes] [orden_inicial]")
        print("\nEjemplos:")
        print("  python digitalizador_automatico.py /ruta/a/diarios")
        print("  python digitalizador_automatico.py /ruta/a/diarios ' Diario X' 2024 9 1")
        sys.exit(1)

    base_path = sys.argv[1].rstrip(os.sep)

    diario = sys.argv[2].strip() if len(sys.argv) > 2 else "Diario"
    year = sys.argv[3] if len(sys.argv) > 3 else None
    month = sys.argv[4] if len(sys.argv) > 4 else None
    orden_inicial = int(sys.argv[5]) if len(sys.argv) > 5 else 1

    log_file = os.path.join(base_path, f"log_auto_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv")

    with open(log_file, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["FECHA", "ESTADO", "DOCUMENTACION"])
        writer.writerow([], [])
        writer.writerow(["CONFIGURACION", "parametros", f"Diario:{diario}, Año:{year}, Mes:{month}, Orden_inicial:{orden_inicial}"])
        writer.writerow([], [])

    diario_sanitized = sanitize(diario)

    if year and month:
        if not validate_date(year, month):
            print(f"Error: La fecha '{year}-{month}' no es válida")
            sys.exit(1)

        start_date = datetime(int(year), int(month), 1)
        total_days = start_date.day

        for dia in range(1, total_days + 1):
            try:
                process_date_folder(base_path, diario_sanitized, year, month, dia, orden_inicial, log_file)
            except Exception as e:
                with open(log_file, "a", encoding="utf-8", newline="") as f:
                    writer = csv.writer(f)
                    writer.writerow([], [])
                    writer.writerow(["FECHA", "ERROR", "MENSAJE"])
                    writer.writerow([f"{year}-{month}-{dia:02d}", "EXCEPCION", str(e)])
                print(f"    [ERROR] Excepción: {e}")
                continue
    else:
        print("Carpeta base:", base_path)
        for item in os.listdir(base_path):
            item_path = os.path.join(base_path, item)
            if os.path.isdir(item_path):
                parts = item.split('-')
                if len(parts) == 3:
                    y, m, d = parts
                    if y.isdigit() and m.isdigit() and d.isdigit():
                        try:
                            process_date_folder(base_path, diario_sanitized, y, m, d, orden_inicial, log_file)
                        except Exception:
                            continue

    print(f"\nProceso completado. Log guardado en: {log_file}")


if __name__ == "__main__":
    main()