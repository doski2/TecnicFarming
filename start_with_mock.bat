@echo off
chcp 65001 >nul 2>&1
REM GUI + simulador del mod (pruebas sin FS25). Lo simulado se ve en la GUI pero NO se graba.
REM Escenarios: start_with_mock.bat [ciclo^|siembra^|trabajo^|cosecha^|transporte]   (por defecto: ciclo)

cd /d "%~dp0"
set ESCENARIO=%1
if "%ESCENARIO%"=="" set ESCENARIO=ciclo

start "FS25 Eficiencia" "%~dp0start_eficiencia.bat"
timeout /t 2 /nobreak >nul
start "FS25 Simulador" cmd /k python Scripts\mock_telemetry.py --escenario %ESCENARIO%

echo.
echo [OK] GUI + simulador (%ESCENARIO%) en marcha
echo [OK] Para FS25 real: cierra el simulador y usa start_eficiencia.bat
echo.
