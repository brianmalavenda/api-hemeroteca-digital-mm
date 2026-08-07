"""
Digitalizador de Archivos - Renombrado por lote
------------------------------------------------
Aplicacion de escritorio (Windows) para renombrar de forma masiva y ordenada
los archivos escaneados de un diario/libro, siguiendo la convencion:

    NombreDiario_AAAA-MM-DD_0001.ext

Autor: generado con Claude para trabajo de investigacion universitaria.
"""

import os
import re
import csv
import sys
from datetime import datetime

import tkinter as tk
from tkinter import ttk, filedialog, messagebox

APP_TITLE = "Digitalizador de Archivos - Renombrado por Lote"

# Caracteres invalidos para nombres de archivo en Windows
INVALID_CHARS = r'\/:*?"<>|'


def sanitize(text: str) -> str:
    """Limpia un string para que sea valido como nombre de archivo en Windows."""
    text = text.strip()
    for ch in INVALID_CHARS:
        text = text.replace(ch, "")
    text = re.sub(r"\s+", "_", text)
    return text


def natural_sort_key(s: str):
    """Key de ordenamiento natural: 'pagina2' antes que 'pagina10'."""
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


class DigitalizadorApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("640x560")
        self.root.resizable(False, False)

        self.pending_renames = []  # lista de tuplas (ruta_vieja, ruta_nueva)
        self.last_log_path = None

        self._build_ui()

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        pad = {"padx": 10, "pady": 6}

        main = ttk.Frame(self.root, padding=15)
        main.pack(fill="both", expand=True)

        ttk.Label(main, text=APP_TITLE, font=("Segoe UI", 13, "bold")).pack(
            anchor="w", pady=(0, 10)
        )

        # 1) Ruta de la carpeta -------------------------------------------------
        frame_ruta = ttk.LabelFrame(main, text="1. Carpeta con los archivos a renombrar")
        frame_ruta.pack(fill="x", **pad)

        self.var_ruta = tk.StringVar()
        entry_ruta = ttk.Entry(frame_ruta, textvariable=self.var_ruta, width=60)
        entry_ruta.grid(row=0, column=0, padx=8, pady=8, sticky="w")
        ttk.Button(frame_ruta, text="Examinar...", command=self.browse_folder).grid(
            row=0, column=1, padx=8, pady=8
        )

        # 2) Nombre del diario ----------------------------------------------------
        frame_diario = ttk.LabelFrame(main, text="2. Nombre del diario")
        frame_diario.pack(fill="x", **pad)

        self.var_diario = tk.StringVar()
        ttk.Entry(frame_diario, textvariable=self.var_diario, width=40).grid(
            row=0, column=0, padx=8, pady=8, sticky="w"
        )

        # 3) Fecha -----------------------------------------------------------------
        frame_fecha = ttk.LabelFrame(main, text="3. Fecha de la edicion (Ano / Mes / Dia)")
        frame_fecha.pack(fill="x", **pad)

        self.var_anio = tk.StringVar()
        self.var_mes = tk.StringVar()
        self.var_dia = tk.StringVar()

        ttk.Label(frame_fecha, text="Ano (AAAA):").grid(row=0, column=0, padx=8, pady=8)
        ttk.Entry(frame_fecha, textvariable=self.var_anio, width=8).grid(
            row=0, column=1, padx=4, pady=8
        )
        ttk.Label(frame_fecha, text="Mes (MM):").grid(row=0, column=2, padx=8, pady=8)
        ttk.Entry(frame_fecha, textvariable=self.var_mes, width=5).grid(
            row=0, column=3, padx=4, pady=8
        )
        ttk.Label(frame_fecha, text="Dia (DD):").grid(row=0, column=4, padx=8, pady=8)
        ttk.Entry(frame_fecha, textvariable=self.var_dia, width=5).grid(
            row=0, column=5, padx=4, pady=8
        )

        # 4) Numero de orden -------------------------------------------------------
        frame_orden = ttk.LabelFrame(main, text="4. Numero de orden inicial")
        frame_orden.pack(fill="x", **pad)

        self.var_orden = tk.StringVar(value="1")
        ttk.Entry(frame_orden, textvariable=self.var_orden, width=10).grid(
            row=0, column=0, padx=8, pady=8, sticky="w"
        )
        ttk.Label(
            frame_orden,
            text="(los archivos se numeran en orden natural a partir de este numero)",
        ).grid(row=0, column=1, padx=8, pady=8, sticky="w")

        # Botones -------------------------------------------------------------------
        frame_botones = ttk.Frame(main)
        frame_botones.pack(fill="x", pady=(10, 4))

        ttk.Button(frame_botones, text="Vista previa", command=self.preview).pack(
            side="left", padx=4
        )
        self.btn_renombrar = ttk.Button(
            frame_botones, text="Renombrar archivos", command=self.rename_files, state="disabled"
        )
        self.btn_renombrar.pack(side="left", padx=4)
        self.btn_deshacer = ttk.Button(
            frame_botones, text="Deshacer ultimo renombrado", command=self.undo_last, state="disabled"
        )
        self.btn_deshacer.pack(side="left", padx=4)

        # Log / resultados ------------------------------------------------------------
        frame_log = ttk.LabelFrame(main, text="Resultado")
        frame_log.pack(fill="both", expand=True, **pad)

        self.text_log = tk.Text(frame_log, height=12, wrap="none", font=("Consolas", 9))
        self.text_log.pack(fill="both", expand=True, padx=6, pady=6)

        scrollbar = ttk.Scrollbar(self.text_log, command=self.text_log.yview)
        self.text_log.configure(yscrollcommand=scrollbar.set)

    # -------------------------------------------------------------- acciones
    def browse_folder(self):
        folder = filedialog.askdirectory(title="Seleccionar carpeta con los archivos")
        if folder:
            self.var_ruta.set(folder)

    def log(self, msg: str):
        self.text_log.insert("end", msg + "\n")
        self.text_log.see("end")

    def get_files(self, folder: str):
        """Devuelve la lista de archivos (no carpetas) ordenados naturalmente."""
        files = [
            f for f in os.listdir(folder)
            if os.path.isfile(os.path.join(folder, f))
        ]
        files.sort(key=natural_sort_key)
        return files

    def validate_inputs(self):
        ruta = self.var_ruta.get().strip()
        diario = self.var_diario.get().strip()
        anio = self.var_anio.get().strip()
        mes = self.var_mes.get().strip()
        dia = self.var_dia.get().strip()
        orden = self.var_orden.get().strip()

        if not ruta or not os.path.isdir(ruta):
            messagebox.showerror("Error", "La ruta indicada no es una carpeta valida.")
            return None
        if not diario:
            messagebox.showerror("Error", "Falta el nombre del diario.")
            return None
        if not (anio.isdigit() and len(anio) == 4):
            messagebox.showerror("Error", "El ano debe tener 4 digitos (ej: 1998).")
            return None
        if not (mes.isdigit() and 1 <= int(mes) <= 12):
            messagebox.showerror("Error", "El mes debe ser un numero entre 1 y 12.")
            return None
        if not (dia.isdigit() and 1 <= int(dia) <= 31):
            messagebox.showerror("Error", "El dia debe ser un numero entre 1 y 31.")
            return None
        if not orden.isdigit() or int(orden) < 0:
            messagebox.showerror("Error", "El numero de orden inicial debe ser un entero positivo.")
            return None

        # Verificamos que la fecha exista de verdad (ej: rechaza 31/02)
        try:
            datetime(int(anio), int(mes), int(dia))
        except ValueError:
            messagebox.showerror("Error", "La fecha ingresada no es valida.")
            return None

        files = self.get_files(ruta)
        if not files:
            messagebox.showwarning("Aviso", "No se encontraron archivos en la carpeta seleccionada.")
            return None

        return {
            "ruta": ruta,
            "diario": sanitize(diario),
            "fecha": f"{int(anio):04d}-{int(mes):02d}-{int(dia):02d}",
            "orden_inicial": int(orden),
            "files": files,
        }

    def build_rename_plan(self, data):
        ruta = data["ruta"]
        diario = data["diario"]
        fecha = data["fecha"]
        orden = data["orden_inicial"]
        files = data["files"]

        # Ancho del padding: minimo 4 digitos, se agranda si hace falta
        max_num = orden + len(files) - 1
        width = max(4, len(str(max_num)))

        plan = []
        used_names = set()
        for i, filename in enumerate(files):
            ext = os.path.splitext(filename)[1]  # incluye el punto, ej ".jpg"
            num = orden + i
            new_name = f"{diario}_{fecha}_{num:0{width}d}{ext}"

            # Evita colisiones si por algun motivo se repite un nombre
            candidate = new_name
            suffix = 1
            while candidate in used_names or (
                candidate != filename and os.path.exists(os.path.join(ruta, candidate))
            ):
                candidate = f"{diario}_{fecha}_{num:0{width}d}_{suffix}{ext}"
                suffix += 1
            used_names.add(candidate)

            plan.append((filename, candidate))
        return plan

    def preview(self):
        data = self.validate_inputs()
        if not data:
            return
        plan = self.build_rename_plan(data)
        self.pending_renames = [
            (os.path.join(data["ruta"], old), os.path.join(data["ruta"], new))
            for old, new in plan
        ]
        self._plan_folder = data["ruta"]

        self.text_log.delete("1.0", "end")
        self.log(f"Vista previa - {len(plan)} archivo(s) en: {data['ruta']}\n")
        for old, new in plan:
            self.log(f"  {old}  ->  {new}")

        self.btn_renombrar.config(state="normal")

    def rename_files(self):
        if not self.pending_renames:
            messagebox.showwarning("Aviso", "Primero generá la vista previa.")
            return

        confirm = messagebox.askyesno(
            "Confirmar",
            f"Se van a renombrar {len(self.pending_renames)} archivo(s).\n"
            "Esta accion no se puede deshacer automaticamente salvo con el boton "
            "'Deshacer ultimo renombrado'. ¿Continuar?",
        )
        if not confirm:
            return

        errores = []
        realizados = []

        # Paso 1: renombrar a nombres temporales para evitar colisiones
        # cuando el nombre nuevo coincide con el nombre viejo de otro archivo.
        temp_map = []
        for old, new in self.pending_renames:
            temp = old + ".__tmp_rename__"
            try:
                os.rename(old, temp)
                temp_map.append((temp, new, old))
            except OSError as e:
                errores.append((old, new, str(e)))

        for temp, new, original_old in temp_map:
            try:
                os.rename(temp, new)
                realizados.append((original_old, new))
            except OSError as e:
                # intenta restaurar el nombre original si falla el paso final
                try:
                    os.rename(temp, original_old)
                except OSError:
                    pass
                errores.append((original_old, new, str(e)))

        # Guardar log CSV con trazabilidad original -> nuevo
        log_path = os.path.join(
            self._plan_folder,
            f"log_renombrado_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
        )
        with open(log_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["nombre_original", "nombre_nuevo"])
            for old, new in realizados:
                writer.writerow([os.path.basename(old), os.path.basename(new)])

        self.last_log_path = log_path
        self.btn_deshacer.config(state="normal")

        self.log("\n--- RENOMBRADO COMPLETADO ---")
        self.log(f"Archivos renombrados: {len(realizados)}")
        if errores:
            self.log(f"Errores: {len(errores)}")
            for old, new, err in errores:
                self.log(f"  ERROR: {old} -> {new} ({err})")
        self.log(f"Log guardado en: {log_path}")

        messagebox.showinfo(
            "Listo",
            f"Renombrado completado.\n{len(realizados)} archivo(s) renombrados.\n"
            f"Log: {log_path}",
        )

        self.pending_renames = []
        self.btn_renombrar.config(state="disabled")

    def undo_last(self):
        if not self.last_log_path or not os.path.isfile(self.last_log_path):
            messagebox.showwarning("Aviso", "No hay un log de renombrado reciente para deshacer.")
            return

        confirm = messagebox.askyesno(
            "Confirmar", "Esto va a restaurar los nombres originales del ultimo renombrado. ¿Continuar?"
        )
        if not confirm:
            return

        folder = os.path.dirname(self.last_log_path)
        restaurados = 0
        errores = 0
        with open(self.last_log_path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                original = os.path.join(folder, row["nombre_original"])
                nuevo = os.path.join(folder, row["nombre_nuevo"])
                try:
                    if os.path.exists(nuevo):
                        os.rename(nuevo, original)
                        restaurados += 1
                except OSError:
                    errores += 1

        self.log(f"\n--- DESHACER COMPLETADO --- restaurados: {restaurados}, errores: {errores}")
        messagebox.showinfo("Listo", f"Se restauraron {restaurados} archivo(s).")
        self.btn_deshacer.config(state="disabled")
        self.last_log_path = None


def main():
    root = tk.Tk()
    try:
        style = ttk.Style()
        if "vista" in style.theme_names():
            style.theme_use("vista")
    except Exception:
        pass
    app = DigitalizadorApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
