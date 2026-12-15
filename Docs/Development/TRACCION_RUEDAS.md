# Tracción por rueda

Qué envía el mod en `wheelTraction[]` y cómo se calcula. La GUI usa el patinaje; el grabador guarda
`wheelSlipRL`, `wheelSlipRR`, `slip` y la carga por eje
([CARGA_EJES_CALCULO.md](./CARGA_EJES_CALCULO.md)). El resto llega en vivo, pero hoy no se muestra.

## 1. Recorrido del dato

```text
FS25 + MR → captureWheelData (Lua) → Named Pipe → Normalizer._wheel → GUI (slip_percent)
                                                                   └→ SessionRecorder (.jsonl)
```

| Archivo                                  | Papel                                                        |
| ---------------------------------------- | ------------------------------------------------------------ |
| `SHTelemetry/SHTelemetry_Extensions.lua` | `captureWheelData`: lee el SDK y los campos `mr*`            |
| `Scripts/telemetry_source.py`            | `Normalizer._wheel` (normaliza) y `SessionRecorder` (graba)  |
| `Scripts/ec_base.py`                     | `slip_percent`: definición única del patinaje (D5)           |

## 2. Campos por rueda

Se envían siempre 4 ruedas, en el orden de `spec_wheels.wheels`: FL, FR, RL, RR. **Ese orden se da
por supuesto** (fallo N3 de [ANALISIS_Y_MEJORAS.md](./ANALISIS_Y_MEJORAS.md)).

| Campo            | Con MoreRealistic                              | Sin MoreRealistic                                    |
| ---------------- | ---------------------------------------------- | ---------------------------------------------------- |
| `motorized`      | `mrIsDriven`                                   | Diferenciales → `driveMode` → las 4 ruedas           |
| `torquePercent`  | Carga del motor repartida por peso (estimado)  | La misma carga en todas las motrices                 |
| `slip`           | Siempre 0 (usar `longSlip`)                    | Siempre 0                                            |
| `speedMs`        | `mrLastWheelSpeed` (m/s, valor absoluto)       | `netInfo.xDriveSpeed × radius`                       |
| `contact`        | `hasGroundContact`                             | `hasGroundContact`                                   |
| `tireLoadKN`     | `mrLastTireLoadS` o `mrLastTireLoad`           | No llega                                             |
| `longSlip`       | `mrLastLongSlip` en valor absoluto (puede pasar de 1 con la rueda bloqueada) | No llega               |
| `longSlipSigned` | `mrLastLongSlip`: + tracción, − frenada        | No llega                                             |
| `latSlip`        | `mrLastLatSlip` en valor absoluto              | No llega                                             |
| `groundType`     | `mrLastGroundType`                             | Estimado con `densityType` y `groundDepth`           |
| `rrFx`           | `mrLastRrFx`: resistencia a la rodadura (MR la suaviza 0,9/0,1) | No llega                            |
| `pressureFx`     | `mrLastPressureFx` (desde MR 0.26.03.25)       | No llega                                             |

Fuera del array van `mrAvgDrivenWheelsSlip` (patinaje medio de las motrices, de MR), `wheelCount` y
`driveType` (`4WD`, `FWD`, `RWD` o `2WD`).

## 3. Cómo lo calcula el Lua

1. **Ruedas motrices sin MR:** `differentials` (`diffIndex1/2IsWheel`), después `driveMode` y, si no
   hay nada, las 4 primeras.
2. **Carga de referencia:** `motorTorquePct` es `motorLoad` acotado a 0–100; si hay par, se sustituye
   por `torqueNm / maxTorqueNm`.
3. **Lectura de cada rueda** (tabla anterior). `wheel.physics.torque` existe en el SDK pero siempre
   vale 0, y `physics.rotSpeed` es un parámetro de dirección, no el giro: no se usan.
4. **`driveType`:** ruedas 1–2 frente a 3 en adelante.
5. **Reparto por peso** (solo con MR y solo entre las motrices), acotado a 0–100:

   ```text
   torquePercent[rueda] = motorTorquePct × tireLoadKN[rueda] / media de tireLoadKN de las motrices
   ```

   Es un **reparto estimado**: ni MR ni el SDK dan el par de cada rueda.

### Tipo de suelo

Con MR se compara con las constantes del juego:

```lua
if     gt == WheelsUtil.GROUND_FIELD        then wt.groundType = "FIELD"
elseif gt == WheelsUtil.GROUND_SOFT_TERRAIN then wt.groundType = "SOFT"
elseif gt == WheelsUtil.GROUND_HARD_TERRAIN then wt.groundType = "HARD"
elseif gt == WheelsUtil.GROUND_ROAD         then wt.groundType = "ROAD"
end
```

Sin MR: `densityType ≠ 0` → `FIELD`; si no, `groundDepth` ≥ 0,8 → `SOFT`, ≥ 0,1 → `HARD` y menos →
`ROAD`.

> Desde MR 0.26.04.02 las ruedas motrices tienen menos resistencia a la rodadura que las libres
> (alrededor del 10 % menos en seco y del 25 % menos en mojado): es normal que su `rrFx` sea menor.

## 4. Zonas de referencia

### Carga del motor

Umbrales de `ec_base.py` (`LOAD_OPT_LO/HI`, `LOAD_WARN`, `LOAD_CRIT`). Con MR el consumo es casi lineal
con la carga: la zona óptima es aprovechamiento y protección del motor, no ahorro.

| Zona       | %          | Significado                                       |
| ---------- | ---------- | ------------------------------------------------- |
| Ligera     | < 20 %     | Motor muy sobrado                                 |
| Baja       | 20–65 %    | Se puede ir más rápido o con una marcha más larga |
| **Óptima** | **65–85 %** | **Motor bien aprovechado sin forzarlo**          |
| Alta       | 85–92 %    | Aceptable; la puntuación baja                     |
| Aviso      | 92–100 %   | Reducir velocidad                                 |
| Sobrecarga | > 100 %    | Solo posible con MR                               |

### Patinaje longitudinal

Umbrales de `ec_base.py` (`SLIP_OK`, `SLIP_WARN`, `SLIP_CRIT`):

| Zona        | %       | Significado                                       |
| ----------- | ------- | ------------------------------------------------- |
| Correcto    | ≤ 12 %  | Puntúa 100                                        |
| Alto        | 12–15 % | La puntuación baja, sin aviso                     |
| Aviso       | 15–25 % | Reducir velocidad o profundidad                   |
| **Crítico** | > 25 %  | Se pierde tracción: bajar velocidad o poner lastre |

### Patinaje lateral y carga vertical (orientativo, sin avisos en el código)

- **Lateral:** hasta 15 % es normal en curva; 15–30 %, derrape claro; más de 30 %, peligro.
- **Carga:** un tractor 4WD ronda 20–25 kN por rueda en vacío; con apero, las traseras pasan de
  35–40 kN. Más de un 20 % de diferencia entre izquierda y derecha indica pendiente lateral o un apero
  mal centrado.

---

**Última actualización:** 8 de diciembre de 2026
