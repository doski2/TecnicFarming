# Tracción Ruedas — Documentación Técnica

Telemetría por rueda en tiempo real: estado individual de cada una de las 4 ruedas del vehículo
(carga de tracción, deslizamiento
longitudinal y lateral, tipo de suelo y carga vertical). El panel web que lo mostraba se retiró el
2026-10-31; los datos siguen
llegando en `wheelTraction[]` y se usan en la GUI (patinaje) y en la grabación (`wheelSlipRL/RR`,
carga por eje).

---

## 1. Arquitectura del Pipeline

```text
```

| Archivo                                  | Rol                                                                                 |
| ---------------------------------------- | ----------------------------------------------------------------------------------- |
| `SHTelemetry/SHTelemetry_Extensions.lua` | Captura datos de rueda desde el SDK de FS25 y los campos `mrLast*` de MoreRealistic |
| `Scripts/telemetry_source.py`            | Recibe el JSON por la pipe, lo normaliza (`Normalizer._wheel`) y graba las sesiones |
| `Scripts/efficiency_core.py`             | `slip_percent`: definición única del patinaje de ruedas motrices (D5)               |

---

## 2. Datos Capturados por Rueda

### 2.1 Posiciones

Las 4 ruedas se mapean por orden de índice en `spec_wheels.wheels`:

| Índice | Posición         | Clave JSON         |
| ------ | ---------------- | ------------------ |
| 1      | FL (Front Left)  | `wheelTraction[0]` |
| 2      | FR (Front Right) | `wheelTraction[1]` |
| 3      | RL (Rear Left)   | `wheelTraction[2]` |
| 4      | RR (Rear Right)  | `wheelTraction[3]` |

### 2.2 Campos por rueda

| Campo           | Tipo        | Fuente                                            | Descripción                                                                  |
| --------------- | ----------- | ------------------------------------------------- | ---------------------------------------------------------------------------- |
| `motorized`     | bool        | MR `mrIsDriven` / diferenciales                   | Si la rueda recibe tracción del motor                                        |
| `torquePercent` | float 0–100 | `motorLoad` × ratio de carga                      | % de carga del motor redistribuida por peso real                             |
| `slip`          | float       | SDK vanilla (0 en FS25)                           | Deslizamiento base (reemplazado por `longSlip` con MR)                       |
| `speedMs`       | float       | `rotSpeed × radius`                               | Velocidad periférica de la rueda [m/s]                                       |
| `contact`       | bool        | `hasGroundContact`                                | Si la rueda toca el suelo                                                    |
| `tireLoadKN`    | float       | MR `mrLastTireLoadS` (fallback: `mrLastTireLoad`) | Carga vertical suavizada sobre la rueda [kN]                                 |
| `longSlip`      | float 0–1   | MR `mrLastLongSlip`                               | Deslizamiento longitudinal (tracción/frenada)                                |
| `latSlip`       | float 0–1   | MR `mrLastLatSlip`                                | Deslizamiento lateral (derrape en curva)                                     |
| `groundType`    | string      | MR `mrLastGroundType`                             | Tipo de suelo: `ROAD`, `HARD`, `SOFT`, `FIELD`                               |
| `rrFx`          | float       | MR `mrLastRrFx`                                   | Factor de resistencia a la rodadura (suavizado internamente por MR: 0.9/0.1) |
| `pressureFx`    | float       | MR `mrLastPressureFx`                             | Factor de presión del neumático (desde MR 0.26.03.25)                        |

---

## 3. Lógica de Captura en Lua (5 pasos)

### Paso 1 — Detección de ruedas motorizadas

**Prioridad:** `ph.mrIsDriven` (MR) > índices de diferencial FS25 > `driveMode` > fallback 4WD.

MR reorganiza los diferenciales de forma diferente al SDK base, por lo que `mrIsDriven` es la fuente
más fiable. Si no está disponible (sin MR), se recorre `spec_motorized.differentials` usando
`diffIndex1IsWheel` / `diffIndex2IsWheel`.

### Paso 2 — Señal global de torque del motor

Se calcula `motorTorquePct` (0–100) como señal de referencia:

- Con MR activo: `motorAppliedTorque × RPM / peakMotorPower`
- Sin MR: `spec_motorized.actualLoadPercentage`
- Fallback extra en reversa: `lastAcceleratorPedal`

> **Nota técnica:** `wheel.physics.torque` existe en el SDK pero siempre vale `0.0`, no `nil`. No es
> usable como fuente de torque individual.

### Paso 3 — Captura por rueda

Para cada rueda `i <= 4`:

1. `isMotorized` desde MR o diferenciales (ver Paso 1)
2. `speedMs = rotSpeed × radius`
3. `contact = hasGroundContact`
4. `torquePercent = motorTorquePct` (base, se redistribuye en Paso 5)
5. Campos MR si disponibles: `tireLoadKN`, `longSlip`, `latSlip`, `groundType`, `rrFx`, `pressureFx`
6. Fallback de `groundType` sin MR: estimación por `densityType` y `groundDepth`

### Paso 4 — Tipo de tracción (driveType)

Detecta `4WD`, `FWD`, `RWD` o `2WD` para el badge del panel.

- Con MR: compara `mrIsDriven` de ruedas delanteras (i≤2) vs traseras (i≥3)
- Sin MR: compara índices de diferencial resueltos en Paso 1

### Paso 5 — Redistribución de torque por carga (solo con MR)

Como MR no expone torque individual por rueda, se aproxima redistribuyendo `motorTorquePct`
proporcionalmente al `tireLoadKN` de cada rueda:

```text
```

**Efecto práctico:** con un apero en tiro, las ruedas RR/RL tienen más carga → muestran más TRQ que
FL/FR. Esto refleja la transferencia de carga real que ocurre en campo. Si MR no está activo (sin
`tireLoadKN`), todas las ruedas muestran el mismo `motorTorquePct`.

> **Fuente de carga:** se usa `mrLastTireLoadS` (suavizado exponencial 0.99/0.01, ~1.5 s de
> convergencia) en lugar del raw `mrLastTireLoad`. Las barras TRQ son así más estables al transitar
> entre terrenos. Fallback automático a `mrLastTireLoad` para versiones de MR anteriores a
> 0.26.04.02.

---

## 4. Detección de Tipo de Suelo

La detección usa las constantes de MR directamente (`WheelsUtil.GROUND_*`) en lugar de números
hardcodeados, igual que el propio código de MR en `RealisticUtils.lua`:

```lua
```

`mrLastGroundType` se actualiza con lazy-update (`mrFrictionNeedUpdate`) solo cuando el vehículo se
mueve a más de 0.2 km/h.

**Fallback sin MR:**

- `densityType != NONE` → `FIELD`
- `groundDepth >= 0.8` → `SOFT`
- `groundDepth >= 0.1` → `HARD`
- `groundDepth < 0.1` → `ROAD`

---

> **Nota (MR ≥ 0.26.04.02):** Las ruedas motrices tienen un factor de resistencia a la rodadura un
> 10% menor en seco y 25% menor en mojado respecto a las libres (rueda motriz es más fácil de
> arrastrar en terreno blando húmedo). Esto afecta al valor `rrFx` que recibimos: en mojado las
> ruedas motrices mostrarán un `rrFx` aproximadamente 0.75× el de las libres.

## 5. Zonas de Referencia para Conducción

### TRQ (Carga del motor)

Mismos umbrales que `efficiency_core.py` (`LOAD_OPT_LO/HI`, `LOAD_WARN`, `LOAD_CRIT`; D14, unificado el
2026-11-20). Con MoreRealistic el consumo es casi lineal con la carga: no hay un «punto dulce» de consumo, así que la
zona óptima es un margen de aprovechamiento y protección del motor, no de ahorro.

| Zona       | %          | Significado                                               |
| ---------- | ---------- | --------------------------------------------------------- |
| Ligera     | < 20%      | Motor muy sobrado para el trabajo (puntúa 0 en carga)     |
| Baja       | 20–65%     | Se puede ir más rápido o con una marcha más larga         |
| **Óptima** | **65–85%** | **Motor bien aprovechado sin forzarlo (puntúa 100)**      |
| Alta       | 85–92%     | Aceptable; la puntuación baja                             |
| Aviso      | 92–100%    | Reducir velocidad (`LOAD_WARN`)                           |
| Sobrecarga | > 100%     | Solo posible con MR; cuenta como sobrecarga (`LOAD_CRIT`) |

### SLP (Deslizamiento longitudinal)

| Zona            | %         | Significado                                            |
| --------------- | --------- | ------------------------------------------------------ |
| Normal en campo | 5–15%     | Tracción eficiente                                     |
| Alerta          | 15–25%    | Ruleslip moderado                                      |
| **Peligro**     | **> 25%** | **Rueda patinando, daño al suelo y pérdida de avance** |

### LAT (Deslizamiento lateral)

| Zona            | %         | Significado                                  |
| --------------- | --------- | -------------------------------------------- |
| Normal en curva | < 15%     | Dirección respondiendo                       |
| Alerta          | 15–30%    | Derrape significativo                        |
| **Peligro**     | **> 30%** | **Riesgo de vuelco lateral o daño al suelo** |

### kN (Carga vertical)

- Tractor estándar 4WD: ~20–25 kN por rueda en vacío
- Con apero en tiro: traseras pueden superar 35–40 kN
- Asimetría FL↔FR o RL↔RR > 20%: terreno inclinado o apero mal centrado

---

## 6. Dependencia de MoreRealistic

| Dato            | Sin MR                     | Con MR                                           |
| --------------- | -------------------------- | ------------------------------------------------ |
| `motorized`     | Índices de diferencial     | `mrIsDriven` (fiable)                            |
| `torquePercent` | `motorLoad` igual en todas | `motorLoad` redistribuido por `tireLoadKN`       |
| `longSlip`      | `0` (SDK no lo expone)     | `mrLastLongSlip`                                 |
| `latSlip`       | No disponible              | `mrLastLatSlip`                                  |
| `groundType`    | Estimado por `groundDepth` | `mrLastGroundType` exacto                        |
| `tireLoadKN`    | No disponible              | `mrLastTireLoadS` (fallback `mrLastTireLoad`)    |
| `rrFx`          | No disponible              | `mrLastRrFx` (suavizado por MR desde 0.26.04.02) |
| `pressureFx`    | No disponible              | `mrLastPressureFx` (desde MR 0.26.03.25)         |

---

## 7. Archivos Modificados en Esta Implementación

| Archivo                                  | Cambios                                                                                                                                                           |
| ---------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `SHTelemetry/SHTelemetry_Extensions.lua` | Nueva función `captureWheelData` con 5 pasos; campos `rrFx`, `pressureFx` añadidos                                                                                |
| `Scripts/telemetry_source.py`            | `Normalizer._wheel`: `rrFx`, `pressureFx`, `longSlip`, `longSlipSigned`, `latSlip`, `groundType`, `tireLoadKN` (antes en el backend Node, retirado el 2026-11-20) |
