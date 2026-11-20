@echo off
chcp 65001 >nul 2>&1
REM ═══════════════════════════════════════════════════════
REM Comprobación de requisitos - TecnicFarming
REM Solo hace falta Python 3.10+ con tkinter (biblioteca estándar).
REM El backend Node se retiró el 2026-11-20: ya no hay npm install.
REM ═══════════════════════════════════════════════════════

echo.
echo [1/2] Verificando Python...
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python no está instalado o no está en el PATH
    echo         Descárgalo desde https://www.python.org/ ^(marca "Add python.exe to PATH"^)
    pause
    exit /b 1
)
for /f "tokens=*" %%i in ('python --version') do set PY_VERSION=%%i
echo [OK] %PY_VERSION%

echo [2/2] Verificando tkinter...
python -c "import tkinter" >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Falta tkinter: reinstala Python marcando "tcl/tk and IDLE"
    pause
    exit /b 1
)
echo [OK] tkinter disponible

echo.
echo Próximos pasos:
echo    1. Copia la carpeta SHTelemetry a mods\ de FS25 ^(o el .zip^)
echo    2. Ejecuta start_eficiencia.bat y entra en la partida
echo    3. Sin juego: start_with_mock.bat
echo.
echo Documentación: Docs\Setup\INSTALACION.md
echo.
pause
