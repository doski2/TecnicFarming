# Cálculo de carga por eje

Cómo se obtienen `totalMassT`, `frontAxleLoad` y `frontAxleRatio` de cada muestra `.jsonl` a partir de
`tireLoadKN`. Hoy **solo se graban**: la GUI no los muestra ni avisa con ellos (ver §5).

## 1. De dónde sale el dato

`tireLoadKN` es la fuerza vertical (kN) que soporta cada rueda. Lo da MoreRealistic y lo captura
`captureWheelData` (`SHTelemetry_Extensions.lua`):

| Campo de MR       | Uso                                                        |
| ----------------- | ---------------------------------------------------------- |
| `mrLastTireLoadS` | El preferido: suavizado (0,99 × anterior + 0,01 × actual)  |
| `mrLastTireLoad`  | Respaldo, sin suavizar (MR anterior a 0.26.04.02)          |

Sin MoreRealistic no hay carga por rueda.

## 2. De kN a toneladas

```text
masa (t) = tireLoadKN / 9,81
```

| Rueda     | `tireLoadKN` | Masa        |
| --------- | ------------ | ----------- |
| FL        | 18,2 kN      | 1,86 t      |
| FR        | 18,5 kN      | 1,89 t      |
| RL        | 34,1 kN      | 3,48 t      |
| RR        | 34,7 kN      | 3,54 t      |
| **Total** | **105,5 kN** | **10,75 t** |

## 3. Cálculo

Lo hace el grabador, `SessionRecorder.build_sample` (`Scripts/telemetry_source.py`):

```python
front = FL + FR                  # kN
total = FL + FR + RL + RR        # kN

totalMassT     = total / 9.81    if total > 0 else totalMassT del mod (o 0)
frontAxleLoad  = front
frontAxleRatio = front / total   if total > 0 else 0.5
```

El 0,5 sin datos es un valor neutro, no una medida.

| `frontAxleRatio` | Interpretación (orientativa, tractor)                         |
| ---------------- | ------------------------------------------------------------- |
| < 0,30           | Eje delantero muy descargado: se pierde dirección             |
| 0,35–0,45        | Normal con apero trasero en campo                             |
| 0,50             | Reparto equilibrado                                           |
| > 0,55           | Eje trasero descargado: puede patinar                         |

En una cosechadora con cabezal lo normal es un valor alto: la MF 8570 ha dado entre 0,69 y 0,88.

## 4. Límites del dato

- **Solo cuenta las 4 primeras ruedas del vehículo que conduces.** Un apero suspendido entra
  entero; de un remolque o apero arrastrado solo entra lo que apoya en el enganche.
- **Hay dos `totalMassT` distintos.** El del `.jsonl` es el de este documento (peso sobre las ruedas).
  El del payload en vivo es `getTotalMass(false)` del juego (vehículo más aperos, suavizado), y es el
  que usa la GUI para la pendiente.
- **Depende de la pendiente y del movimiento:** ver la nota de
  [GUIA_DATOS_TELEMETRIA.md](../GUIA_DATOS_TELEMETRIA.md).
- **La posición de cada rueda se asume por su orden** (fallo N3 de
  [ANALISIS_Y_MEJORAS.md](./ANALISIS_Y_MEJORAS.md)): con ruedas gemelas o más de 4, el reparto puede
  salir mal.

Los contrapesos no se envían aparte: su efecto ya está en el reparto entre ejes.

## 5. Idea pendiente: avisos en la GUI

| Condición               | Aviso propuesto                                  |
| ----------------------- | ------------------------------------------------ |
| `frontAxleRatio < 0,25` | Eje delantero muy descargado: peligro de dirección |
| `frontAxleRatio < 0,30` | Considerar contrapesos delanteros                |
| `frontAxleRatio > 0,58` | Eje trasero descargado: revisar el reparto       |

Solo valdrían para tractores (una cosechadora los dispararía siempre) y conviene resolver antes N3.

---

**Última actualización:** 8 de diciembre de 2026 · Relacionado:
[TRACCION_RUEDAS.md](./TRACCION_RUEDAS.md)
