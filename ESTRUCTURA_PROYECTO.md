# Estructura del proyecto

## Árbol

```text
TecnicFarming/
├── SHTelemetry/                 Mod de FS25 (Lua): captura la telemetría y la escribe en la pipe
│   ├── SHTelemetry.lua          Motor, marchas, consumo, JSON y pipe
│   └── SHTelemetry_Extensions.lua  Posición, apero, ruedas (MR), campo, cargas, cosecha y siembra
├── Scripts/
│   ├── efficiency_gui.py        GUI tkinter (una pantalla; se abre en el 2.º monitor)
│   ├── efficiency_core.py       Fachada de los cálculos: reexporta los ec_*.py (se importa como ec)
│   ├── ec_base.py               Perfiles, puntuaciones, patinaje, límites, pendiente, pedal, velocidad recomendada
│   ├── ec_vivo.py               Protección, consejos, análisis en vivo y acumulador de la sesión
│   ├── ec_historial.py          Historial grabado y cargador común de estadísticas
│   ├── ec_config.py             Configuración, ancho, precio, partida y campo
│   ├── ec_cosecha.py            Modo cosechadora e histórico de cosecha
│   ├── ec_siembra.py            Modo siembra e histórico de siembra
│   ├── telemetry_source.py      Servidor de la pipe, normalización, grabación y log de validación
│   ├── mock_telemetry.py        Simulador del mod para probar sin juego
│   └── test_*.py                Tests (unittest)
├── Data/
│   ├── efficiency_config.json   Ajustes manuales por herramienta (ancho, velocidad máx.) y precio
│   ├── sessions/                Sesiones grabadas (no se versionan)
│   └── logs/                    Logs de validación (no se versionan)
├── Docs/                        Guías (índice en Docs/README.md)
├── start_eficiencia.bat         Abre la GUI
├── start_with_mock.bat          GUI + simulador
├── run_tests.bat                Tests
├── install.bat                  Comprueba Python y tkinter
└── MANTENIMIENTO.md             Qué revisar cada día de la semana y registro de revisiones
```

## Flujo de datos

```text
FS25 + MoreRealistic
   │  SHTelemetry (Lua, ~30 Hz; contexto a 2 Hz)
   ▼
\\.\pipe\SHTelemetry  (una línea JSON por muestra)
   │
   ▼
telemetry_source.py ── Normalizer (fusiona) ── SessionRecorder (1 muestra/s) ──► Data/sessions/*.jsonl
   │                                         └─ ValidationLog ──────────────────► Data/logs/*.log
   ▼
efficiency_gui.py ── efficiency_core.py (análisis en vivo, HarvestTracker, SowingTracker)
   ▲
   └── historial: load_history / load_harvest_stats / load_sowing_stats (Data/sessions)
```

La GUI es el **único** servidor de la pipe y el único grabador (el backend Node se retiró el
2026-11-20). Solo puede haber una GUI abierta a la vez.

## Qué se graba

Una muestra por segundo (`Data/sessions/<campo_N|sin_campo>/AAAA-MM-DD_vehiculo_TIPO.jsonl`):

- **Trabajo en campo:** apero bajado, en movimiento y con un tipo de implemento reconocido. Va a la
  carpeta del campo (el detectado por el mod o el elegido a mano). Las cosechadoras guardan además
  la tolva (`tankMassT`) y las sembradoras la semilla y el abono (`seedLiters`, `fertLiters`).
- **Transporte:** sin trabajar y a 3 km/h o más (también con el apero subido); `workType:
  TRANSPORT`, siempre en `sin_campo`, con la carga que llevan el vehículo y sus remolques.

Campos: [GUIA_DATOS_TELEMETRIA.md](./Docs/GUIA_DATOS_TELEMETRIA.md).

## Documentación

Índice: [Docs/README.md](./Docs/README.md). Pendientes y mejoras:
[Docs/Development/ANALISIS_Y_MEJORAS.md](./Docs/Development/ANALISIS_Y_MEJORAS.md).
Revisión semanal (un tema por día) y registro: [MANTENIMIENTO.md](./MANTENIMIENTO.md).
