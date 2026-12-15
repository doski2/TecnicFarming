# 📦 Instalación

## Requisitos

- Windows 10/11
- Python 3.10+ con tkinter (el instalador oficial lo incluye). `install.bat` lo comprueba.
- Farming Simulator 2025 con los mods **SHTelemetry** (esta carpeta, `SHTelemetry/`) y
  **MoreRealistic_FS25** (recomendado: varios cálculos de la GUI usan sus datos).

No hay paquetes que instalar. El backend Node se retiró el 2026-11-20: si te queda la carpeta
`Dashboard/`, se puede borrar.

## Primer arranque

1. Comprime el contenido de `SHTelemetry/` como `SHTelemetry.zip` y colócalo en la carpeta de mods
   de FS25 (`Documentos\My Games\FarmingSimulator2025\mods`); actívalo en la partida junto con
   MoreRealistic.
2. Ejecuta `start_eficiencia.bat` en la raíz del proyecto. La ventana se abre maximizada en el
   segundo monitor (`start_eficiencia.bat --monitor 1` para el principal; también vale la variable
   de entorno `TF_MONITOR`).
3. Entra en la partida. El mod se conecta a la pipe `\\.\pipe\SHTelemetry` que ha creado la GUI
   (reintenta cada ~10 s).

### Cómo saber que funciona

- Arriba a la izquierda: **«● FS25 en vivo»**.
- Abajo: **«● Grabando en campo N…»** al trabajar con el apero bajado, o **«● Grabando
  transporte…»** al circular a 3 km/h o más.
- Las casillas de arriba a la derecha muestran valores `auto` (campo, ancho, velocidad máxima,
  gasoil).

Si el mod del juego es anterior a los campos nuevos, esas casillas aparecen como «sin detectar» (y
no salen los paneles de cosecha o siembra): rehaz `SHTelemetry.zip` con el contenido actual de
`SHTelemetry/`, cópialo a `mods` y reinicia el juego. El zip no se actualiza solo al cambiar el repo.

## Solución de problemas

| Síntoma                           | Causa probable                                | Qué hacer                                                                   |
| --------------------------------- | --------------------------------------------- | --------------------------------------------------------------------------- |
| «Esperando a FS25»                | El mod no está activo o aún no ha reintentado | Comprueba que SHTelemetry está activo y espera ~10 s tras entrar en partida |
| «La pipe ya está en uso»          | Otra GUI abierta (o SimHub tiene la pipe)     | Cierra la otra: la pipe solo admite un servidor                             |
| La ventana sale en otro monitor   | Orden de monitores de Windows                 | `start_eficiencia.bat --monitor 1` (o 2)                                    |
| `python` no se reconoce           | Python no está en el PATH                     | Reinstala marcando «Add to PATH» o usa `py Scripts\efficiency_gui.py`       |
| Sin datos del juego, solo pruebas | —                                             | `start_with_mock.bat` (simulador)                                           |

## Validar la instalación

```bat
run_tests.bat
```

Ver **[TESTING.md](./TESTING.md)**.
