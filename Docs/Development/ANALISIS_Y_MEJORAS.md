# Análisis del proyecto: pendientes y mejoras

Última revisión: **8 de diciembre de 2026** (`2738b52`, rama `trabajo-2026-11-20`).

**Este documento solo contiene lo que sigue abierto.** Lo cerrado está resumido al final y completo en
git: `git log -p -- Docs/Development/ANALISIS_Y_MEJORAS.md`. Se citan archivos y funciones, no líneas.
Los pasos concretos para probar en el juego están en `pendiente.txt`, en «PROXIMA SESION DE JUEGO».

Leyenda: 🔴 alta (datos incorrectos o pérdida de datos) · 🟠 media · 🟡 baja · **[confirmado]** = visto en
el código o con pruebas · **[a verificar]** = hace falta FS25.

---

## 1. Fallos abiertos

| ID   | Sev. | Estado        | Dónde | Problema y arreglo |
| ---- | ---- | ------------- | ----- | ------------------ |
| N21  | 🔴   | [confirmado]  | `fix_markdownlint.py` | **Borra el contenido de los bloques de código** de los `.md`. Así se perdieron los de `Docs/` el 2026-08-02 (`4d6728d`); los de `SHTelemetry/README.md`, vaciados el 2026-11-04 (`8275258`), siguen vacíos. No usarlo hasta arreglarlo o retirarlo. |
| N3   | 🟠   | [a verificar] | `captureWheelData` (Lua) | La posición de la rueda se asume por índice (1-4 = FL, FR, RL, RR). Con ruedas gemelas, 6 o más ruedas u otro orden, falla el patinaje por rueda y la carga por eje. **Arreglo:** usar la coordenada local del nodo de la rueda respecto a `rootNode`. |
| N23  | 🟡   | [confirmado]  | `ec_historial.py` (`_SESSION_DIR_RE`) | Solo reconoce `campo_1` a `campo_99`: las sesiones de un campo 100 o superior se graban, pero `load_history` no las lee. |
| N24  | 🟡   | [confirmado]  | `Normalizer.feed` | Con daño exactamente 1 (máquina rota), `tractorDamage` queda en 1 % en vez de 100 %, porque la conversión solo se aplica si el valor es menor que 1. |
| N4   | 🟡   | [mitigado]    | `SHTelemetry.lua` (pipe) | La escritura es síncrona y podría bloquear el juego si nadie lee. La GUI lee en un hilo propio y `vehicleComponents` se quitó; falta medirlo en el juego. |
| N20  | 🟡   | [a verificar] | `fuelPricePerLiter` | Llega 2,70 y el precio base es 1,50. El cociente es 1,8, quizá el multiplicador de la dificultad económica. El juego cobra con esa misma función (`getPricePerLiter`) en `FillTrigger.lua`, así que 2,70 puede ser correcto; contrastarlo al repostar. |
| B12m | 🟡   | [confirmado]  | `modDesc.xml` | `version` sigue en `1.0.0.0` (`pluginVersion` es 2.2). El icono `simhub.dds` está en el equipo, pero git ignora `*.dds`: un clon no lo tendría. |

### Hecho en el código, pendiente de comprobar en FS25

| Qué | Cómo se comprueba |
| --- | --- |
| Modo siembra (2026-11-20) | `pendiente.txt`, paso n |
| GUI en el segundo monitor | paso o |
| Transmisión (`hydrostatic` / `cvt`) y consejos de marcha (2026-12-03) | paso q |
| Carga con `mrPowerRatio` (2026-12-03) | paso r |
| N2: un NaN del mod no congela la telemetría | paso f |
| N8: `longSlipSigned` negativo en una frenada fuerte | paso c |
| V1: con el apero subido en marcha no graba trabajo | paso d |
| Transporte vacío y pacas sobre remolque (no son unidades de llenado: saldrá «vacío») | paso b |
| Bajarse y volver a subir | paso e |
| L2: vehículo sin diésel (`hasFuel = false`) | paso g |
| V3: `isVehicleBroken` con una máquina rota | — |

## 2. Funciones y lógica duplicadas

| ID  | Duplicado | Propuesta |
| --- | --------- | --------- |
| D1  | Cálculo de velocidad, marcha atrás y acelerador: dos bloques en `SHTelemetry.lua` | Extraer `computeSpeed(vehicle)` y `computeAccelerator(...)` |
| D2  | `captureImplData` y el bloque `attachedCutters` de `SHTelemetry_Extensions.lua` | Reutilizar `captureImplData(cutter)` |
| D12 | Documentación solapada | `Docs/` revisado el 2026-12-08. Falta `SHTelemetry/README.md` (bloques vacíos por N21, «cada 10 ms», etc.) |

## 3. Código muerto / residuos

- Datos que la GUI no usa (`money`, `mapTitle`…): se mantienen por SimHub.
- `FERTILIZER` está en `SPEED_PROFILES`, `WORKING_TYPES` y `RECORDABLE_WORK_TYPES`, pero el mod nunca
  lo envía (las abonadoras llegan como `SPRAYER`).

## 4. Higiene del repositorio

- `fix_markdownlint.py` (1.079 líneas, en la raíz): ver N21.
- `Data/efficiency_config.json` es configuración local y está versionado (ver §10).
- Falta `LICENSE` (el README dice MIT).
- La carpeta local `Dashboard/` (ignorada por git) se puede borrar.
- La rama `trabajo-2026-11-20` sigue sin fusionar con `main`, a la espera de probarla en el juego.

## 5. Seguridad y robustez del backend

Ya no aplica: el backend se retiró el 2026-11-20. La GUI solo abre la Named Pipe local y no escucha en
ningún puerto.

## 6. GUI de escritorio (`Scripts/efficiency_gui.py`)

- El historial se recarga cada 20 s; con muchas sesiones puede notarse, aunque la caché evita releer
  los archivos que no han cambiado.
- No distingue «juego en pausa» de «juego cerrado»: tras 3 s sin datos muestra «Sin datos».
- Opcional (N17): con la cosechadora casi parada hubo 3 cambios de grabación en 2 s; valorar un tiempo
  mínimo entre cambios.

## 7. Mejoras funcionales abiertas

1. **Indicador de calidad de datos:** avisar en la GUI cuando falta MoreRealistic (sin `longSlip` ni
   `tireLoadKN`, el patinaje siempre es 0 y varias puntuaciones pierden sentido).
2. **Modo pulverizador/abonadora:** mismo esquema que la siembra (L/ha y autonomía).
3. **Esquema versionado** (`schemaVersion`) del `.jsonl`, antes de cambiar su formato.
4. **Tests de la GUI:** solo está cubierto `pick_monitor`.
5. **Linting y CI:** `ruff`, `luacheck` y un workflow de GitHub Actions equivalente a `run_tests.bat`
   (la parte de la pipe solo corre en Windows).
6. **Datos de MR que hoy no se envían:** fuerza de tiro (`mrLastForce`), toma de fuerza
   (`mrLastPtoPower`, `mrLastNeededPtoPower`), cosechadora (`mrCombineLastTonsPerHourAvg`,
   `mrCombineLitersPerSecondS2`), frenado (`mrLastBrakeForce`, `mrLastEngineBrakeForce`) y suelo
   (`mrLastFrictionCoeff`, `mrLastGroundSubType`). Verificar antes las unidades de `mrLastForce` y
   `mrCombineLastTonsPerHourAvg`.
7. **Mapa del campo, lluvia y humedad:** ver
   [IA_TELEMETRIA_INTELIGENTE.md](./IA_TELEMETRIA_INTELIGENTE.md).

## 8. Criterio de fuentes: MoreRealistic primero, SDK de respaldo (decidido 2026-10-22)

**Regla:** cada dato del Lua se lee primero de MR, si está cargado y el campo existe; si no, del SDK.
Cada dato debería enviar su origen (`dataSource: "mr" | "sdk"`; **aún no existe**) para que el análisis
no mezcle valores con distinto significado.

## 9. Lo que falta aplicar de esa regla

| Dato                    | Hoy                                                   | Fuente MR                                                  | Acción |
| ----------------------- | ----------------------------------------------------- | ---------------------------------------------------------- | ------ |
| RPM eco                 | `mrMinEcoRot × 30/π`                                  | `motor.mrMinEcoRpm`                                        | Leerlo directamente |
| Freno motor             | Se deduce del signo del par                           | `spec_motorized.mrEngineIsBraking`                         | Usarlo al calcular la carga |
| Tipo de trabajo         | `detectWorkType` por especialización                  | `mrStoreCategory`, `mrIsHeaderTrailer`, `mrPowerConsumerToolCategory` | MR como criterio principal y el SDK de respaldo |
| Implemento «trabajando» | `isWorking`, áreas activas o apero bajado y en marcha | `mrLastForce`, `mrLastNeededPtoPower`                      | «Trabajando» si MR indica fuerza o potencia por encima de un umbral |

Normas de implementación:

1. En el Lua, una función por dato: `local v = mrValue(); if v == nil then v = sdkValue() end`, con
   `pcall` alrededor del acceso a MR (sus campos cambian entre versiones; la revisada es la
   0.26.12.14, el 2026-12-15).
2. Registrar al arrancar la versión de MR detectada y qué campos faltan, una sola vez (no a 30 Hz).
3. Los campos nuevos de MR llevan el prefijo `mr` y se graban solo si interesan al análisis; añadir
   `schemaVersion` antes de cambiar el formato.
4. Tests con MR y sin MR para cada dato nuevo.

## 10. Preguntas abiertas

- ¿`Data/efficiency_config.json` debe versionarse o es solo local?
- ¿Se mantiene la compatibilidad sin MoreRealistic o se da por obligatorio? Hoy varios cálculos lo
  suponen.

---

## Comprobado y correcto (no hace falta tocar)

- `isInVehicle=false` limpia el estado antes de grabar e `isRecording` lo calcula el grabador
  (`SessionRecorder`, única fuente de verdad).

- `getGearInfoToDisplay()`: el orden de los 10 valores coincide con el Lua.
  `getTotalMass(onlyGivenVehicle)`: `true` = solo el vehículo,
  `false` = con implementos; `implementMassT = total − vehículo` es correcto.

- `getLastSpeed()` devuelve km/h; `lastFuelUsage` está en L/h; el par está en kN·m (`×1000` = Nm y
  `par × rotSpeed` = kW).

- Existen y se usan bien: `getMotor`, `getIsMotorStarted`, `getReverserDirection`,
  `getConsumerFillUnitIndex`, `getFillUnitFillLevel/Capacity`,
`getFillUnits`, `movingDirection`, `operatingTime`, `getFullName`,
`spec_wearable.damage/totalAmount`, `getDamageAmount`, `getWearTotalAmount`,
`spec_motorized.motorTemperature.value`, `motorFan.enabled`, `actualLoadPercentage`,
`differentials[].diffIndex1/2IsWheel`,
`engine.getMinRpm/getMaxRpm/getLastRealMotorRpm/getMotorAppliedTorque/getMotorAvailableTorque`,
`lastAcceleratorPedal`, `peakMotorPower`,
`peakMotorTorque`, `motorRotSpeed`, `lastMotorRpm`, `getSpeedLimit` (motor y vehículo),
`g_farmlandManager:getFarmlandAtWorldPosition`,
  `field:getId()`, `getAIMarkers`, `getAIWorkAreaWidth`, `economyManager:getPricePerLiter`.

- Implementos: `spec_attacherJoints.attachedImplements[].object`, `spec_foldable.foldAnimTime`,
  `spec_combine.attachedCutters` (tabla hash) /
`numAttachedCutters` / `lastValidInputFruitType`, `spec_cutter.isWorking`, `getFruitTypeByIndex`.
Las sembradoras fijan
  `spec_sowingMachine.isWorking = getLastSpeed() > 0.5` (por velocidad, no por trabajo real).

- Ruedas: `physics.hasGroundContact`, `radius`, `driveMode`, `densityType`, `groundDepth`.
- MoreRealistic: `mrLastLongSlip`, `mrLastLatSlip`, `mrLastTireLoadS`, `mrLastGroundType`,
  `mrLastRrFx`, `mrLastPressureFx`, `mrIsDriven`,
`mrLastWheelSpeed`, `mrLastFuelUsageS`, `mrMinEcoRot` (rad/s), `mrPowerBandMinRpm/MaxRpm`,
`mrPeakPowerRpm`, `mrTransmissionIsHydrostatic`, `mrTransmissionPowerRatio`, `mrLastTurnedOnState`,
  `mrIsMrVehicle`, `mrAvgDrivenWheelsSlip`.

## Plan de trabajo sugerido

| Orden | Contenido                                               | Esfuerzo                 |
| ----- | ------------------------------------------------------- | ------------------------ |
| 1     | N21 (no necesita el juego)                              | muy bajo                 |
| 2     | Comprobar en FS25 la tabla de §1 y fusionar la rama      | bajo (jugar y comprobar) |
| 3     | N23, N24, §4 y D12                                      | bajo                     |
| 4     | N3 (con FS25)                                           | medio                    |
| 5     | D1, D2, §7.3-§7.5                                       | medio                    |
| 6     | §7.1, §7.2, §7.6, §7.7 y §9                             | alto                     |

## Historial resumido

### Cambios del 2026-12-15

N22 cerrado (`run_tests.bat`). Revisado MoreRealistic 0.26.12.14, sin cambios en el código.

### Cambios del 2026-12-03

Tipo de transmisión con el criterio de MR y consejos de marcha solo con cambio manual; `motorLoad`
sobre la potencia disponible (`mrPowerRatio`); `efficiency_core.py` dividido en `ec_*.py`; D8 cerrado.
Detalle en el registro de [MANTENIMIENTO.md](../../MANTENIMIENTO.md).

### Cambios del 2026-11-20

Modo siembra; backend Node y `vehicleComponents` retirados (D13, L3); payload sin alias (D7); patinaje
único (D5); umbrales de carga únicos (D14); GUI en el segundo monitor; simulador en Python.
Decisión: la semilla de la sembradora **sí** cuenta en `cargo*`; la tolva de la cosechadora, no (N19).

### Cambios del 2026-11-05 al 2026-11-14

Lua: V3, V6, V7, L1, L2, D3 y caché de 500 ms. Modo cosechadora e histórico (t/ha, L/t); N19 cerrado
con los campos `tank*`. Sesión del 14/11 sin errores del mod y con transporte cargado verificado.

### Cambios del 2026-10-31 al 2026-11-04

Dashboard web retirado; GUI de escritorio; campo automático; transporte vacío/cargado; log de
validación; histéresis de grabación (N17) y patinaje 0 con el vehículo parado (N18).
