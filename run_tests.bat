@echo off
setlocal
echo ====================================================
echo   TecnicFarming - Suite de Tests
echo ====================================================

echo [1/2] Ejecutando tests del Backend (Node.js)...
cd /d "%~dp0Dashboard\backend"
call npm test
if %errorlevel% neq 0 (
    echo [ERROR] Los tests del Backend fallaron.
    exit /b %errorlevel%
)

echo.
echo [2/2] Ejecutando tests de Python (eficiencia y fuente local)...
cd /d "%~dp0"
python Scripts\test_efficiency_core.py
if %errorlevel% neq 0 (
    echo [ERROR] Los tests de eficiencia fallaron.
    exit /b %errorlevel%
)
python Scripts\test_telemetry_source.py
if %errorlevel% neq 0 (
    echo [ERROR] Los tests de la fuente local (pipe) fallaron.
    exit /b %errorlevel%
)

echo.
echo ====================================================
echo   TODOS LOS TESTS PASARON CORRECTAMENTE
echo ====================================================
pause
