@echo off
chcp 65001 >nul 2>&1
REM GUI de eficiencia (Dashboard v2, Python/tkinter).
REM Recibe la telemetria del mod por la Named Pipe, graba las sesiones y se abre en el 2.o monitor.
REM Uso: start_eficiencia.bat [--monitor 1^|2] [--pipe NOMBRE]
REM Solo puede haber una GUI abierta: la pipe tiene un unico servidor.

cd /d "%~dp0"
python Scripts\efficiency_gui.py %*
if %errorlevel% neq 0 (
    echo.
    echo [ERROR] No se pudo iniciar la GUI. Comprueba que Python 3.10+ con tkinter esta instalado
    echo         y que no hay otra GUI abierta ^(la pipe solo admite una^).
    pause
)
