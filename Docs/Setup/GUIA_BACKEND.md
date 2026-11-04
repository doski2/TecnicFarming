# 📝 Backend Node.js (opcional)

La GUI de escritorio no necesita el backend: en modo local ella misma crea la pipe y graba. El
backend sigue disponible como alternativa
(lee la pipe, graba las sesiones y sirve el último payload por HTTP). **Solo un programa puede tener
la Named Pipe.**

## Arranque

```bat
```

También a mano: `cd Dashboard\backend` y `npm start`. Deberías ver `✓ Servidor escuchando en Named
Pipe` y
`✓ HTTP escuchando en: http://127.0.0.1:8080`.

## Configuración (`Dashboard/backend/.env`)

| Variable              | Por defecto                | Descripción                                          |
| --------------------- | -------------------------- | ---------------------------------------------------- |
| `SOCKET_IO_PORT`      | `8080`                     | Puerto HTTP (nombre heredado; ya no hay Socket.io)   |
| `HOST`                | `127.0.0.1`                | Interfaz (solo local por defecto)                    |
| `NAMED_PIPE_NAME`     | `SHTelemetry`              | Nombre de la pipe (el mod usa `SHTelemetry`)         |
| `UPDATE_FREQUENCY_MS` | `33` (≈30 Hz, como el mod) | Frecuencia de emisión                                |

## API

| Ruta                     | Método | Descripción                                             |
| ------------------------ | ------ | ------------------------------------------------------- |
| `/`                      | GET    | Texto que indica dónde está la interfaz                 |
| `/api/health`            | GET    | Estado del servidor                                     |
| `/api/config`            | GET    | Frecuencia de emisión                                   |
| `/api/telemetry/status`  | GET    | Estado de la pipe y del vehículo actual                 |
| `/api/telemetry/current` | GET    | Último payload completo (lo usa la GUI en modo backend) |

El campo de grabación es siempre el que detecta el mod por la posición del vehículo. El contrato del
payload está en
[PAYLOAD_TELEMETRIA.md](./PAYLOAD_TELEMETRIA.md).

## Logs

`Dashboard/backend/logs/debug.log` (el anterior pasa a `debug.prev.log` al arrancar).

## Solución de problemas

- **«Port already in use»:** hay otro backend en el 8080. Ejecuta `stop_dashboard.bat`.
- **«Named Pipe no disponible (EADDRINUSE)»:** otro programa (la GUI en modo local, otra copia del

  backend) tiene la pipe.

- **El backend espera datos:** activa SHTelemetry en FS25 y entra en partida, o usa el simulador:

  `node Tests\mock_telemetry_provider.js`.

- **`npm: command not found`:** instala Node.js desde <https://nodejs.org/>.

## Tests del backend

```bat
```

Valida parseo JSON, EMA de masa, chunks parciales, mapeo de tracción y la grabación (trabajo y
transporte). Ver
**[TESTING.md](./TESTING.md)**.
