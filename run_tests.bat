@echo off
setlocal
echo ====================================================
echo   TecnicFarming - Suite de Tests (Python)
echo ====================================================

cd /d "%~dp0"
echo [1/2] Eficiencia, cosecha y siembra (efficiency_core)...
python Scripts\test_efficiency_core.py
if %errorlevel% neq 0 (
    echo [ERROR] Los tests de eficiencia fallaron.
    exit /b %errorlevel%
)

echo.
echo [2/2] Pipe local, normalizacion y grabacion (telemetry_source)...
python Scripts\test_telemetry_source.py
if %errorlevel% neq 0 (
    echo [ERROR] Los tests de la fuente local ^(pipe^) fallaron.
    exit /b %errorlevel%
)

echo.
echo ====================================================
echo   TODOS LOS TESTS PASARON CORRECTAMENTE
echo ====================================================
pause
