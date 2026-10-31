# 🔌 Payload de telemetría

Contrato del objeto que consume la GUI. Lo producen dos implementaciones equivalentes:

- **Modo backend:** `TelemetryService.toClientPayload()` (`Dashboard/backend/src/services/telemetry.js`), servido en
  `GET http://127.0.0.1:8080/api/telemetry/current`.
- **Modo local:** `Normalizer.payload()` (`Scripts/telemetry_source.py`), sin pasar por el backend.

El dashboard web y Socket.io que antes lo emitían se retiraron el 2026-10-31. El mod envía además muchos campos en bruto que el payload
conserva; los campos de contexto añadidos (campo, ancho, precio, carga…) están en
[GUIA_DATOS_TELEMETRIA.md](../GUIA_DATOS_TELEMETRIA.md).

---

## Campos principales

| Campo                  | Origen interno (`currentData`) | Tipo    | Descripción                    |
| ---------------------- | ------------------------------ | ------- | ------------------------------ |
| `engineSpeed`          | `rpm`                          | number  | RPM del motor                  |
| `motorLoad`            | `engineLoad`                   | number  | Carga motor 0–100 % (potencia / potencia pico con MR) |
| `motorTorque`          | `torque`                       | number  | Par motor (Nm)                 |
| `fuelUsagePerHour`     | `consumption`                  | number  | Consumo L/h                    |
| `motorTemperature`     | `temperature`                  | number  | °C                             |
| `fuelPercentage`       | `fuelLevel`                    | number  | % depósito                     |
| `fuelLiters`           | `fuelLiters`                   | number  | Litros en el depósito          |
| `currentGear`          | `gear`                         | string  | Marcha (ej. `6F`)              |
| `powerHP`              | `powerKW × 1.35962`            | number  | Potencia calculada             |
| `speed`                | `speed`                        | number  | km/h                           |
| `accelerator`          | `accelerator`                  | number  | Pedal 0–100 %                  |
| `pitch` / `roll`       | idem                           | number  | Inclinación (°); `pitch` > 0 = subiendo |
| `workType` / `cropType`| idem                           | string  | Trabajo y cultivo              |
| `wheelTraction`        | normalizado a 4 ruedas         | array   | FL, FR, RL, RR                 |
| `mrAvgDrivenWheelsSlip`| `mrAvgDrivenWheelsSlip`        | number  | Patinaje medio de ruedas motrices (0–1) |
| `isRealData`           | estado pipe                    | boolean | `true` si FS25 está conectado  |
| `isConnected`          | estado pipe                    | boolean | Pipe activa                    |
| `isRecording`          | `recordKind`                   | boolean | Se está grabando (trabajo o transporte) |
| `timestamp`            | `Date.now()`                   | number  | ms epoch                       |

El objeto incluye **también** los nombres internos (`rpm`, `engineLoad`, `consumption`, …) para compatibilidad y depuración.

### Ejemplo

```json
{
  "rpm": 1850,
  "engineSpeed": 1850,
  "engineLoad": 72.5,
  "motorLoad": 72.5,
  "consumption": 14.2,
  "fuelUsagePerHour": 14.2,
  "torque": 420,
  "motorTorque": 420,
  "speed": 12.4,
  "gear": "6F",
  "currentGear": "6F",
  "vehicleName": "Fendt 724",
  "workType": "HARVESTER",
  "cropType": "WHEAT",
  "implementLowered": true,
  "wheelTraction": [
    { "position": "FL", "torquePercent": 25, "slip": 0.02, "tireLoadKN": 28 }
  ],
  "mrPowerBandMinRpm": 1200,
  "mrPowerBandMaxRpm": 1800,
  "mrPeakPowerRpm": 1700,
  "totalMassT": 12.4,
  "fieldId": 13,
  "workWidth": 9.1,
  "speedLimit": 12.0,
  "isRealData": true,
  "isConnected": true,
  "timestamp": 1718200000000
}
```

### `wheelTraction[]` (siempre 4 elementos)

| Campo           | Tipo    | Descripción              |
| --------------- | ------- | ------------------------ |
| `position`      | string  | `FL`, `FR`, `RL`, `RR`   |
| `motorized`     | boolean | Rueda motriz             |
| `torquePercent` | number  | % par repartido (estimado, no medido) |
| `slip`          | number  | Patinaje                 |
| `tireLoadKN`    | number? | Carga neumático (kN)     |
| `longSlip`      | number? | Slip longitudinal        |
| `latSlip`       | number? | Slip lateral             |
| `groundType`    | string? | Tipo de suelo            |

---

## Valores típicos y de alarma

| Campo                     | Rango típico | Alarma | Referencia           |
| ------------------------- | ------------ | ------ | -------------------- |
| `engineSpeed`             | 0–3000 RPM   | >2800  | Redline              |
| `fuelUsagePerHour`        | 5–45 L/h     | >40    | Consumo muy alto     |
| `motorTorque`             | 500–2000 Nm  | <300   | Par bajo             |
| `motorLoad`               | 20–90 %      | >95 %  | Sobrecarga           |
| `speed`                   | 0–60 km/h    | >55    | Velocidad alta       |
| `motorTemperature`        | 80–110 °C    | >115   | Sobrecalentamiento   |
| `fuelPercentage`          | 0–100 %      | <5 %   | Depósito casi vacío  |
| `pitch`                   | −15 a +15 °  | >±12 ° | Pendiente peligrosa  |
| `mrAvgDrivenWheelsSlip`   | 0–3 %        | >5 %   | Patinaje excesivo    |

La GUI usa sus propios umbrales (`Scripts/efficiency_core.py`), más ajustados al vehículo y a la herramienta.

---

## Frecuencia

El mod escribe ~30 muestras por segundo en la pipe. En modo backend, `UPDATE_FREQUENCY_MS` (por defecto 33 ms) fija cada cuánto se
refresca el estado que sirve `/api/telemetry/current`; la GUI lo consulta cada 250 ms.

## Documentación relacionada

- [INSTALACION.md](./INSTALACION.md) — instalación
- [GUIA_BACKEND.md](./GUIA_BACKEND.md) — backend y logs
- [GUIA_DATOS_TELEMETRIA.md](../GUIA_DATOS_TELEMETRIA.md) — campos del mod y del `.jsonl`
- [SHTelemetry/README.md](../../SHTelemetry/README.md) — mod Lua y variables capturadas
- [TESTING.md](./TESTING.md) — tests y simulador sin juego
