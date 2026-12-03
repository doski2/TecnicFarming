# 🌾 TecnicFarming — Eficiencia de trabajo en Farming Simulator 25

GUI de escritorio (Python) que responde, para cada vehículo, herramienta y campo: **¿a qué velocidad
trabajar o circular para gastar lo mínimo de combustible sin sobrecargar el motor ni pasarse de lo
que aguanta el apero?** Además tiene un modo cosechadora (rendimiento, L/t) y un modo siembra (dosis
real de semilla y abono, y si llega para acabar el campo).

![Version](https://img.shields.io/badge/version-0.3.0-blue)
![Status](https://img.shields.io/badge/status-development-yellow)
![License](https://img.shields.io/badge/license-MIT-green)

> Retirados: el dashboard web (2026-10-31) y el backend Node (2026-11-20). Siguen en el historial de
> git: `git log --diff-filter=D -- Dashboard`.

---

## 🚀 Inicio rápido

### Requisitos

- Windows 10/11
- Python 3.10+ con tkinter (viene con el instalador oficial; **no hay que instalar paquetes**)
- Farming Simulator 2025 con los mods **SHTelemetry** y **MoreRealistic_FS25**

### Uso

1. Copia `SHTelemetry/` a la carpeta de mods de FS25 y actívalo (junto con MoreRealistic).
2. Ejecuta **`start_eficiencia.bat`**. La ventana se abre maximizada en el **segundo monitor** (si
   no hay, en el principal; `--monitor 1` o la variable `TF_MONITOR=1` la llevan al principal).
3. La GUI crea la Named Pipe `\\.\pipe\SHTelemetry`; el mod se conecta solo (puede tardar ~10 s) y
   la GUI empieza a grabar las sesiones en `Data/sessions`. También escribe un log de validación del
   mod en `Data/logs/validacion_<fecha>.log` (se conservan los 20 últimos; `TF_VALIDATION_LOG=0` lo
   desactiva).

**Sin el juego:** `start_with_mock.bat [ciclo|siembra|trabajo|cosecha|transporte]` abre la GUI y un
simulador del mod. Lo simulado se ve, pero no se graba.

Detalle en **[INSTALACION.md](./Docs/Setup/INSTALACION.md)**.

---

## 🖥️ La GUI de eficiencia

`Scripts/efficiency_gui.py` (tkinter, sin instalar nada) en una sola pantalla:

- Puntuación 0-100 (carga, velocidad, patinaje, RPM, combustible por hectárea) y velocidad
  recomendada.
- Pedal del acelerador: el actual y el recomendado para la velocidad objetivo, calculado con la
  curva pedal→velocidad de tu historial.
- Peso e inclinación: potencia que cuesta la pendiente (m·g·sen θ·v), carga «sin pendiente» y avisos
  de subida y bajada (en bajada nunca recomienda acelerar).
- L/ha, ha/h, coste por hectárea y autonomía; acumulado de la sesión.
- Histórico por velocidad (desde `Data/sessions`) con la mejor velocidad que no sobrecarga ni patina.
- Protección de maquinaria: carga, temperatura, régimen (con el sobreconsumo de MR), patinaje,
  límite del apero, desgaste, pendiente y depósito.
- Tabla vehículo × herramienta × campo.
- **Transporte (vacío y cargado):** al circular sin trabajar (a partir de 3 km/h) se graba aparte,
  en `sin_campo`. La GUI cambia a L/100 km y recomienda la velocidad más económica para el estado
  de carga actual, comparándola con la del otro estado.
- **Modo cosechadora** (con depósito de grano): caudal t/h, rendimiento t/ha frente al histórico del
  campo y cultivo, L/ha, L/t, «tolva llena en», % de tiempo trillando.
- **Modo siembra** (con sembradora): dosis real de semilla medida con lo que baja la tolva (con
  Precision Farming cambia por zonas) frente al histórico y a la nominal del juego; hectáreas y
  minutos de semilla y de abono que quedan; aviso si **no llega para acabar el campo**; coste por
  hectárea (semilla + abono + gasoil).

Todo lo de la barra superior se detecta solo con el mod (casillas vacías = automático; escribir un
valor lo fuerza a mano y se guarda en `Data/efficiency_config.json`):

- **Campo:** por la posición del vehículo (parcela → campo del juego). En «Auto» también decide en
  qué carpeta se graba.
- **Ancho de trabajo:** el de la herramienta enganchada (marcas de IA y áreas de trabajo).
- **Velocidad máxima:** el límite efectivo que calcula el juego (con MoreRealistic incluye el
  recorte de cosechadoras y empacadoras).
- **Gasoil:** el precio que cobra el juego; si el mod no lo envía, el de tu última partida guardada
  (`economy.xml`) y, si no, 1,50 €/L.

Los umbrales y las velocidades de referencia son orientativos: están en `Scripts/ec_base.py` (los reexporta `efficiency_core.py`).

---

## 📚 Documentación

| Sección                                                | Descripción                             |
| ------------------------------------------------------ | --------------------------------------- |
| [Setup](./Docs/Setup/)                                 | Instalación, payload, tests             |
| [Desarrollo](./Docs/Development/)                      | Tracción, carga de ejes, IA, pendientes |
| [Datos de telemetría](./Docs/GUIA_DATOS_TELEMETRIA.md) | Campos del mod y del `.jsonl`           |
| [Estructura](./ESTRUCTURA_PROYECTO.md)                 | Carpetas y flujo de datos               |
| [Índice completo](./Docs/README.md)                    | Todas las guías                         |

---

## 🧪 Tests

`run_tests.bat` desde la raíz (Python: eficiencia, cosecha, siembra y fuente local). Ver
**[TESTING.md](./Docs/Setup/TESTING.md)**.

---

## 🛠️ Stack

| Capa          | Tecnología                                    |
| ------------- | --------------------------------------------- |
| **GUI**       | Python 3 + tkinter (solo biblioteca estándar) |
| **Datos**     | Mod SHTelemetry (Lua) → Named Pipe de Windows |
| **Grabación** | JSON Lines en `Data/sessions` (la GUI)        |
| **Tests**     | Python unittest                               |

---

## 🐛 Solucionar problemas

- **La GUI dice «Esperando a FS25»:** confirma que SHTelemetry está activo y que has entrado en
  partida; el mod reintenta la conexión cada ~10 s.
- **«La pipe ya está en uso»:** hay otra GUI abierta (o SimHub tiene la pipe). Solo puede haber un
  servidor de la pipe: cierra el otro.
- **La ventana sale en el monitor equivocado:** `start_eficiencia.bat --monitor 1` (o 2).
- **Probar sin el juego:** `start_with_mock.bat`.

---

## 📝 Licencia

MIT License.

**Última actualización:** 20 de noviembre de 2026 · **Estado:** en desarrollo activo
