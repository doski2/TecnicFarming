# Guía de Datos de Telemetría — TecnicFarming FS25

> Referencia de todos los campos grabados en los archivos `.jsonl` de sesión.
> Origen de datos: **SHTelemetry mod (Lua)** → **GUI de escritorio** (`Scripts/telemetry_source.py`)
> → `Data/sessions/` (el backend Node, que grababa lo mismo, se retiró el 2026-11-20)

---

## ¿Cómo se genera cada archivo?

La GUI graba **1 muestra por segundo**:

- **Trabajo en campo:** implemento bajado, tipo de trabajo reconocido y el vehículo en
  movimiento (empieza a grabar a ≥ 0,5 km/h y no para hasta bajar de 0,2 km/h, para que una máquina casi
  parada no corte la grabación). Va a `campo_N/` (campo detectado por
  el mod) o a `sin_campo/`.

- **Transporte:** sin trabajar y a 3 km/h o más (también con el apero subido). `workType` =

  `TRANSPORT`, siempre en `sin_campo/`.

La ruta del archivo es (la fecha es UTC):

```text
Data/sessions/<campo_N|sin_campo>/<AAAA-MM-DD>_<vehículo>_<workType>.jsonl
```

Cada línea del archivo es un objeto JSON independiente (formato JSONL). La GUI las agrega por
velocidad
(`load_history`, en `Scripts/ec_historial.py`) para calcular la velocidad y el pedal recomendados.

---

## Campos del archivo JSONL

### Identificación y contexto

| Campo           | Tipo   | Ejemplo                        | Descripción                                                  |
| --------------- | ------ | ------------------------------ | ------------------------------------------------------------ |
| `ts`            | entero | `1775928392`                   | Timestamp Unix en segundos (hora del PC, no del juego)  |
| `campo`         | entero | `13`                           | Número de campo detectado por el mod (o `null` si no hay)    |
| `tractorId`     | string | `"MR Massey Ferguson MF 8570"` | Nombre completo del vehículo activo (vehicle:getFullName())  |
| `workType`      | string | `"HARVESTER"`                  | Tipo de trabajo detectado según las specs del implemento     |
| `implementName` | string | `"MR Capello Diamant 8"`       | Implemento principal (con varios, el de trabajo prioritario) |
| `cropType`      | string | `"CANOLA"`                     | Cultivo: el cosechado o, en siembra, la semilla elegida      |

#### Valores posibles de `workType`

| Valor        | Significa                               |
| ------------ | --------------------------------------- |
| `HARVESTER`  | Cosechadora o cabezal cosechador        |
| `SOWER`      | Sembradora / sembradora de precisión    |
| `SPRAYER`    | Pulverizador, abonadora o esparcidor    |
| `FERTILIZER` | Previsto, pero el mod no lo envía: las abonadoras llegan como `SPRAYER` |
| `PLOW`       | Arado                                   |
| `CULTIVATOR` | Cultivador, subsolador, discos, trituradora, rodillo, escardadora, recogepiedras |
| `MOWER`      | Segadora / rastrilladora / henificadora |
| `BALER`      | Empacadora                              |
| `TRANSPORT`  | Desplazamiento sin trabajar             |
| `FIELDWORK`  | Trabajo de campo genérico               |
| `UNKNOWN`    | No detectado (no se graba como trabajo) |

---

### Motor y transmisión

| Campo              | Unidad    | Ejemplo    | Descripción                                                                                                                |
| ------------------ | --------- | ---------- | -------------------------------------------------------------------------------------------------------------------------- |
| `rpm`              | RPM       | `2200`     | Régimen real del motor en ese instante                                                                                     |
| `torque`           | Nm        | `490.1`    | Par motor aplicado en ese instante (kN·m × 1000)                                                                           |
| `motorLoad`        | % (0-125) | `63.7`     | Carga del motor. **100 % = potencia disponible** (con MR; ver `mrPowerRatio`). MR permite picos >100 %.                                                |
| `accelerator`      | % (0-100) | `24.9`     | Posición del pedal de acelerador. En cosechadoras controla la velocidad de avance mientras el motor corre a RPM constante. |
| `fuelUsage`        | L/h       | `34.0`     | Consumo instantáneo. Con MR activo usa el valor suavizado (filtro 0,99/0,01).                                              |
| `gear`             | string    | `"D"`      | Marcha activa: nombre de la marcha actual según el vehículo.                                                               |
| `transmissionType` | string    | `"manual"` | Tipo de transmisión: `hydrostatic` (MR), `cvt`, `automatic` o `manual` (desde el 3/12/2026).                                                              |

`mrPowerRatio` solo se graba si es menor que 1: es la parte de la potencia que deja MR con la máquina sin
encender (0,8 en la MF 8570 sin trillar). Desde el 3/12/2026 `motorLoad` se mide sobre esa potencia; antes, en
transporte, esa máquina nunca pasaba del 80 %.

#### Cómo interpretar `motorLoad`

Umbrales de `Scripts/ec_base.py`:

```text
   < 65 %    Carga baja: se puede ir más rápido
 65 - 85 %   Zona óptima
 85 - 92 %   Alta, aceptable
 92 - 100 %  Aviso: reducir velocidad
   > 100 %   Sobrecarga
```

Con MR la zona óptima aprovecha y protege el motor; no ahorra por sí misma (el consumo es casi lineal con la carga).

---

### Movimiento y posición

| Campo   | Unidad | Ejemplo | Descripción                                                                                    |
| ------- | ------ | ------- | ---------------------------------------------------------------------------------------------- |
| `speed` | km/h   | `3.56`  | Velocidad absoluta de avance (siempre ≥ 0, sin signo de dirección)                             |
| `pitch` | grados | `-6.5`  | Inclinación longitudinal. **Negativo = bajando cuesta adelante. Positivo = subiendo.**         |
| `roll`  | grados | `1.2`   | Inclinación lateral. **Positivo = lado derecho más alto. Negativo = lado izquierdo más alto.** |

#### Velocidades de referencia por tipo de trabajo

`SPEED_PROFILES` de `Scripts/ec_base.py`, en km/h. Son orientativas: mandan el límite del juego y tu historial, y
algunas herramientas tienen valores propios (`IMPLEMENT_HINTS`).

| `workType`   | Mínima | Recomendada | Máxima |
| ------------ | ------ | ----------- | ------ |
| `HARVESTER`  | 3      | 4 - 8       | 12     |
| `SOWER`      | 6      | 9 - 14      | 18     |
| `CULTIVATOR` | 7      | 10 - 15     | 18     |
| `PLOW`       | 6      | 8 - 12      | 14     |
| `MOWER`      | 8      | 11 - 16     | 20     |
| `BALER`      | 5      | 7 - 10      | 12     |
| `SPRAYER`    | 8      | 10 - 16     | 20     |
| `FIELDWORK`  | 5      | 8 - 14      | 18     |
| `TRANSPORT`  | 10     | 20 - 45     | 50     |

---

### Deslizamiento de ruedas (Wheel Slip)

| Campo         | Unidad | Ejemplo | Descripción                                                                                  |
| ------------- | ------ | ------- | -------------------------------------------------------------------------------------------- |
| `wheelSlipRL` | %      | `1.6`   | Deslizamiento longitudinal de la rueda trasera izquierda (Rear-Left). Dato de MoreRealistic. |
| `wheelSlipRR` | %      | `1.2`   | Deslizamiento longitudinal de la rueda trasera derecha (Rear-Right).                         |

Calculado desde `mrLastLongSlip` de MR_WheelPhysics × 100 y acotado a 0–100. Solo ruedas 3 y 4
(traseras).

| Campo  | Unidad | Ejemplo | Descripción                                                                                                                                                                                                                                                                                              |
| ------ | ------ | ------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `slip` | %      | `7.2`   | Patinaje de las ruedas motrices con la definición única `efficiency_core.slip_percent` (D5): el de MR (`mrAvgDrivenWheelsSlip`) o, si no llega, la media de las traseras; 0 por debajo de 1 km/h. Desde el 2026-11-20; el historial lo usa y, en muestras anteriores, cae a la media de `wheelSlipRL/RR` |

#### Cómo interpretar el slip

Umbrales de `Scripts/ec_base.py`:

```text
   ≤ 12 %   Correcto
 12 - 15 %  Alto: baja la puntuación
 15 - 25 %  Aviso: reducir velocidad o profundidad
   > 25 %   Crítico: se pierde tracción
```

---

### Masas y distribución de carga en ejes

Estos campos los calcula el grabador (`SessionRecorder.build_sample`) a partir de los datos de carga de neumáticos de MoreRealistic
(`mrLastTireLoadS` de cada rueda, en kN).

| Campo            | Unidad    | Ejemplo  | Descripción                                                                                                                                                                                                                                                |
| ---------------- | --------- | -------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `totalMassT`     | toneladas | `16.01`  | **Peso aparente** = suma de las fuerzas normales de las 4 ruedas ÷ 9,81. **No es la masa real del vehículo.** Es la fuerza que los neumáticos ejercen sobre el terreno en ese instante. Varía con la pendiente y con la dinámica de movimiento (ver nota). |
| `frontAxleLoad`  | kN        | `115.25` | Fuerza normal sobre el eje delantero (FL + FR). Cuanto más en cuesta abajo, mayor es este valor.                                                                                                                                                           |
| `frontAxleRatio` | 0-1       | `0.734`  | Fracción del peso total sobre el eje delantero. **Este indicador es fiable incluso en pendiente** porque la distribución relativa entre ejes sí refleja la posición del CG. 0.5 = equilibrado.                                                             |

> **⚠️ Nota sobre `totalMassT` y la pendiente**
>
> `mrLastTireLoadS` mide la fuerza **normal al terreno** en cada rueda. En una pendiente de ángulo
> θ:
>
> - Fuerza normal total ≈ m×g×cos(θ) (estática)
> - El grabador divide por 9,81: `totalMassT` ≈ m×cos(θ)
>
> En pendientes suaves (0-10°) el efecto es pequeño (cos(7°) = 0,993), pero los efectos dinámicos de
> aceleración/frenada y la transferencia de carga longitudinal pueden amplificar la diferencia
> respecto a la masa real. **Usar `totalMassT` como referencia de la carga sobre el suelo en ese
> instante, no como la masa absoluta del conjunto.**

La tabla para interpretar `frontAxleRatio` y los límites de estos datos están en
[CARGA_EJES_CALCULO.md](./Development/CARGA_EJES_CALCULO.md).

**Ejemplo del dataset** — Cosechadora MF 8570, Campo 13 (pendiente pronunciada):
El `totalMassT` varía de **18,36 t** a **15,09 t** a lo largo de 76 segundos mientras el `pitch`
pasa de **-6,4°** a **-1,9°**. El terreno se está **nivelando** (menos cuesta abajo) y la
transferencia de carga dinámica al eje delantero disminuye, por eso baja también `frontAxleRatio` de
**0,881** a **0,690**. La variación de `totalMassT` refleja principalmente los cambios en la
pendiente y la dinámica del terreno, **no** una variación de masa real del vehículo.

---

## Validación de datos — sesión del 11/04/2026 (MF 8570, Campo 13)

| Indicador                  | Valor observado                 | ¿Correcto? | Nota                                                                                                                                                                                                                              |
| -------------------------- | ------------------------------- | ---------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| RPM constante 2200         | 2200 RPM                        | ✅          | RPM nominal de cosechadora. El motor de la MF 8570 corre a régimen fijo durante la cosecha.                                                                                                                                       |
| Acelerador 22-25%          | 22.9 - 24.9%                    | ✅          | En una cosechadora hidrostática, el pedal controla la velocidad de avance, no el régimen del motor. 25% → ~3.5 km/h de avance.                                                                                                     |
| Velocidad 3-3.7 km/h       | Normal                          | ✅          | Velocidad típica cosechando maíz con cabezal Capello Diamant 8.                                                                                                                                                                   |
| Consumo 23-35 L/h          | Creciente                       | ✅          | Sube a medida que sube la carga del motor. Normal al aumentar el acelerador.                                                                                                                                                      |
| Carga motor 38-75%         | Variable                        | ✅          | Oscila por cambios de terreno (pitch varía de -1.9° a -7.7°).                                                                                                                                          |
| totalMassT 18.36 → 15.09 t | Varía con el terreno            | ✅          | **No es masa real.** Es el peso dinámico sobre el suelo. Disminuye porque el campo se nivela (pitch va de -6,4° a -1,9°): menos pendiente = menos transferencia de carga al eje delantero y menor fuerza normal total registrada. |
| frontAxleRatio 0.88 → 0.69 | Decrece al nivelarse el terreno | ✅          | En cuesta abajo el peso se transfiere al eje delantero (frontAxleRatio sube). Al nivelarse el campo, el reparto se equilibra y el ratio baja. Indicador fiable de distribución de CG.                                             |
| Slip 0-4.5%                | Picos puntuales                 | ✅          | Terreno de campo (FIELD). El pico de 4.5% en ts=1775928451 es momentáneo (RL=0.5, RR=4.5) — bache o zona blanda.                                                                                                                  |
| Pitch -1.9° a -7.7°        | Negativo = cuesta abajo         | ✅          | El campo 13 tiene una pendiente pronunciada.                                                                                     |
| transmissionType "manual"  | —                               | ✅          | Corregido el 3/12/2026: el MF 8570 es hidrostático en MR (`mrTransmission isHydrostatic`); el Lua lo manda como `hydrostatic`.                                                                                                        |

---

## Flujo completo de los datos

```text
FS25 + MoreRealistic
  └─ SHTelemetry.lua + SHTelemetry_Extensions.lua (~30 Hz; contexto a 2 Hz)
       └─ Named Pipe \\.\pipe\SHTelemetry (una línea JSON por muestra)
            └─ GUI: telemetry_source.py (Normalizer)
                 ├─ efficiency_gui.py: pantalla en vivo
                 ├─ SessionRecorder: Data/sessions/*.jsonl (1/s) → historial
                 └─ ValidationLog: Data/logs/validacion_*.log
```

---

## Campos de contexto añadidos (2026-10-31)

Los envía `SHTelemetry_Extensions.lua` (`captureContextData`) y `SHTelemetry.lua` (`speedLimit`).
Todos van con `pcall`: si el juego no
los ofrece llegan a 0.

| Campo               | Unidad | Qué es                                                                                                                          |
| ------------------- | ------ | ------------------------------------------------------------------------------------------------------------------------------- |
| `speedLimit`        | km/h   | Límite efectivo de velocidad (vehículo + herramientas; con MR también el recorte de cosechadoras). 0 = sin límite               |
| `fieldId`           | —      | Número de campo bajo el vehículo (`farmland.field:getId()`); 0 si no hay campo                                                  |
| `farmlandId`        | —      | Parcela bajo el vehículo                                                                                                        |
| `workWidth`         | m      | Ancho de trabajo de las herramientas enganchadas (marcas de IA y áreas de trabajo)                                              |
| `fuelPricePerLiter` | €/L    | Precio del gasoil que cobra el juego                                                                                            |
| `fuelUsageSetting`  | 1-3    | Ajuste de consumo de la partida (en MR: 1 = ×0,5, 2 = real, 3 = ×2,5)                                                           |
| `cargoMassT`        | t      | Masa transportada (todo lo que no es combustible, en el vehículo y sus remolques)                                               |
| `cargoPct`          | %      | Ocupación de la capacidad de carga                                                                                              |
| `cargoLiters`       | L      | Litros transportados                                                                                                            |
| `cargoCapacityL`    | L      | Capacidad de carga total                                                                                                        |
| `tankMassT`         | t      | Grano en el depósito de la propia cosechadora (N19; no cuenta en `cargo*`). 0 si no es cosechadora (2026-11-07)                 |
| `tankPct`           | %      | Ocupación del depósito de la cosechadora                                                                                        |
| `tankLiters`        | L      | Litros de grano en el depósito de la cosechadora                                                                                |
| `tankCapacityL`     | L      | Capacidad del depósito (> 0 solo en cosechadoras; la GUI activa el modo cosechadora con esto)                                   |
| `isThreshing`       | bool   | Solo cosechadoras: `getIsTurnedOn()` (trillando). `false` con el cabezal bajado = no es trabajo. Verificado en FS25 el 2026-11-07 |
| `hasFuel`           | bool   | `false` si el vehículo no tiene depósito de diésel (eléctricos, mods); la GUI no avisa de combustible (2026-11-05)              |

Desde el 2026-11-05 `captureContextData` se recalcula como mucho cada 500 ms (caché en `SHTelemetry.Context.contextCache`,
se invalida al cambiar de vehículo): `fieldId`, `workWidth`, `cargo*` y `fuelPricePerLiter` pueden llegar con hasta 0,5 s de
retraso. Campos retirados del mod ese día porque nadie los leía: `targetRpm` y `vehicleOperatingTimeText`
(`vehicleOperatingTime`, en ms, se mantiene).

Las muestras `.jsonl` incluyen además `cargoMassT`, `cargoPct` y `speedLimit`. «Cargado» = ≥ 10 % de
la capacidad o ≥ 1 t. Las de cosechadora añaden `tankMassT` y `workWidth`.

## Campos de la sembradora (modo siembra, 2026-11-20)

Los envía `SHTelemetry_Extensions.lua` (`computeSowingData`, dentro de la caché de 500 ms). Sin
sembradora valen 0 o `""`. Todo sale de `SowingMachine.lua` del SDK. **Pendiente de verificar en
FS25.**

| Campo               | Unidad | Qué es                                                                                                                                          |
| ------------------- | ------ | ----------------------------------------------------------------------------------------------------------------------------------------------- |
| `seedLiters`        | L      | Semilla en la tolva de la sembradora más las fuentes con semilla (`spec.fillTypeSources`, p. ej. una tolva delantera)                           |
| `seedCapacityL`     | L      | Capacidad de esas tolvas (> 0 activa el modo siembra en la GUI)                                                                                 |
| `seedPct`           | %      | Ocupación                                                                                                                                       |
| `seedFruitType`     | —      | Cultivo elegido en la sembradora (`WHEAT`…); el grabador lo usa como `cropType`                                                                 |
| `seedRateLHa`       | L/ha   | Dosis nominal: `seedUsagePerSqm × 10000 × seedUsageScale × (1 + daño × DAMAGED_USAGE_INCREASE)`. Con Precision Farming la real cambia por zonas |
| `seedPricePerLiter` | €/L    | Precio de la semilla en el juego                                                                                                                |
| `fertLiters`        | L      | Abono en el depósito de una sembradora-abonadora (`spec_fertilizingSowingMachine`); 0 si no lo es                                               |
| `fertCapacityL`     | L      | Capacidad del depósito de abono                                                                                                                 |
| `fertPct`           | %      | Ocupación del abono                                                                                                                             |
| `fertPricePerLiter` | €/L    | Precio del abono que lleva                                                                                                                      |
| `fieldAreaHa`       | ha     | Superficie del campo bajo el vehículo (`Field.areaHa`); también fuera del modo siembra                                                          |

Las muestras `.jsonl` de siembra (`*_SOWER.jsonl`) añaden `seedLiters`, `seedRateLHa`, `workWidth` y,
con abonadora, `fertLiters`. El histórico de siembra (`load_sowing_stats`) mide la dosis real con lo
que baja la tolva entre muestras consecutivas (las subidas son llenados) y la agrupa por campo,
cultivo y sembradora.

## Campos retirados

- `vehicleComponents` (2026-11-20): velocidades, posición y cuaternión de cada componente físico a
  30 Hz. Ni la GUI ni SimHub los usaban y eran la parte más pesada del JSON.
