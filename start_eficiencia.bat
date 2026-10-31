@echo off
chcp 65001 >nul 2>&1
REM GUI de eficiencia (Dashboard v2, Python/tkinter).
REM Modo local por defecto: recibe la telemetria del mod por la Named Pipe y graba las sesiones,
REM SIN backend Node. Si el backend ya esta en marcha (start.bat) se conecta a el.
REM Uso: start_eficiencia.bat [--source auto^|pipe^|http] [--url http://127.0.0.1:8080]
REM Importante: no abras la GUI en modo local y el backend a la vez; solo uno puede tener la pipe.

cd /d "%~dp0"
python Scripts\efficiency_gui.py %*
if %errorlevel% neq 0 (
    echo.
    echo [ERROR] No se pudo iniciar la GUI. Comprueba que Python 3.10+ con tkinter esta instalado.
    pause
)
