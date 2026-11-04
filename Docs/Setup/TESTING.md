# 🧪 Guía de tests — TecnicFarming

Suite automatizada para validar el backend, la lógica de eficiencia, la fuente local de telemetría y
el análisis de sesiones tras cambios en
los mods (MoreRealistic, SHTelemetry) o en el código.

---

## Ejecución rápida

Desde la raíz del proyecto:

```bat
```

Requisitos: Node.js 21+ y Python 3.10+.

---

## Suites incluidas

| #   | Suite            | Comando                                   | Tests | Qué valida                                                                                                                                  |
| --- | ---------------- | ----------------------------------------- | ----- | ------------------------------------------------------------------------------------------------------------------------------------------- |
| 1   | Backend          | `cd Dashboard/backend && npm test`        | 37    | `TelemetryService`: parseo, EMA, chunks, tracción, JSONL, campo detectado, grabación de trabajo y transporte                                |
| 2   | Eficiencia       | `python Scripts/test_efficiency_core.py`  | 117   | `efficiency_core.py`: puntuaciones, velocidad y pedal recomendados, pendiente y peso, reglas de MR, transporte, historial, partida guardada |
| 3   | Fuente local     | `python Scripts/test_telemetry_source.py` | 26    | `telemetry_source.py`: servidor de la Named Pipe (cliente real), normalización y grabador JSONL                                             |

Total: **180 tests**. Cada comando se puede ejecutar por separado.

---

## Archivos de tests

```text
```

Los tests de Python y del backend usan carpetas temporales y no tocan `Data/sessions`, salvo los de
grabación del backend, que crean y
borran archivos con vehículos de prueba (`MF_8570`).

---

## Simulador sin juego (`mock_telemetry_provider.js`)

Para probar **sin abrir FS25**: `start_with_mock.bat` (arranca el backend, el simulador y la GUI
conectada al backend). A mano:

1. `cd Dashboard\backend` y `npm start`.
2. En otra terminal, desde la raíz: `node Tests\mock_telemetry_provider.js` (se conecta a la pipe

   como cliente, igual que FS25 con SHTelemetry,
   y envía JSON a ~10 Hz).

3. `python Scripts\efficiency_gui.py --source http`.

> Solo un proceso puede escuchar en la pipe. Cierra el simulador antes de usar FS25 real. El
> simulador se marca como `mock`: la GUI lo
> muestra como «Simulado» y no graba sus datos.

---

## Cuándo ejecutar los tests

- Tras modificar `telemetry.js`, `telemetry_source.py` o `efficiency_core.py`.
- Tras actualizar SHTelemetry o MoreRealistic_FS25 (las reglas de MR que usa la GUI están

  verificadas en `efficiency_core.py`; si MR cambia
  esos archivos, revisa `Docs/Development/ANALISIS_Y_MEJORAS.md` §9).

- Antes de commit en parseo de datos o grabación.

---

## Solución de problemas

| Error                       | Causa probable                                  | Solución                                                          |
| --------------------------- | ----------------------------------------------- | ----------------------------------------------------------------- |
| `npm: command not found`    | Node.js no instalado                            | Instalar Node.js 21+                                              |
| `python: command not found` | Python no en PATH                               | Instalar Python 3.10+ o usar `py Scripts\test_efficiency_core.py` |
| Tests de la pipe fallan     | Otro programa tiene `\\.\pipe\SHTelemetryTest…` | Los tests usan un nombre único; cierra procesos Python colgados   |

---

**Última actualización:** 31 de octubre de 2026
