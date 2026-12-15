# 🔌 Payload de telemetría

Contrato del objeto que consume la GUI: `Normalizer.payload()` (`Scripts/telemetry_source.py`). Es
la única implementación desde que se retiró el backend Node (2026-11-20, D13).

El payload usa **los nombres del mod** (sin alias desde el 2026-11-20, D7): `rpm`, `fuelUsage`,
`fuelLevel`, `gearName`… Ya no existen `engineSpeed`, `fuelUsagePerHour`, `fuelLiters`,
`currentGear`, `motorTorque` ni `isConnected`. Todo lo demás que envía el mod pasa tal cual. Los campos de contexto (campo, ancho,
precio, carga, tolva, sembradora…) están en [GUIA_DATOS_TELEMETRIA.md](../GUIA_DATOS_TELEMETRIA.md).

---

## Qué hace el Normalizer

- **Fusiona:** cada línea del mod actualiza solo lo que trae; un `null` (NaN/inf en el mod) no pisa
  el último valor válido.
- **No inventa valores:** si un dato no ha llegado nunca, no está en el payload (antes se rellenaban
  20 °C y 100 % de depósito). La GUI lo muestra como «—».
- **Bajarse del vehículo** (`isInVehicle: false`) pone a 0 RPM, velocidad, consumo, etc.
- **Conversiones:** `vehicleDamageAmount` (0-1) → `tractorDamage` (%); `totalMassT` suavizada (EMA
  α = 0,04); `wheelTraction` siempre con 4 ruedas.
- **Añade** `isRealData` (juego conectado) y `timestamp` (ms). `isRecording` y `sessionSamples` (estado
  del grabador) se ponen después, al entregar el payload a la GUI.

## Campos principales

| Campo                   | Tipo    | Descripción                                                            |
| ----------------------- | ------- | ---------------------------------------------------------------------- |
| `rpm`                   | number  | RPM del motor                                                          |
| `motorLoad`             | number  | Carga motor 0–125 % (con MR: potencia / potencia disponible, ver `mrPowerRatio`) |
| `mrPowerRatio`          | number  | Parte de la potencia pico que deja MR (1; 0,8 en la MF 8570 sin trillar) |
| `torqueNm`              | number  | Par motor (Nm)                                                         |
| `fuelUsage`             | number  | Consumo L/h (con MR, el suavizado `mrLastFuelUsageS`)                  |
| `fuelLevel`             | number  | Litros en el depósito                                                  |
| `fuelPercentage`        | number  | % depósito                                                             |
| `hasFuel`               | boolean | `false` en vehículos sin diésel (no se avisa de combustible)           |
| `motorTemperature`      | number  | °C                                                                     |
| `gearName`              | string  | Marcha                                                                 |
| `transmissionType`      | string  | `hydrostatic`, `cvt`, `automatic` o `manual`                           |
| `powerKW`               | number  | Potencia real del motor (kW)                                           |
| `totalMassT`            | number  | Masa del vehículo y sus aperos según el juego (t)                      |
| `speed`                 | number  | km/h (negativa marcha atrás)                                           |
| `accelerator`           | number  | Pedal 0–100 %                                                          |
| `pitch` / `roll`        | number  | Inclinación (°); `pitch` > 0 = subiendo                                |
| `workType` / `cropType` | string  | Trabajo y cultivo                                                      |
| `wheelTraction`         | array   | FL, FR, RL, RR                                                         |
| `mrAvgDrivenWheelsSlip` | number  | Patinaje medio de ruedas motrices de MR (0–1); solo si lo envía el mod |
| `isRealData`            | boolean | `true` si FS25 está conectado                                          |
| `isRecording`           | boolean | Se está grabando (trabajo o transporte)                                |
| `timestamp`             | number  | ms epoch                                                               |

### Patinaje (D5)

Hay **una** definición, `slip_percent(payload)` (en `ec_base.py`, a través de `efficiency_core`): `mrAvgDrivenWheelsSlip` × 100 si
llega; si no, la media de `|longSlip|` de las ruedas traseras × 100, acotada a 0–100; y 0 por debajo
de 1 km/h (N18). El grabador guarda ese mismo valor en el campo `slip` de cada muestra.

### `wheelTraction[]` (siempre 4 elementos)

| Campo            | Tipo    | Descripción                                                                            |
| ---------------- | ------- | -------------------------------------------------------------------------------------- |
| `position`       | string  | `FL`, `FR`, `RL`, `RR`                                                                 |
| `motorized`      | boolean | Rueda motriz                                                                           |
| `torquePercent`  | number  | % par repartido (estimado, no medido)                                                  |
| `slip`           | number  | Patinaje (el mod lo envía a 0; usar `longSlip`)                                        |
| `tireLoadKN`     | number? | Carga neumático (kN)                                                                   |
| `longSlip`       | number? | Slip longitudinal, valor absoluto (con la rueda bloqueada puede superar 1)             |
| `longSlipSigned` | number? | Mismo slip con signo: + tracción, − bloqueo de freno (solo en vivo, no va al `.jsonl`) |
| `latSlip`        | number? | Slip lateral                                                                           |
| `groundType`     | string? | Tipo de suelo                                                                          |
| `speedMs`        | number  | Velocidad de la rueda (m/s)                                                            |
| `contact`        | boolean | Toca el suelo                                                                          |
| `rrFx`           | number? | Resistencia a la rodadura (MR)                                                         |
| `pressureFx`     | number? | Factor de presión del neumático (MR)                                                   |

---

## Frecuencia

El mod escribe ~30 muestras por segundo en la pipe (los datos de contexto se recalculan a 2 Hz). La
GUI redibuja cada 250 ms y graba 1 muestra por segundo.

## Documentación relacionada

- [INSTALACION.md](./INSTALACION.md) — instalación
- [GUIA_DATOS_TELEMETRIA.md](../GUIA_DATOS_TELEMETRIA.md) — campos del mod y del `.jsonl`
- [SHTelemetry/README.md](../../SHTelemetry/README.md) — mod Lua y variables capturadas
- [TESTING.md](./TESTING.md) — tests y simulador sin juego
