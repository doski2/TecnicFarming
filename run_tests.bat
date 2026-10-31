@echo off
setlocal
echo ====================================================
echo   TecnicFarming - Suite de Tests
echo ====================================================

echo [1/3] Ejecutando tests del Backend (Node.js)...
cd /d "%~dp0Dashboard\backend"
call npm test
if %errorlevel% neq 0 (
    echo [ERROR] Los tests del Backend fallaron.
    exit /b %errorlevel%
)

echo.
echo [2/3] Ejecutando tests del Frontend (Logic)...
cd /d "%~dp0"
node Tests\frontend_logic.test.js
if %errorlevel% neq 0 (
    echo [ERROR] Los tests del Frontend fallaron.
    exit /b %errorlevel%
)

echo.
echo [3/3] Ejecutando tests de analisis de sesion (Python)...
python Scripts\test_analyze_session.py
if %errorlevel% neq 0 (
    echo [ERROR] Los tests de Python fallaron.
    exit /b %errorlevel%
)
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
