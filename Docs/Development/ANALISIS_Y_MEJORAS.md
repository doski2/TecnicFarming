# Análisis del proyecto: pendientes, duplicados y mejoras

Análisis original: 2026-10-20 (`d2ee0a7`) · revisiones 2026-10-22 (`fe04116`), 2026-10-31
(`8a214da`) y **2026-11-04 (`511ad95` + cambios sin commitear; incluye las sesiones de validación del
2026-11-03 y 2026-11-04)**.

**Este documento solo contiene lo que sigue abierto.** El 2026-10-31 se eliminó todo lo ya
corregido, se fusionaron las entradas repetidas
y se retiró lo que solo existía por el dashboard web (HTML/JS), que ya no se usa. El historial
completo está en git:
`git log -p -- Docs/Development/ANALISIS_Y_MEJORAS.md`. Las referencias a líneas se han quitado
porque cambian con cada edición: se citan
archivos y funciones.

Alcance: mod Lua (`SHTelemetry/`), backend Node (`Dashboard/backend/`), scripts y GUI Python
(`Scripts/`), tests, `.bat` y estructura del repo.

Leyenda: 🔴 alta (datos incorrectos / pérdida de datos) · 🟠 media · 🟡 baja · **[confirmado]** = visto
en el código o con tests ·
**[a verificar]** = deducido del código, hace falta FS25 real.

---

## Estado actual (2026-11-04)

**Hecho (ya no se detalla aquí):**

- Fallos B1–B11, B12a y B12n; hallazgos N5; verificación contra el SDK V1, V2, V4, V5 y V8
  (grabación solo con el apero bajado, patinaje
  de MR, velocidad de rueda, nombres de especializaciones reales).

- Limpieza, higiene de `.gitignore`/`.env.example`, acceso solo local; §5 conserva solo lo
  pendiente.

- **N17 y N18 (2026-11-04):** la grabación de trabajo usa histéresis (empieza a ≥ 0,5 km/h y para por
  debajo de 0,2 km/h; `recordKind(data, prev)` en el backend y `SessionRecorder.record_kind(d, prev)` +
  `SessionRecorder.kind` en la GUI) y `slip_percent` devuelve 0 por debajo de 1 km/h. Con tests. Falta
  comprobar en FS25 que ya no hay parpadeo (el log debe mostrar pocos `CAMBIO grabando`).

- **Campo automático** (antes §7.1): el mod envía `fieldId`/`farmlandId`, el backend y la GUI lo
  usan cuando no hay campo elegido a mano.

- **GUI de eficiencia v2** (`Scripts/efficiency_gui.py`, sin backend: `Scripts/telemetry_source.py`)
  con ancho de trabajo, precio del
gasoil y límite de velocidad detectados, pedal, peso/pendiente y reglas de consumo de MR. Descrita
en el [README](../../README.md).

- **Transporte vacío/cargado**: se graba aparte (`recordKind`), con `cargoMassT`/`cargoPct`.
  Revierte la decisión del 2026-10-22
  («solo trabajo en campo»).

- **Dashboard web retirado (2026-10-31):** borrados `Dashboard/frontend/`,
  `Tests/frontend_logic.test.js`, `HERRAMIENTAS_RECOMENDADAS.md`,
`.vscode/launch.json`, `Dashboard/start_dashboard.*` y `Scripts/test_live_pipeline.js`; el servidor
ya no sirve archivos estáticos;
`start*.bat` abren la GUI en vez del navegador; documentación reescrita. Desaparecen los pendientes
que solo afectaban a esa interfaz
(N6, N15, N16, B12c/h/i/j, D4, D6, el apartado de rendimiento del frontend…). Recuperable con `git
log --diff-filter=D -- Dashboard/frontend`.

- **Lo que solo servía al dashboard web, retirado el mismo día (decisión del usuario):** Socket.io
  (y su dependencia), los endpoints
`/api/analyze`, `/api/analyze/sessions`, `/api/session/file`, `/api/session/campo` y
`/api/campo-profile`, `Scripts/analyze_session.py`
con sus tests, `Data/campo_profiles.json` y `WEBSOCKET_INFO.md` (sustituido por
`PAYLOAD_TELEMETRIA.md`). Cierra N1, N9, N10, B12b, B12k, B12l,
D9, D10 y D15. **El backend se conserva** como alternativa a la GUI en modo local: pipe + grabación + `/api/telemetry/current`.
- Campos nuevos del mod documentados en [GUIA_DATOS_TELEMETRIA.md](../GUIA_DATOS_TELEMETRIA.md);
  reglas de MR verificadas en la memoria
  del proyecto (`mr-formulas-eficiencia`), vigentes en MR 0.26.10.30.

**Tests (2026-11-04):** backend 41/41, Python: 118 (eficiencia) y 40 (fuente local y grabador) — 199
en total con `run_tests.bat`.

**Pendiente de verificar con FS25 real** (no hay intérprete de Lua en el equipo; solo se comprobó el
equilibrio de bloques):

- Los cambios del Lua del 2026-10-22 (V1, V2, V4, V5, V8): que un tractor con remolque o contrapeso
  no marque `GRABANDO` con el apero
  subido y parado, que `speedMs` cambie con la velocidad y que el patinaje coincida con el de MR.

- N2 (2026-10-31): `encode_number` envía NaN/inf como `null` y avisa una sola vez por campo en el
  log. El backend (`parseData`) y la GUI
(`Normalizer.feed`) ignoran los `null` de primer nivel y conservan el último valor válido (con
tests). Comprobar en FS25 que un NaN ya no
  congela la telemetría.

- N8 (2026-10-31): `wheelSlipRL/RR` acotado a 0–100 y `longSlipSigned` en `wheelTraction[]` (solo en
  vivo, no va al `.jsonl`). Comprobar con una frenada fuerte que el signo sale negativo.

- Los campos nuevos: `speedLimit`, `fieldId`, `farmlandId`, `workWidth`, `fuelPricePerLiter`,
  `fuelUsageSetting`, `cargoMassT`,
`cargoPct`, `cargoLiters`, `cargoCapacityL`. Las pacas sobre un remolque no son unidades de llenado:
ese remolque saldrá «vacío».

- La grabación a 1 muestra/s en trabajo y en transporte, la parada al bajarse del vehículo, la
  reconexión del mod y la pipe local de la
  GUI (solo un programa puede tener la pipe: GUI en modo local **o** backend).

- Su `.env` local sigue con `UPDATE_FREQUENCY_MS=16.66` (y variables que el código ya no lee:
  `BACKEND_PORT`, `LOG_*`,
`NAMED_PIPE_TIMEOUT`, `SOCKET_IO_PATH`, `SOCKET_IO_NAMESPACE`, `CORS_ORIGIN`…); cambiar a `33` y
limpiar el resto.

---

## Cambios del 2026-11-05 (Lua y GUI) y sesión de validación

**Cambios (sin commitear; sintaxis de ambos Lua comprobada con un parser, 159 tests de Python en verde; el Lua
modificado NO se ha probado todavía en FS25):**

- `SHTelemetry.lua`: V3 (`isVehicleBroken` usa `vehicle.isBroken`), V6 (`captureMissionInfo` con `pcall` y
  comprobaciones de `nil`), V7 (sin `vehicleOperatingTimeText`), L1 (`logThrottled`: una vez cada 10-30 s por
  clave), L2 (`hasFuel`), D3 (sin `targetRpm`).
- `SHTelemetry_Extensions.lua`: borrados `discoverAvailableSpecs` y el bloque `if false`; L3 parcial:
  `captureContextData` pasa por una caché de 500 ms y el cálculo real está en `computeContextData`.
- `Scripts/efficiency_core.py`: `fuel_percent(d)` devuelve `None` si `hasFuel` es `false` (se usa en
  `protection_checks` y en `fuel_pct`). Test nuevo `test_vehiculo_sin_diesel_no_avisa_de_combustible`.
- Sigue abierto: `vehicleComponents` (L3/N4; depende de la decisión de §10) y el `.env` local (la sesión no
  pudo leerlo; hay que limpiarlo a mano).

**Sesión de juego (`Data/logs/validacion_2026-11-05_14-25-27.log`, ~14 min, con el Lua ANTERIOR a estos cambios):**
MF 8570 + cabezal en el campo 15 y ARION 470 + Brantner en carretera (transporte hasta ~45 km/h).

- *Validado:* los 12 campos nuevos llegan (`NUNCA vistos=-`); 30,1 msg/s; ~58 muestras/min grabadas en trabajo y
  en transporte; `nulls=ninguno`, `INCOHER` = 0, `sin_signed` = 0; `speedLimit` = 10 con la cosechadora y 0
  en transporte; `fieldId` = `farmlandId` = 15 en el campo y `fieldId` = 0 en carretera (parcelas 45 y 47);
  `workWidth` = 6,0 m con el cabezal.
- *N17:* sin ráfagas largas (9 cambios `work` ↔ `None` en ~8 min con v = 0,1-0,7 km/h), aunque hay un tramo
  con 3 cambios en 2 s (14:29:30-32). Opcional: tiempo mínimo entre cambios.
- *N19 confirmado:* la cosechadora parada marca `cargoMassT` 3,5-4,0 t (72-84 %) por su propio depósito.
- *Anomalía menor:* 5 fotogramas de 1.806 con `speedMs` = 0 en las 4 ruedas a 40 km/h (14:35:51, justo
  tras un cambio de `farmlandId`); no preocupa.
- *Observación:* en transporte a ~43 km/h constantes con el pedal al 70 %, `motorLoad` oscila entre 0 % y
  84 %; probablemente el regulador de velocidad máxima, sin comprobar.
- *Sin cubrir (repetir):* remolque cargado (el Brantner siempre marcó 0,0 t) y pacas; N8 (`negativos=0`, la
  frenada fue suave y con remolque vacío); V1 (el apero nunca pasó a subido en marcha); bajarse y volver a
  subir; N2 (NaN); N20 (2,70 constante, sin contrastar con el juego).

---

## Sesión de validación en FS25 (2026-11-03)

Fuente: `Data/logs/validacion_2026-11-03_14-26-57.log` (no versionado) y el `log.txt` del juego.
Caso probado: ~14 min con una cosechadora MF 8570 + cabezal en el campo 15 (`HARVESTER`), GUI en
modo local. El zip de `mods\` coincidía en tamaño y fecha con los Lua del repo.

**Validado (ya no está pendiente):**

- **Campos nuevos:** llegan todos (`speedLimit`, `fieldId`/`farmlandId`, `workWidth`, `cargo*`,
  `fuelPricePerLiter`, `fuelUsageSetting`, `longSlipSigned`, `mrAvgDrivenWheelsSlip`); ninguno figura
  como «NUNCA visto».
- **V2:** `speedMs_0` = 0 y la velocidad de rueda sigue a la del vehículo (2,8 km/h → 0,8 m/s).
- **Pipe local y cadencia:** 30,1 mensajes/s constantes, ~58 muestras grabadas por minuto, parada de
  grabación y desconexión correctas. Campo automático correcto.
- **L1:** el `log.txt` no muestra spam del mod en este caso (solo «Pipe conectada correctamente»).
- **Mod instalado actualizado:** `INCOHER` = 0 y `sin_signed` = 0.

**Sin conclusión (no se dio el caso; hay que repetir):**

- **N2:** `nulls=ninguno`; no hubo ningún NaN.
- **N8:** `longSlipSigned` nunca negativo; no hubo frenazo fuerte, así que no se sabe si el signo
  funciona.
- **V1 con tractor + remolque:** solo 0,7 s con el ARION y el Brantner, parado, sin grabar (coherente,
  pero débil). Falta apero subido y en marcha.
- **No probado:** transporte cargado/vacío (`recordKind`, `cargoMassT`), bajarse del vehículo, pacas
  sobre remolque.

**Hallazgos nuevos:** N17 y N18 (ya resueltos el 2026-11-04) y dos dudas de diseño (N19 y N20 en §1): `cargoPct` en cosechadoras cuenta su propio
depósito de grano (39 % → 65 %): decidir si es lo deseado o si hay que separarlo de «carga de remolque»;
y `fuelPricePerLiter` = 2,70: contrastar con el precio que muestra el juego.

**Segunda sesión (2026-11-04, `Data/logs/validacion_2026-11-04_14-29-48.log`):** ~9 min con la misma
cosechadora MF 8570 en el campo 15; 1470 mensajes (28,9/s) y 42 muestras grabadas. Confirma lo ya validado
(campos nuevos, `INCOHER` = 0, `sin_signed` = 0, `speedMs_0` = 0, conexión y desconexión limpias) y **no cierra
nada nuevo**: `nulls=ninguno` (N2), `negativos=0` (N8, patinaje máximo 0,83 sin frenada fuerte) y solo se
usó la cosechadora (V1 con tractor, transporte y bajarse siguen sin probarse). Sí **confirmó N17**: 24 cambios
`work` ↔ `None` con v = ±0,2–0,4 km/h, algunos separados por menos de 70 ms; arreglado el mismo día (ver «Hecho»).

**Para la próxima sesión de juego (5-10 min):** tractor con remolque y apero subido en marcha; frenada
fuerte (N8); un remolque cargado y otro vacío; bajarse y volver a subir; si es posible forzar un NaN (N2).

---

## Punto de partida para la próxima sesión (2026-10-31)

**Cerrado en esa sesión:** N2 (NaN/inf en el JSON del mod; detalle en «Estado actual») y N8
(patinaje acotado y `longSlipSigned`). El Lua no se ha podido ejecutar (no hay intérprete en el
equipo): solo está revisado a mano.

**N8 (2026-10-31):** `wheelSlipRL/RR` acotado a 0–100 en `_logSample` (`TelemetryService.slipPercent`) y en `SessionRecorder.build_sample`, y el Lua envía `longSlipSigned` (con signo) en `wheelTraction[]`. El signo viaja solo en el payload en vivo: **no se guarda en el `.jsonl`**, así que no cambia el formato ni hace falta `schemaVersion`. Backend y GUI lo conservan en `wheelTraction`, pero aún nada lo usa (p. ej. distinguir patinaje de bloqueo de freno). Falta comprobarlo en FS25 (el Lua no se ha ejecutado).

**Log de validación (2026-10-31):** la GUI en modo local escribe `Data/logs/validacion_<fecha>.log` (`ValidationLog` en `Scripts/telemetry_source.py`; ignorado en git; se conservan 20; `TF_VALIDATION_LOG=0` lo desactiva). Registra, a partir de la línea cruda del mod: `NULL` (NaN/inf, N2), `FRENADA` (`longSlipSigned` negativo o `longSlip` > 1, N8), `INCOHER` (falta `longSlipSigned` o no coincide con `longSlip`, p. ej. zip antiguo en `mods\`), `ANOMALIA` (`speedMs` = 0 en marcha, V2), `CAMBIO` (vehículo, apero, campo y estado de grabación, V1), una `MUESTRA` cada 2 s y un `RESUMEN` cada 60 s con los campos nuevos vistos y los que no han llegado nunca. **Úsalo para cerrar la fase 1:** juega con la GUI abierta y revisa el log.

**Siguiente paso (actualizado 2026-11-04):** N17 y N18 están hechos; queda **repetir una sesión corta de juego** con tractor y
remolque (N2, N8, V1, transporte, N19 y N20; ver «Sesión de validación en FS25») y, con FS25, N3 (posición de
ruedas). Después, la fase 3 (una sola verdad: D13 primero).

**Comandos útiles:** `run_tests.bat` (suite completa), `cd Dashboard/backend && npm test`, `python
Scripts/test_telemetry_source.py`,
`python Scripts/test_efficiency_core.py`.

---

## 1. Fallos abiertos

### Datos incorrectos o perdidos

| ID  | Sev. | Estado        | Dónde                                               | Problema y arreglo                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| --- | ---- | ------------- | --------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| N3  | 🟠   | [a verificar] | `SHTelemetry_Extensions.lua` (`captureWheelData`)   | La posición de la rueda se asume por índice (`wheels[1..4]` = FL, FR, RL, RR). Con ruedas gemelas, 6+ ruedas u otro orden, «trasera» puede ser una delantera; el grabador usa `wt[3]`/`wt[4]` como traseras para el patinaje y `wt[1..4]` para la carga por eje. **Arreglo:** calcular la posición con la coordenada local del nodo de la rueda respecto a `rootNode`.                                                                                                                                            |
| N4  | 🟠   | [a verificar] | `SHTelemetry.lua` (escritura al pipe) · `start.bat` | La escritura al pipe es síncrona: en Windows, hacer clic en la consola `cmd /k npm start` (QuickEdit) **pausa** Node; si deja de leer, el buffer del pipe se llena y `write` puede bloquear el hilo de FS25. El payload es grande por `vehicleComponents` (§3). **Arreglo:** quitar `vehicleComponents` o enviarlo a menor frecuencia, desactivar QuickEdit al lanzar y documentarlo. La GUI en modo local lee en un hilo propio y no tiene este problema. Prueba: pausar la consola 10 s con el juego en marcha. |
| N19 | 🟡   | [decisión]    | `SHTelemetry.lua` (`cargoPct`, `cargoMassT`) | En cosechadoras `cargoPct` cuenta su propio depósito de grano (39 % → 65 % en la sesión del 2026-11-03). Decidir si es lo deseado o si hay que separar «carga propia» de «carga de remolque». |
| N20 | 🟡   | [a verificar] | `SHTelemetry.lua` (`fuelPricePerLiter`) | Llegó 2,70 en la sesión del 2026-11-03: contrastarlo con el precio del gasoil que muestra el juego. |

### Menores (B12)

| ID         | Dónde                            | Problema                                                                                                                                                                                                                                                                                                          |
| ---------- | -------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| B12d       | `telemetry.js` (`tractorDamage`) | Un valor exactamente `1` se interpreta como 1 % y no como 100 % (heurística `>0 && <1`).                                                                                                                                                                                                                          |
| B12e       | `telemetry.js` (`handleData`)    | `chunk.toString()` puede partir caracteres UTF-8 multibyte (usar `StringDecoder`/`setEncoding('utf8')`) y el `buffer` no tiene tope si nunca llega `\n`. El servidor de pipe de Python (`telemetry_source.py`) ya trabaja con bytes y limita el buffer.                                                           |
| B12f + N11 | `telemetry.js`                   | Sin handler de `'close'`; con dos clientes `currentClient` se pisa y un `end` viejo marca desconectado al nuevo. Al desconectarse el pipe, `currentData` conserva los últimos valores y el handler `error` no resetea `_massEma`. **Arreglo:** una función `_onDisconnect()` común para `end`, `error` y `close`. |
| B12g       | `telemetry.js`                   | `_lastLogMs` es global: al cambiar de archivo o de campo se pierde hasta 1 s de muestra.                                                                                                                                                                                                                          |
| B12m       | `SHTelemetry/modDesc.xml`        | `version` sigue en `1.0.0.0` (`pluginVersion` es 2.2) y `iconFilename simhub.dds` apunta a un archivo inexistente (`*.dds` está en `.gitignore`).                                                                                                                                                                 |

### Lua (limpieza y robustez)

Relacionado con `pendiente.txt` #1 («revisar los Lua para optimizar y eliminar carga si no se usa»).

| ID  | Sev. | Problema y arreglo                                                                                                                                                                                                                                                          |
| --- | ---- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| V3  | 🟡   | **[hecho 2026-11-05, a verificar en FS25]** `wearableSpec.isBroken` no existe en `Wearable.lua`; el flag real es `vehicle.isBroken`. Hoy `isVehicleBroken` solo salta con daño ≥ 1. **Arreglo:** `vehicle.isBroken == true or damage >= 1`.                                                                             |
| V6  | 🟡   | **[hecho 2026-11-05, a verificar en FS25]** (movidos a `captureMissionInfo` con `pcall`) `missionInfo.money/map/timeScale/playTime` y `environment.currentDay` no se pueden comprobar con el SDK; si alguno es `nil`, `buildTelemetry` lanza error y se pierde el frame. Ninguno lo usa el backend ni la GUI. **Arreglo:** quitarlos o leerlos dentro de un `pcall`. |
| V7  | 🟡   | **[hecho 2026-11-05, a verificar en FS25]** (se quitó `vehicleOperatingTimeText`; queda `vehicleOperatingTime` en ms) `Vehicle:getOperatingTimeText()` ya existe con el mismo formato; el Lua lo reimplementa y nadie lo usa. Sustituir o quitar.                                                                                                                                                 |
| L1  | 🟡   | **[hecho 2026-11-05, a verificar en FS25]** (`logThrottled`, una vez cada 10-30 s por clave) Spam en el log del juego: `print` en cada tick («getMotor() retornó nil», «Motor no disponible…», «Error encoding telemetry», «Error en buildTelemetry») a 30 Hz. Limitar a una vez cada N segundos o al cambiar de estado.                                                 |
| L2  | 🟡   | **[hecho 2026-11-05, a verificar en FS25]** (`hasFuel` en el Lua; `fuel_percent()` en `efficiency_core.py`, con test) Vehículos sin diésel: `getVehicleFuelLevelAndCapacity` devuelve `0, 0` y la GUI lo trata como depósito vacío. Enviar `hasFuel = false` y no avisar de combustible.                                                                                                          |
| L3  | 🟡   | **[parcial 2026-11-05]** `captureContextData` ya se calcula cada 500 ms con caché; `vehicleComponents` sigue enviándose (depende de la decisión de §10). Costes por tick: `vehicleComponents` (posición, velocidades y quaternions de cada componente a ~30 Hz) que nadie usa, y `captureContextData` recorre `childVehicles` y sus `fillUnits` en cada tick (calcular a 1-2 Hz bastaría). Medir antes de optimizar.                 |

---

## 2. Funciones y lógica duplicadas

| ID            | Duplicado                                         | Ubicaciones                                                                                                                                                 | Propuesta                                                                                                                                                                                                                                                           |
| ------------- | ------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| D1            | Cálculo de velocidad + marcha atrás               | `SHTelemetry.lua` (dos bloques)                                                                                                                             | Extraer `computeSpeed(vehicle)` y `computeAccelerator(...)`.                                                                                                                                                                                                        |
| D2            | Captura de implemento vs. fallback de cosechadora | `captureImplData` y el bloque `attachedCutters` de `SHTelemetry_Extensions.lua`                                                                             | Reutilizar `captureImplData(cutter)`.                                                                                                                                                                                                                               |
| D3 (hecho)    | Zonas ECO/ÓPTIMA de RPM                           | Lua `targetRpm` (con umbrales fijos 1400/1700/1800 rpm que no valen para todos los motores y que **nadie lee**)                                             | Borrar `targetRpm`; la GUI ya usa la banda de MR (`mrPowerBandMin/MaxRpm`) y el sobreconsumo por régimen.                                                                                                                                                           |
| D5 (parcial)  | Patinaje calculado varias veces                   | `computeMrAvgDrivenWheelsSlip` (backend), `slip_percent` (`efficiency_core.py`), `Normalizer.payload` (`telemetry_source.py`) y `wheelSlipRL/RR` (grabador) | El Lua ya envía `mrAvgDrivenWheelsSlip`. Falta una única definición de «patinaje de ruedas motrices» (con tope 0–100) compartida por backend y GUI.                                                                                                                 |
| D7            | Alias de campos                                   | `toClientPayload` duplica `rpm/engineSpeed`, `torque/motorTorque`, `engineLoad/motorLoad`…; `efficiency_core.py` lee `engineSpeed` o `rpm`                  | Elegir un nombre y migrar.                                                                                                                                                                                                                                          |
| D8            | `HARVESTING` y `HARVESTER`                        | `efficiency_core.py` (`SPEED_PROFILES`, `WORKING_TYPES`)                                                                                                    | `HARVESTING` es un nombre legado que el mod nunca envía; eliminarlo.                                                                                                                                                                                                |
| D11 (parcial) | Tests en dos carpetas                             | `Tests/` en la raíz (solo `mock_telemetry_provider.js`, que no es un test) y `Dashboard/backend/Tests/`                                                     | Mover el simulador a `Scripts/` o `Dashboard/backend/` y dejar una sola carpeta de tests.                                                                                                                                                                           |
| D12           | Documentación solapada                            | `README.md`, `ESTRUCTURA_PROYECTO.md`, `Docs/README.md`, `SHTelemetry/README.md`, `Docs/GUIA_DATOS_TELEMETRIA.md`, `Docs/Setup/*`                           | Reescritos el 2026-10-31 para la GUI de escritorio. Queda revisar línea a línea `SHTelemetry/README.md`, `GUIA_DATOS_TELEMETRIA.md`, `IA_TELEMETRIA_INTELIGENTE.md` por si quedan datos obsoletos (`WEBSOCKET_INFO.md` ya se retiró).                                            |
| **D13**       | Qué se graba y con qué formato                    | Backend (`recordKind`, `_logSample`, `parseData`, `toClientPayload`) y `Scripts/telemetry_source.py` (`SessionRecorder`, `Normalizer`)                      | Dos implementaciones del mismo contrato; hay tests de formato en cada lado, pero pueden divergir. **Propuesta:** `schemaVersion` + un test que alimente las dos con la misma entrada y compare la muestra resultante, o retirar el backend (pregunta abierta, §10). |
| **D14**       | Umbral de «carga óptima»                          | `efficiency_core.py` (`LOAD_OPT_LO/HI` 65–85 %) y `TRACCION_RUEDAS.md` («Óptima 70–85 %»)                                                                   | Dos valores para el mismo concepto. Además, con MR el consumo es casi lineal con la carga (`mr-formulas-eficiencia`): no hay un «punto dulce», así que el 65–85 % es un margen de protección. Definir uno solo y alinear el documento.                              |

---

## 3. Código muerto / residuos

- ~~`discoverAvailableSpecs` y el bloque `if false then … log(…)` de `SHTelemetry_Extensions.lua`
  (herramienta de depuración)~~ — retirados el 2026-11-05 (siguen en el historial de git).

- `vehicleComponents` y datos que nadie usa (`money`, `mapTitle`…): mantener solo si SimHub los
  necesita (ver L3 y §10).

- `iconFilename simhub.dds` (ver B12m).

## 4. Higiene del repositorio

- `fix_markdownlint.py` (1.079 líneas) en la raíz: herramienta de desarrollo; moverla a
  `Scripts/tools/`.

- `Data/efficiency_config.json` (configuración local de la GUI: ancho, límite y precio manuales) no
  está ignorado en git: decidir si se
versiona o se añade a `.gitignore`. El borrado de `Data/campo_profiles.json` está pendiente de
commitear.

- `.env` local: cambiar `UPDATE_FREQUENCY_MS=16.66` a `33` y borrar las variables que el código ya no
  lee (ver «Estado actual»).
- Faltan `LICENSE` (package.json dice MIT) y `package.json` en la raíz para comandos únicos.

## 5. Seguridad y robustez del backend

| ID  | Sev. | Dónde                        | Problema y arreglo                                                                                                                                                                                                                                                              |
| --- | ---- | ---------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| N12 | 🟡   | `telemetry.js`               | `connectionRetryTimeout` no se declara en el constructor, y `ENOENT`/`EADDRINUSE` no reintentan nunca.                                                                                                                                                                          |
| N13 | 🟡   | `server.js` · `telemetry.js` | `parseInt` en el servicio y en `LOG_EVERY`, `parseFloat` en el mensaje de arranque: con `16.66` se emite a 16 ms y se anuncia 16,66. `/api/config` devuelve cadena o número según el origen y nadie lo usa. Unificar en un `config.js` y borrar o usar `/api/config`. El nombre `SOCKET_IO_PORT` del puerto es un resto de Socket.io: renombrarlo a `PORT`, aceptando el antiguo un tiempo. |
| N14 | 🟡  | `stop_dashboard.bat` · `start.bat` | Matan cualquier proceso que escuche en el puerto 8080 (`taskkill /F`) sin comprobar que sea el backend. **Arreglo:** guardar el PID al arrancar o comprobar que es `node.exe` con `server.js`. |
| —   | 🟡  | `server.js`                        | `uncaughtException` solo registra y continúa: puede dejar el servicio en estado inconsistente. El logger no rota más allá de `debug.prev.log`.                                                 |

## 6. GUI de escritorio (`Scripts/efficiency_gui.py`)

- La tabla vehículo × herramienta × campo y el historial se recargan cada 20 s leyendo todos los
  `.jsonl` que han cambiado; con muchas
  sesiones puede notarse. La caché por `mtime`/tamaño ya evita releer los archivos antiguos.

- Con la pipe local la GUI no distingue entre «juego en pausa» y «juego cerrado» (en ambos casos,
  tras 3 s sin datos, muestra «Sin datos»).

- La tolerancia de velocidad en CVT (`límite × (1 + patinaje)`) depende de que `transmissionType ==
  'cvt'` sea fiable (ver §9).

## 7. Mejoras funcionales abiertas

1. **Indicador de calidad de datos en la GUI:** avisar cuando MoreRealistic no está presente (sin
   `longSlip`/`tireLoadKN`, el patinaje siempre es
   0 y varias puntuaciones pierden sentido).

2. **`torquePercent` por rueda no es medido:** es la carga global del motor redistribuida por peso.
   Dejarlo documentado como «reparto estimado»
   (ver `TRACCION_RUEDAS.md`).

3. **Esquema versionado del payload** (`schemaVersion`) y un contrato documentado (JSON Schema)
   compartido por Lua, backend, mock, GUI y tests (ver D13).

4. **Tests que faltan:** `server.js` (endpoints con `supertest`/`fetch`) y que el backend y
   `telemetry_source.py` produzcan la misma muestra
(D13). La GUI (`efficiency_gui.py`) no tiene tests automáticos: solo la lógica de
`efficiency_core.py`.

5. **Linting/CI:** `ruff` (Python), ESLint (backend), `luacheck` (Lua; además serviría de
   comprobación sintáctica del mod, que hoy no se puede
ejecutar aquí) y un workflow de GitHub Actions equivalente a `run_tests.bat` (la parte de la pipe
solo corre en Windows).

6. **Datos que aportaría MR y hoy no se envían:** fuerza de tiro del implemento (`mrLastForce`),
   potencia de toma de fuerza (`mrLastPtoPower`,
`mrLastNeededPtoPower`), rendimiento de cosechadora (`mrCombineLastTonsPerHourAvg`,
`mrCombineLitersPerSecondS2`), frenado
(`mrLastBrakeForce`, `mrLastEngineBrakeForce`), fricción y suelo (`mrLastFrictionCoeff`,
`mrLastGroundSubType`). Verificar en juego las
unidades de `mrLastForce` y `mrCombineLastTonsPerHourAvg` antes de usarlas. (`speedLimit` ya recoge
el recorte dinámico de velocidad de
   cosechadoras y empacadoras.)

## 8. Criterio de fuentes: MoreRealistic primero, SDK de respaldo (decidido 2026-10-22)

**Regla:** para cada dato del Lua se lee primero el valor de MR cuando `isMoreRealistic` y el campo
existe; si no, el equivalente del SDK.
Cada dato debería enviar su origen (`dataSource: "mr" | "sdk"`; **aún no existe**) para que el
análisis no mezcle valores con distinto significado.

## 9. Lo que falta aplicar de esa regla

| Dato                    | Hoy                                                                  | Fuente MR                                                                     | Acción                                                                                                                                                                                                                                                                                |
| ----------------------- | -------------------------------------------------------------------- | ----------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Transmisión CVT         | `mrCvtRatioIncRate > 0`                                              | `vehicle.mrTransmissionIsHydrostatic` y `mrTransmissionPowerRatio`            | Contrastar los dos criterios con un CVT real (la GUI deja pasar `límite × (1 + patinaje)` solo si `transmissionType == 'cvt'`, y depende de que ese criterio sea fiable). El `powerRatio` (0,8 en el MF 8570) también corregiría la potencia de pendiente de la GUI en hidrostáticas. |
| RPM eco                 | `mrMinEcoRot × 30/π`                                                 | `motor.mrMinEcoRpm` ya calculado                                              | Leer directamente, sin convertir.                                                                                                                                                                                                                                                     |
| Carga del motor         | `motorAppliedTorque / peakMotorPower` con abs/max según marcha atrás | `spec_motorized.mrEngineIsBraking`                                            | Usarlo en lugar de deducir el freno motor por el signo del par.                                                                                                                                                                                                                       |
| Tipo de trabajo         | `detectWorkType` por especialización                                 | `vehicle.mrStoreCategory`, `mrIsHeaderTrailer`, `mrPowerConsumerToolCategory` | Categoría de MR como criterio principal y la especialización del SDK de respaldo.                                                                                                                                                                                                     |
| Implemento «trabajando» | Apero bajado + velocidad                                             | `implement.mrLastForce`, `mrLastNeededPtoPower`                               | «Trabajando» cuando MR indica fuerza o potencia > umbral; respaldo `getIsWorkAreaActive`.                                                                                                                                                                                             |

Normas de implementación:

1. En el Lua, una función por dato: `local v = mrValue(); if v == nil then v = sdkValue() end`, con
   `pcall` alrededor del acceso a MR (sus campos
cambian entre versiones; hoy es 0.26.10.30, revisada el 2026-10-31: las reglas usadas por la GUI
siguen idénticas).

2. Registrar al arrancar la versión de MR detectada y qué campos faltan, una sola vez (no a 30 Hz).
3. Los campos nuevos de MR llegan con prefijo `mr` y se guardan en el `.jsonl` solo si interesan al
   análisis; añadir `schemaVersion` antes de cambiar el formato.

4. Tests: payload con MR y sin MR para cada dato nuevo; el segundo debe seguir produciendo valores
   del SDK.

## 10. Preguntas abiertas

- ¿Se retira también todo el backend Node? La GUI en modo local ya lee la pipe y graba
  (`telemetry_source.py`): cerraría D13 y casi toda la
sección 5, a cambio de perder el modo `--source http` y el simulador
(`Tests/mock_telemetry_provider.js` necesita un servidor de pipe).

- ¿Se usa `vehicleComponents` o algún otro dato «extra» desde SimHub? Si no, se puede quitar del
  mod.

- ¿`Data/efficiency_config.json` debe versionarse o es solo local? (ver §4)
- ¿Se mantiene compatibilidad sin MoreRealistic o el proyecto lo da por obligatorio? Hoy la GUI y
  varios cálculos asumen MR.

---

## Comprobado y correcto (no hace falta tocar)

- `isInVehicle=false` limpia el estado antes de grabar y `isRecording` viene del backend (única
  fuente de verdad).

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
`mrPeakPowerRpm`, `mrCvtRatioIncRate`,
  `mrIsMrVehicle`, `mrAvgDrivenWheelsSlip`.

## Plan de trabajo sugerido

| Fase                        | Contenido                                                             | Esfuerzo                 |
| --------------------------- | --------------------------------------------------------------------- | ------------------------ |
| 1. Verificar en FS25        | N17 (ya sin parpadeo), N2, N8, V1 con apero subido en marcha, transporte cargado/vacío, bajarse del vehículo; N19 y N20; limpiar `.env` | bajo (jugar y comprobar) |
| 2. Datos correctos          | N3 (con FS25)                                                         | medio                    |
| 3. Una sola verdad          | D13, D14, D5, D3, D7 (contrato y umbrales únicos)                     | medio                    |
| 4. Estabilidad en juego     | N4, L1, L3 y los residuos del Lua (V3, V6, V7, L2)                    | bajo-medio               |
| 5. Backend (si se conserva) | B12f/N11 → N12 → N13 → N14 y los menores B12d/e/g                     | medio                    |
| 6. Higiene y calidad        | §3, §4, D8, D11, D12, §7.4–§7.5                                       | bajo-medio               |
| 7. Funcionalidad            | §7.1, §7.6, §9                                                        | alto                     |
