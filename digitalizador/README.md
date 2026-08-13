# Antes de ejecutar el programa

1. Instalá Python 3.x en la máquina Windows (marcá "Add to PATH" en el instalador).

    Para instalar Python 3 en Windows, entra a la página oficial Python, descarga el archivo para Windows y ábrelo. Marca la casilla "Add Python.exe to PATH" (muy importante) y haz clic en "Install Now".
    https://www.python.org/downloads/windows/

2. Crear entorno virtual python

    ```bash
        ### CREAR
        python -m venv venv

        ### ACTIVAR
        ### windows
        venv\Scripts\activate

        ### linux
        source venv/bin/activate
    ```

2. Abrí una consola (cmd o PowerShell) en la carpeta donde esta el archivo digitalizador.py y corré los comandos
   * pip install pyinstaller
   * pyinstaller --onefile --windowed --name DigitalizadorArchivos digitalizador.py

    Una vez ejecutados ambos comandos, el ejecutable queda en dist\DigitalizadorArchivos.exe. Es standalone, por lo tanto no necesita instalación en la PC donde se lo use.
3. Para la conversión de archivos jpg o png a pdf es necesario instalar: pip install Pillow pypdf desde la terminal.

