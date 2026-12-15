# Análisis inteligente de la telemetría: estado y hoja de ruta

El objetivo es aprender cómo rinde cada vehículo con cada herramienta y campo para recomendar en
vivo. El diseño original (marzo-abril de 2026) estaba pensado para el dashboard web y el backend Node,
ya retirados. Aquí queda lo que se hizo y lo que sigue abierto; el texto completo está en git:
`git show 40af8d5:Docs/Development/IA_TELEMETRIA_INTELIGENTE.md`.

## 1. Cómo funciona hoy

```text
FS25 + MR (Lua) → Named Pipe → GUI → Data/sessions/*.jsonl (1 muestra/s)
                                ↑                │
                                └── historial ◄──┘  (load_history, load_harvest_stats, load_sowing_stats)
```

No hay ningún modelo entrenado: son estadísticas del historial por velocidad y reglas tomadas de
MoreRealistic.

| Objetivo del diseño                      | Cómo se resolvió                                                        |
| ---------------------------------------- | ----------------------------------------------------------------------- |
| Saber qué se hace y dónde                | El mod detecta vehículo, apero, trabajo, campo y ancho de trabajo       |
| Guardar el historial                     | JSON Lines, sin base de datos                                           |
| Mejor velocidad por vehículo y herramienta | `best_bin` y `recommend_speed` (`ec_base.py`), con `ec_historial.py`  |
| Pedal recomendado                        | `pedal_for_speed` (`ec_base.py`)                                        |
| Alertas en vivo                          | `protection_checks` y `build_advice` (`ec_vivo.py`)                     |
| Rendimiento de cosecha (t/ha, L/t)       | `ec_cosecha.py`                                                         |
| Dosis, autonomía y coste de siembra      | `ec_siembra.py`                                                         |
| ¿Llega la semilla para acabar el campo?  | `SowingTracker`, con `fieldAreaHa`                                      |

Campos grabados: [GUIA_DATOS_TELEMETRIA.md](../GUIA_DATOS_TELEMETRIA.md).

## 2. Ideas abiertas

### Mapa del campo (patinaje o rendimiento)

Pintar el campo según el patinaje o las t/ha, para compararlo con el mapa de Precision Farming. El mod
**ya envía** la posición (`vehiclePositionX/Y/Z`), pero el grabador **no la guarda**. Falta:

1. Añadir `x` y `z` a la muestra en `SessionRecorder.build_sample` (y `schemaVersion`, §7.3 de
   [ANALISIS_Y_MEJORAS.md](./ANALISIS_Y_MEJORAS.md)).
2. Dibujarlo en tkinter (el proyecto solo usa la biblioteca estándar).

Las sesiones ya grabadas no tienen posición: no servirán para el mapa.

### Ventana de trabajo antes de la lluvia

«¿Acabo el campo antes de que llueva?». El tiempo que falta se puede calcular:

```text
ha/h            = ancho (m) × velocidad (km/h) / 10
horas de juego  = ha que faltan / (ha/h) × escala de tiempo (timeScale)
margen          = horas hasta la lluvia − horas de juego
```

Lo que **no** está resuelto es saber cuándo lloverá. El SDK del equipo usa `weather:getIsRaining()`,
`getRainFallScale()`, `getTimeSinceLastRain()` y `getGroundWetness()` (estado actual), pero no
incluye el código de `Weather`: no se ha encontrado ninguna función de previsión. Hay que buscarla en
el juego antes de programar nada.

### Humedad del suelo

`getGroundWetness()` existe y MR la usa para la resistencia a la rodadura. Grabarla permitiría separar
el historial en seco y mojado.

### Modelo entrenado

Sin planes mientras haya tan pocos datos: a 8 de diciembre de 2026 hay unas 11.200 muestras, casi todas
de una sola cosechadora, la MF 8570.

## 3. Descartado

| Idea                                             | Por qué                                                          |
| ------------------------------------------------ | ---------------------------------------------------------------- |
| Panel «IA Advisor» web, `campo_profiles.json`, `analyze_session.py` | Retirados el 2026-10-31 con el dashboard web  |
| Carpeta `Analysis/` con pandas y scikit-learn    | Nunca se creó; el análisis está en los `ec_*.py`, sin dependencias |
| `ballastWeight` (contrapesos)                    | Su efecto ya se ve en la [carga por eje](./CARGA_EJES_CALCULO.md) |
| `FieldUtil.getFieldAtWorldPosition()`            | No aparece en el SDK; se usa `g_farmlandManager:getFarmlandAtWorldPosition` |

---

**Última actualización:** 8 de diciembre de 2026
