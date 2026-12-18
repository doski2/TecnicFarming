# Mantenimiento de TecnicFarming: revisión general

**Norma:** el mantenimiento se hace de una vez, en una **revisión general** que repasa todos los temas de la lista. No
hay días fijos ni temas repartidos por la semana (así fue del 3 al 18/12/2026). El proyecto depende de piezas que
cambian sin avisar (MoreRealistic, FS25, Precision Farming) y de un Lua que solo se prueba dentro del juego.

- **Cuándo:** cuando haga falta; por ejemplo, después de varias sesiones de juego o antes de fusionar una rama. No hay
  plazo ni se acumulan revisiones atrasadas.
- **Un tema sin nada nuevo** desde la última revisión (sin sesiones nuevas, sin commits de MR…) se da por visto y se
  pasa al siguiente.
- **Lo que va por eventos**, como una actualización de MoreRealistic, se mira cuando aparece, sin esperar a la
  revisión general.
- **Los fallos se apuntan cuando aparecen**: se arreglan fuera del juego o con la partida en pausa (ver «Norma para
  cada fallo») y van al registro.

## La revisión general

| Tema | Qué se mira |
| --- | --- |
| **Fallos y salud** | Fallos vistos jugando desde la última revisión; `SHTelemetry` o `Error` en `Documents/My Games/FarmingSimulator2025/log.txt`; el último `Data/logs/validacion_*.log`; `run_tests.bat` en verde. |
| **MoreRealistic y juego** | Commits nuevos de [quadural/MoreRealistic_FS25](https://github.com/quadural/MoreRealistic_FS25/commits/main) desde la última revisión (ver «Actualización de MoreRealistic»); parche de FS25 o de Precision Farming. |
| **Telemetría (Lua y payload)** | Campos que llegan `null` o fijos en el último log de validación; `PAYLOAD_TELEMETRIA.md` y `GUIA_DATOS_TELEMETRIA.md` iguales a lo que manda el Lua; coste del Lua (nada nuevo a 30 Hz que pueda ir a 2 Hz). |
| **Eficiencia y avisos** | En la GUI: avisos que piden algo y luego lo contrario, que entran y salen sin parar, o que piden algo ya hecho; umbrales de `ec_base.py` y `ec_vivo.py` frente a las fórmulas de MR (memoria `mr-formulas-eficiencia`). |
| **Datos e histórico** | `Data/sessions` (tamaño, sesiones vacías o cortadas, `sin_campo`); histórico de cosecha (t/ha, L/t) y de siembra (dosis, coste/ha) con valores raros; `Data/efficiency_config.json`. |
| **Lo aprendido** | Estimado frente a real: autonomía, consumo por ha, curva de pedal, velocidad ideal por herramienta. Solo se ajustan números con datos suficientes (ver abajo). |
| **Orden** | Archivos de más de 600 líneas (hoy: `efficiency_gui.py`, `test_efficiency_core.py`, `SHTelemetry_Extensions.lua`, `telemetry_source.py`, `SHTelemetry.lua`); `pendiente.txt`, `ANALISIS_Y_MEJORAS.md` y este registro al día; ramas sin fusionar y pull requests. |

## Lo que va por eventos (se mira cuando aparece)

### Actualización de MoreRealistic

1. Ver el commit o la versión (`modDesc.xml`) y el `Changelog.txt`.
2. Mirar si toca algún script del que dependemos:
   - `MR_Motorized.lua`: consumo y `efficiencyFx`.
   - `MR_VehicleMotor.lua`: banda de potencia, `mrMinEcoRpm` y autocambio (`mrFindBestGearCombination`).
   - `MR_WheelsUtil.lua`: pedal en hidrostática y CVT, patinaje.
   - `MR_PowerConsumer.lua`: fuerza de tiro y potencia a la toma de fuerza por categoría de herramienta.
   - `MR_Plow.lua` y `MR_Cultivator.lua`: desgaste del apero.
   - `MR_Combine.lua`: límite de velocidad en trilla y grano con Precision Farming.
   - Además, los campos `mr*` que lee el Lua (`mrPowerBandMinRpm`, `mrPowerBandMaxRpm`, `mrMinEcoRpm`,
     `mrEngineIsBraking`…): que sigan existiendo con el mismo nombre.
3. Mirar si toca algún vehículo o apero que usamos (en `data/overriding/vehicles/`). Hoy: MF 8570 y Brantner Z 18051/2.
4. Si cambia una regla, corregir la memoria `mr-formulas-eficiencia` y, si hace falta, los `ec_*.py`.
   Las sesiones grabadas antes del cambio no se comparan con las de después sin decirlo.
5. Actualizar la copia local `MoreRealistic_FS25-main/` (git la ignora) y apuntarlo en el registro.

### Otros eventos

- **Parche de FS25 o de Precision Farming:** `log.txt` sin errores del mod en la primera sesión, y prueba corta del
  modo que más se use (cosecha, siembra o transporte).
- **Máquina o apero nuevo:** ¿lo detecta bien el tipo de trabajo (`detectWorkType`)? ¿Llegan el ancho de trabajo y el
  límite de velocidad? ¿Tiene un archivo propio en MR (`data/overriding/vehicles/`)?
- **Partida o mapa nuevo:** precio del gasoil, ajuste `fuelUsage` y dificultad económica (memoria
  `mr-formulas-eficiencia`); números de campo y superficies.
- **Cada temporada del juego:** copia de `Data/sessions` y recortar los logs de validación
  viejos.

## Norma para cada fallo

1. Arreglarlo fuera del juego, o con la partida en pausa. El Lua solo se recarga al cargar la partida: un cambio del
   Lua no se ve hasta volver a cargarla.
2. `run_tests.bat`: tiene que seguir en verde, y si el fallo se puede reproducir, con una prueba nueva que lo cubra.
3. Lo que solo se puede comprobar en el juego se apunta en `pendiente.txt`, en «PRÓXIMA SESIÓN».
4. Apuntarlo en el registro de abajo.

## Por hacer para que esto vaya solo

- Un script `Scripts/revision.py` con el informe de toda la revisión general: errores de `log.txt`, pruebas, sesiones
  nuevas, archivos largos y los commits de MR desde la última revisión
  (`gh api repos/quadural/MoreRealistic_FS25/commits?since=…`), marcando los que tocan los scripts de la lista de
  arriba.
- El Lua registra al arrancar la versión de MR (punto 2 de la sección 9 de `ANALISIS_Y_MEJORAS.md`) y la guarda en
  cada sesión, para saber con qué versión se grabó cada una.

## Registro de revisiones y fallos

| Fecha | Tema / qué | Arreglo |
| --- | --- | --- |
| 18/12 (viernes) | **Sesión de juego** (23:14-23:50): cosecha de colza con la MF 8570 en el campo 15 y transporte con el Claas Arion 470. Sin errores del mod, nulos, incoherencias ni anomalías. **Verificado:** la MF 8570 sale `hydrostatic` (991 muestras) y el remolque vacío se graba bien. **Datos:** 1,39 t en 0,82 ha (1,7 t/ha, 5,4 L/t; el 14/11, 2,0 t/ha y 4,5 L/t): poca superficie y zonas distintas, no se ajusta nada. Arion: unos 54 L/100 km con 10,5 t y 25 L/100 km vacío. **Fallo N25:** el Arion se graba siempre como `manual`: el Lua miraba `isAutomatic` de `getGearInfoToDisplay()`, que en el SDK solo es verdadero en motores sin marchas, así que `automatic` no podía salir y la GUI podía aconsejar cambiar de marcha | El Lua compara `gearShiftMode` del motor con `VehicleMotor.SHIFT_MODE_AUTOMATIC`. Las sesiones del Arion anteriores siguen grabadas como `manual`. zip de `mods` rehecho (el anterior, en `FarmingSimulator2025/SHTelemetry_respaldo_2026-12-03.zip`). En el juego: `pendiente.txt`, paso s |
| 18/12 · (sin juego) | **Revisión general** (la primera con la norma nueva). **Salud:** 206 pruebas en «OK». `log.txt` sigue siendo el del 14/11, sin errores del mod. **MR:** ningún commit desde 36ee7f9 (14/12); instalado y copia local, en 0.26.12.14. **Telemetría:** el Lua del `SHTelemetry.zip` instalado es igual que el del repo. **Avisos, datos y lo aprendido:** sin sesiones nuevas desde el 14/11 (16 archivos, 5,3 MB), nada que ajustar. **Orden:** los mismos 5 archivos de más de 600 líneas; la rama `trabajo-2026-11-20` (8 commits, subida, sin pull request) sigue sin fusionar, a la espera de probarla en el juego | El mantenimiento pasa de un tema por día a una revisión general. Retirado `fix_markdownlint.py` con su prueba y el paso 4 de `run_tests.bat`: era secundario y aún alteraba sangrías y tablas. En el juego: `pendiente.txt`, «PRÓXIMA SESIÓN» |
| 15/12 · (sin juego) | Fallos abiertos **N21** (`fix_markdownlint.py` borraba el código de los `.md`), **N23** (el historial no leía los campos 100 o superiores) y **N24** (una máquina rota, daño 1, salía con 1 % de daño) | El corrector aparta los bloques de código y los devuelve intactos; `campo_` con cualquier número de cifras; daño 1 = 100 %. Recuperados los 7 bloques vacíos de `SHTelemetry/README.md`. 6 pruebas nuevas (211 en «OK») |
| 15/12 (martes) | **MoreRealistic 0.26.12.14**: los 5 commits desde bf1f50f, incluidos [813d408](https://github.com/quadural/MoreRealistic_FS25/commit/813d408697e509ba544b9963a825dcecbf37e7d0) (13/12, «lindner Lintrac 130 + misc») y 36ee7f9 (14/12, Fendt 200 Vario). **Nos toca:** el Brantner Z 18051 pide toma de fuerza mientras sube la caja, 3 kW + 1,1 kW por tonelada de carga (unos 15 kW con 10,5 t); una vez arriba, nada. Se bascula parado y ahí no se graba ni se puntúa (menos de 3 km/h): solo se verá algo más de carga y consumo en ese momento. **No nos toca:** `strawFx` (más paja en la Claas Evion 450 y la Lexion 6900, entre otras; la MF 8570 se queda en 1 y el grano no cambia), la descarga según el ángulo de la caja (`mrAdvUnloading`; el Z 18051 no la lleva), las palas (`MR_Shovel.lua`), los carros mezcladores y, en `MR_Motorized.lua`, el consumo con el modo de potencia de pruebas (`mrMorePowerModeActive`). Autocambio, pedal, tiro y límite de velocidad, sin cambios. Los campos `mr*` que lee el Lua siguen existiendo. **Instalado:** MR 0.26.12.14 y `SHTelemetry.zip` igual que el repo. El `MoreRealistic.zip` instalado lleva dentro archivos que sobran (un `SHTelemetry.lua` y un `SHTelemetry_Extensions.lua` de marzo, `OLD.lua`…): MR no los carga | Ningún cambio en el Lua ni en los `ec_*.py`; las sesiones de antes y de después se pueden comparar. Memoria `mr-formulas-eficiencia` al día. Copia local igual que `main` (quitados 3 scripts que MR ha borrado). **N22:** `run_tests.bat` se paraba en el paso 3 por un tabulador en la ruta; corregido, 205 pruebas en «OK» |
| 3/12 · (sin juego) | Trabajo sin juego (puntos 2, 4 y 5 de la propuesta). **Carga con `powerRatio`:** MR recorta el par a `mrTransmissionPowerRatio` (0,8 en la MF 8570) mientras la máquina no está encendida (`MR_Motorized.lua`, 307-311), así que en transporte la carga nunca pasaba del 80 % y la GUI podía decir «carga baja» con el motor a tope. La idea anterior de `ANALISIS_Y_MEJORAS.md` (corregir la potencia de pendiente) partía de un error: `powerKW` ya es la potencia real. **Orden:** `efficiency_core.py` (1.611 líneas) dividido; `HARVESTING` (D8); prueba de `pick_monitor`; la carpeta vacía `Data/sessions/campo_42` | `motorLoad` sobre la potencia disponible y campo `mrPowerRatio` (se graba si es menor que 1); 6 módulos `ec_*.py` de 144 a 445 líneas y `efficiency_core.py` como fachada (102 nombres, mismas cachés); `test_efficiency_gui.py` en `run_tests.bat`; 205 pruebas en «OK». zip de `mods` rehecho otra vez. En el juego: `pendiente.txt`, paso r |
| 3/12 (jueves) | **Revisión completa** (la primera, los siete temas). **Salud:** 195 pruebas en «OK»; `log.txt` (14/11) sin errores del mod; último log de validación (14/11) sin `NULL`, `INCOHER` ni `ANOMALIA`, y todos los campos nuevos vistos. **MR:** el instalado y la copia local, en 0.26.12.02. 12 commits desde el 31/10 (cuando se comprobaron las reglas): en `MR_Motorized.lua` solo marchas atrás generadas, el consumo no cambia; `MR_VehicleMotor.lua`, autocambio (4 commits); `MR_WheelPhysics.lua`, un remolque parado en campo mojado cuesta más de arrancar (hasta +20 % de resistencia a la rodadura), más freno parado y el ABS no actúa por debajo de 0,5 m/s; `MR_PowerConsumer.lua`, empacadora-encintadora. Los 18 campos `mr*` que lee el Lua siguen existiendo. **Telemetría:** el `SHTelemetry.zip` instalado (Lua del 5 y el 7/11) no es el del repo: le faltan la siembra y la retirada de `vehicleComponents`. **Avisos:** ver la fila de abajo. **Datos:** 16 sesiones (5,3 MB), ninguna vacía; la carpeta `campo_42` está vacía; histórico de cosecha, 1 registro válido (colza, campo 15: 2,01 t/ha, 4,5 L/t); el de siembra, vacío. **Lo aprendido:** sin datos para ajustar nada. **Orden:** los mismos 6 archivos de más de 600 líneas; la rama `trabajo-2026-11-20` (3 commits, subida, sin pull request) sigue sin fusionar a la espera de probarla; `CLAUDE.md` y este archivo sin commitear; 5 archivos con CRLF que no son `.bat` (`.gitignore`, `efficiency_config.json`, `SHTelemetry_Extensions.lua`, `fix_markdownlint.py`, `pendiente.txt`); sigue la carpeta `Dashboard/backend` | zip rehecho e instalado (el anterior, en `FarmingSimulator2025/SHTelemetry_respaldo_2026-11-07.zip`); los 5 archivos, a LF, con `.gitattributes` (LF salvo `.bat`); commit de todo |
| 3/12 · (sin juego) | Transmisión: la MF 8570, hidrostática en MR (`mrTransmission isHydrostatic="true"`, en el juego `vehicle.mrTransmissionIsHydrostatic`), se graba como `automatic` (9.756 muestras): el Lua solo reconoce la CVT por `mrCvtRatioIncRate > 0`. Por eso no tiene la tolerancia de velocidad de la CVT (`efficiency_core.py`, línea 284), y la GUI le dice «sube de marcha», «baja una marcha» o «cambia a una marcha más corta», cosa que en una hidrostática o una CVT no se puede hacer | el Lua usa el criterio de `MR_WheelsUtil.lua`: `hydrostatic` si `mrTransmissionIsHydrostatic`, `cvt` si el motor no tiene marchas, y si las tiene, `automatic` o `manual`. Además, `mrCvtRatioIncRate` es un ritmo de cambio que casi siempre vale 0: solo 3 muestras salieron `cvt`. Los consejos de marcha, solo con cambio manual; con la automática, «levanta un poco el pedal (menos del 90 %)» (el autocambio nuevo de MR). La tolerancia sigue solo en CVT: la hidrostática no compensa el patinaje (`MR_WheelsUtil.lua`, 696-699 frente a 823-827). 3 pruebas nuevas (152 en «OK»); comprobar en el juego: `pendiente.txt`, paso q |
| 3/12 (jueves) | **Evento: MoreRealistic 0.26.12.02** ([commit bf1f50f](https://github.com/quadural/MoreRealistic_FS25/commit/bf1f50f1f61278072380223cc466a902631e78a7), «iseki TJW1233 + lizard mks32 + improved autoshift logic»). Toca dos scripts nuestros. **Autocambio** (`MR_VehicleMotor.lua`): ya no espera 400 ms para subir de marcha; mira la media del pedal (`mrGearboxAvgAbsAccPedal`, que se mueve un 1 % hacia el pedal en cada fotograma) y no el pedal del momento; para subir, la nueva marcha tiene que dar `0,5 + 0,08 × segundos de cambio` de la potencia actual, en lugar de 0,5 / 0,55 fijos. **Tiro y toma de fuerza** (`MR_PowerConsumer.lua`): el suelo ya trabajado y la potencia a la toma de fuerza usan ahora la categoría de la herramienta (`mrToolCategory`) antes que la de la tienda; la Kuhn BTFR 6030 y la Pöttinger Aerosem VT 5000 DD pasan a «grada rotativa» (más tiro y más toma de fuerza que antes), y la Horsch Partner 1600 FT y la Kuhn TF 1512 tocan menos el suelo (`mrFrictionScale` 0,15). Ninguna de estas máquinas sale en `Data/sessions` (solo MF 8570 y Brantner): las sesiones grabadas no cambian. El Lua no lee ninguno de los campos que cambian | memoria `mr-formulas-eficiencia` corregida (autocambio). Pendiente: actualizar la copia local `MoreRealistic_FS25-main/` (sigue en 0.26.11.26); con una sembradora de esas, el histórico de siembra de antes del 3/12 no se compara con el de después |
