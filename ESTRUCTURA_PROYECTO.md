# Estructura del proyecto

## Árbol

```text
TecnicFarming/
+-- SHTelemetry/                 Mod de FS25 (Lua): captura datos del juego y los escribe en la Named Pipe
|   +-- SHTelemetry.lua          motor, combustible, velocidad, carga, límite de velocidad...
|   +-- SHTelemetry_Extensions.lua  implementos, ruedas, posición/campo, ancho, precio, carga transportada
|   +-- modDesc.xml
+-- Scripts/                     GUI y análisis en Python (solo biblioteca estándar)
|   +-- efficiency_gui.py        GUI de eficiencia (tkinter)
|   +-- efficiency_core.py       cálculos: puntuación, velocidad/pedal recomendados, protección, historial
|   +-- telemetry_source.py      servidor de la Named Pipe + normalización + grabador de sesiones (sin backend)
|   +-- test_*.py                tests (unittest)
+-- Dashboard/backend/           Backend Node.js (opcional)
|   +-- server.js                Express: /api/health, /api/config, /api/telemetry/status y /api/telemetry/current
|   +-- src/services/telemetry.js  lectura de la pipe, parseo y grabación
|   +-- Tests/telemetry.test.js
+-- Tests/mock_telemetry_provider.js   simulador de la pipe (sin juego)
+-- Data/
|   +-- sessions/                grabaciones .jsonl (campo_N/ y sin_campo/, que incluye el transporte)
|   +-- efficiency_config.json   ajustes manuales de la GUI (ancho, límite, precio)
+-- Docs/                        documentación (Setup/, Development/)
+-- MoreRealistic_FS25-main/     código fuente de MoreRealistic, solo de consulta
+-- start_eficiencia.bat         abre la GUI (modo local: no necesita backend)
+-- start.bat                    backend + GUI conectada al backend
+-- start_with_mock.bat          backend + simulador + GUI (pruebas sin juego)
+-- stop_dashboard.bat           cierra el backend
+-- install.bat                  instala las dependencias del backend
+-- run_tests.bat                ejecuta todas las suites
```

## Flujo de datos

```text
Modo local (por defecto)
  FS25 + SHTelemetry --> Named Pipe \\.\pipe\SHTelemetry --> efficiency_gui.py (telemetry_source.py) --> pantalla
                                                                         \--> Data/sessions/*.jsonl

Modo backend (--source http)
  FS25 + SHTelemetry --> Named Pipe --> Node (telemetry.js) --> GET /api/telemetry/current --> efficiency_gui.py
                                                        \--> Data/sessions/*.jsonl
```

Solo un programa puede tener la pipe (la GUI en modo local o el backend). Con `--source auto` la GUI prueba primero la pipe y, si está
ocupada, lee del backend.

## Qué se graba

Una muestra por segundo, con el mismo formato en la GUI y en el backend
(`Data/sessions/<campo_N|sin_campo>/AAAA-MM-DD_vehiculo_TIPO.jsonl`):

- **Trabajo en campo:** apero bajado, en movimiento y con un tipo de implemento reconocido. Va a la carpeta del campo (el detectado por el
  mod o el elegido a mano).
- **Transporte:** sin trabajar y a 3 km/h o más (también con el apero subido); `workType: TRANSPORT`, siempre en `sin_campo`, con la carga
  que llevan el vehículo y sus remolques para distinguir vacío y cargado.

Campos: [GUIA_DATOS_TELEMETRIA.md](./Docs/GUIA_DATOS_TELEMETRIA.md).

## Documentación

Índice: [Docs/README.md](./Docs/README.md). Pendientes y mejoras:
[Docs/Development/ANALISIS_Y_MEJORAS.md](./Docs/Development/ANALISIS_Y_MEJORAS.md).
