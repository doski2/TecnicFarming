# 🧪 Guía de tests — TecnicFarming

Suite automatizada para validar la lógica de eficiencia (incluidos los modos cosecha y siembra), la
fuente local de telemetría y la grabación tras cambios en los mods (MoreRealistic, SHTelemetry) o en
el código.

---

## Ejecución rápida

Desde la raíz del proyecto:

```bat
run_tests.bat
```

Requisito: Python 3.10+.

---

## Suites incluidas

| #   | Suite        | Comando                                   | Tests | Qué valida                                                                                                                                                            |
| --- | ------------ | ----------------------------------------- | ----- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1   | Eficiencia   | `python Scripts/test_efficiency_core.py`  | 149   | `efficiency_core.py`: puntuaciones, velocidad y pedal, pendiente y peso, reglas de MR, transporte, historial, partida guardada, cosecha, siembra, patinaje único (D5) |
| 2   | Fuente local | `python Scripts/test_telemetry_source.py` | 46    | `telemetry_source.py`: servidor de la Named Pipe (cliente real), normalización sin alias (D7), grabador JSONL y log de validación                                     |

Total: **195 tests** (2026-11-20). Cada comando se puede ejecutar por separado.

Los tests usan carpetas temporales y no tocan `Data/sessions` ni `Data/efficiency_config.json`.

El Lua no tiene tests automáticos dentro del juego. Se comprueba la sintaxis con `luac -p` y, para
lógica nueva, con objetos simulados en Lua puro (por ejemplo, `computeSowingData`). Lo que dependa
del juego queda en la lista «PRÓXIMA SESIÓN DE JUEGO» de `pendiente.txt`.

---

## Simulador sin juego (`Scripts/mock_telemetry.py`)

Para probar **sin abrir FS25**: `start_with_mock.bat [escenario]` abre la GUI y el simulador. A mano:

1. `python Scripts\efficiency_gui.py`
2. En otra terminal: `python Scripts\mock_telemetry.py --escenario siembra`

Escenarios: `ciclo` (por defecto; cambia cada 2 min), `siembra`, `trabajo`, `cosecha` y
`transporte`. El simulador se conecta a la pipe como cliente, igual que el mod, y envía JSON a 10 Hz.
Sus muestras van marcadas como `mock`: la GUI las muestra como «Simulado», no las graba y no guarda
anchos de herramienta en la configuración.

> Solo puede haber un servidor de la pipe (la GUI). Cierra el simulador antes de jugar.

---

## Cuándo ejecutar los tests

- Tras modificar `telemetry_source.py` o `efficiency_core.py`.
- Tras actualizar SHTelemetry o MoreRealistic_FS25 (las reglas de MR que usa la GUI están
  verificadas en `efficiency_core.py`; si MR cambia esos archivos, revisa
  `Docs/Development/ANALISIS_Y_MEJORAS.md` §9).
- Antes de cada commit que toque el parseo de datos o la grabación.

---

## Solución de problemas

| Error                       | Causa probable                                  | Solución                                                          |
| --------------------------- | ----------------------------------------------- | ----------------------------------------------------------------- |
| `python: command not found` | Python no está en el PATH                       | Instalar Python 3.10+ o usar `py Scripts\test_efficiency_core.py` |
| Tests de la pipe fallan     | Otro programa tiene `\\.\pipe\SHTelemetryTest…` | Los tests usan un nombre único; cierra procesos Python colgados   |

---

**Última actualización:** 20 de noviembre de 2026
