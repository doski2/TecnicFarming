# 📦 Instalación

## Requisitos

- Windows 10/11
- Python 3.10+ con tkinter (el instalador oficial lo incluye). Comprobación: `python -c "import

  tkinter"` no debe dar error.

- Farming Simulator 2025 con los mods **SHTelemetry** (esta carpeta, `SHTelemetry/`) y

  **MoreRealistic_FS25** (recomendado: varios
  cálculos de la GUI usan sus datos).

- Node.js 21+ **solo** si quieres el backend opcional.

No hay paquetes que instalar para la GUI.

## Primer arranque (GUI, sin backend)

1. Comprime el contenido de `SHTelemetry/` como `SHTelemetry.zip` y colócalo en la carpeta de mods

   de FS25
(`Documentos\My Games\FarmingSimulator2025\mods`); actívalo en la partida junto con MoreRealistic.

2. Ejecuta `start_eficiencia.bat` en la raíz del proyecto.
3. Entra en la partida. El mod se conecta a la pipe `\\.\pipe\SHTelemetry` que ha creado la GUI

   (reintenta cada ~10 s).

### Cómo saber que funciona

- Arriba a la izquierda: **«● FS25 en vivo · local»**.
- Abajo: **«● Grabando en campo N…»** al trabajar con el apero bajado, o **«● Grabando

  transporte…»** al circular a 3 km/h o más.

- Las casillas de arriba a la derecha muestran valores `auto` (campo, ancho, velocidad máxima,

  gasoil).

Si el mod del juego es anterior a los campos nuevos (`fieldId`, `workWidth`, `speedLimit`,
`fuelPricePerLiter`, `cargo*`), esas casillas
aparecen como «sin detectar»: vuelve a copiar `SHTelemetry/` y reinicia el juego.

## Backend Node (opcional)

El backend hace lo mismo que la GUI en modo local (leer la pipe y grabar) y sirve el último payload
por HTTP. **Solo un programa puede tener la
pipe.**

1. `install.bat` (instala las dependencias en `Dashboard/backend` y crea el `.env`).
2. `start.bat` arranca el backend y abre la GUI conectada a él (`--source http`).

Variables del `.env` que lee el código (`Dashboard/backend/.env.example`): `SOCKET_IO_PORT` (8080),
`HOST` (127.0.0.1),
`NAMED_PIPE_NAME` (SHTelemetry), `UPDATE_FREQUENCY_MS` (recomendado `33`).

## Solución de problemas

| Síntoma                           | Causa probable                                    | Qué hacer                                                                   |
| --------------------------------- | ------------------------------------------------- | --------------------------------------------------------------------------- |
| «Esperando a FS25»                | El mod no está activo o aún no ha reintentado     | Comprueba que SHTelemetry está activo y espera ~10 s tras entrar en partida |
| «La pipe ya está en uso»          | El backend (u otra copia de la GUI) tiene la pipe | Cierra uno de los dos, o abre la GUI con `--source http`                    |
| «Sin datos · backend»             | El backend no responde                            | Abre `http://127.0.0.1:8080/api/health` y revisa `Dashboard/backend/logs/`  |
| `python` no se reconoce           | Python no está en el PATH                         | Reinstala marcando «Add to PATH» o usa `py Scripts\efficiency_gui.py`       |
| Sin datos del juego, solo pruebas | —                                                 | `start_with_mock.bat` (simulador)                                           |

## Validar la instalación

```bat
```

Ver **[TESTING.md](./TESTING.md)**.
