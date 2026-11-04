# 🌾 TecnicFarming — Eficiencia de trabajo en Farming Simulator 25

GUI de escritorio (Python) que responde, para cada vehículo, herramienta y campo: **¿a qué velocidad
trabajar o circular para gastar lo
mínimo de combustible sin sobrecargar el motor ni pasarse de lo que aguanta el apero?**

![Version](https://img.shields.io/badge/version-0.2.0-blue)
![Status](https://img.shields.io/badge/status-development-yellow)
![License](https://img.shields.io/badge/license-MIT-green)

> El dashboard web (HTML/JS) se retiró el 2026-10-31. Sigue en el historial de git: `git log
> --diff-filter=D -- Dashboard/frontend`.

---

## 🚀 Inicio rápido

### Requisitos

- Windows 10/11
- Python 3.10+ con tkinter (viene con el instalador oficial; **no hay que instalar paquetes**)
- Farming Simulator 2025 con los mods **SHTelemetry** y **MoreRealistic_FS25**
- Node.js 21+ solo si quieres el backend (opcional, ver abajo)

### Uso

1. Copia `SHTelemetry/` a la carpeta de mods de FS25 y actívalo (junto con MoreRealistic).
2. Ejecuta **`start_eficiencia.bat`**. La GUI crea la Named Pipe `\\.\pipe\SHTelemetry`, el mod se

   conecta solo (puede tardar ~10 s) y
   empieza a grabar las sesiones en `Data/sessions`. Además escribe un log de validación del mod
   en `Data/logs/validacion_<fecha>.log` (se conservan los 20 últimos; `TF_VALIDATION_LOG=0` lo desactiva).

Detalle en **[INSTALACION.md](./Docs/Setup/INSTALACION.md)**.

### Backend Node (opcional)

`start.bat` arranca el backend (`Dashboard/backend`) y abre la GUI conectada a él. El backend hace
lo mismo que la GUI en modo local
(leer la pipe y grabar sesiones) y además sirve el último payload por HTTP
(`/api/telemetry/current`). **Solo un programa puede tener la
pipe**: GUI en modo local**o** backend. La GUI lo detecta sola (`--source auto|pipe|http`).

---

## 🖥️ La GUI de eficiencia

`Scripts/efficiency_gui.py` (tkinter, sin instalar nada) en una sola pantalla:

- Puntuación 0-100 (carga, velocidad, patinaje, RPM, combustible por hectárea) y velocidad

  recomendada.

- Pedal del acelerador: el actual y el recomendado para la velocidad objetivo, calculado con la

  curva pedal→velocidad de tu historial.

- Peso e inclinación: potencia que cuesta la pendiente (m·g·sen θ·v), carga «sin pendiente» y avisos

  de subida/bajada (en bajada nunca
  recomienda acelerar).

- L/ha, ha/h, coste por hectárea y autonomía; acumulado de la sesión.
- Histórico por velocidad (desde `Data/sessions`) con la mejor velocidad que no sobrecarga ni

  patina.

- Protección de maquinaria: carga, temperatura, régimen (con el sobreconsumo de MR), patinaje,

  límite del apero, desgaste, pendiente
  y depósito.

- Tabla vehículo × herramienta × campo.
- **Transporte (vacío y cargado):** al circular sin trabajar (a partir de 3 km/h, también con el

  apero subido de camino al campo) se
graba aparte, en `sin_campo`, con la carga que llevan el vehículo y sus remolques. La GUI cambia a
L/100 km, autonomía en km y
distancia de la sesión, y recomienda la velocidad más económica **para el estado de carga actual**
comparándola con la del otro estado
(por ejemplo «vacío ~40 km/h · cargado ~28 km/h»), respetando el límite del remolque y sin acelerar
en bajada.

Todo lo de la barra superior se detecta solo con el mod (casillas vacías = automático; escribir un
valor lo fuerza a mano y se guarda en
`Data/efficiency_config.json`):

- **Campo:** por la posición del vehículo (parcela → campo del juego). En «Auto» también decide en

  qué carpeta se graba.

- **Ancho de trabajo:** el de la herramienta enganchada (marcas de IA y áreas de trabajo, como la

  dirección automática del juego).

- **Velocidad máxima:** el límite efectivo que calcula el juego (con MoreRealistic incluye el

  recorte de cosechadoras y empacadoras).

- **Gasoil:** el precio que cobra el juego; si el mod no lo envía, el de tu última partida guardada

  (`economy.xml`) y, si no, 1,50 €/L.

- El pie de la pantalla muestra la partida leída (mapa, dificultad económica y ajuste de consumo).

Los campos nuevos del mod (`fieldId`, `workWidth`, `speedLimit`, `fuelPricePerLiter`, `cargo*`)
requieren cargar la versión actual de
`SHTelemetry`. Los umbrales y las velocidades de referencia son orientativos: están en
`Scripts/efficiency_core.py`.

---

## 📚 Documentación

| Sección                                                | Descripción                                     |
| ------------------------------------------------------ | ----------------------------------------------- |
| [Setup](./Docs/Setup/)                                 | Instalación, backend, payload, tests            |
| [Desarrollo](./Docs/Development/)                      | Tracción, carga de ejes, IA, pendientes         |
| [Datos de telemetría](./Docs/GUIA_DATOS_TELEMETRIA.md) | Campos del mod y del `.jsonl`                   |
| [Estructura](./ESTRUCTURA_PROYECTO.md)                 | Carpetas y flujo de datos                       |
| [Índice completo](./Docs/README.md)                    | Todas las guías                                 |

---

## 🧪 Tests

`run_tests.bat` desde la raíz: backend (Node) y Python (eficiencia y fuente local). Ver
**[TESTING.md](./Docs/Setup/TESTING.md)**. Para probar sin juego: `start_with_mock.bat` (backend +
simulador + GUI).

---

## 🛠️ Stack

| Capa          | Tecnología                                          |
| ------------- | --------------------------------------------------- |
| **GUI**       | Python 3 + tkinter (solo biblioteca estándar)       |
| **Datos**     | Mod SHTelemetry (Lua) → Named Pipe de Windows       |
| **Grabación** | JSON Lines en `Data/sessions` (GUI local o backend) |
| **Backend**   | Node.js + Express (opcional)                        |
| **Tests**     | Node.js test runner + Python unittest               |

---

## 🐛 Solucionar problemas

- **La GUI dice «Esperando a FS25»:** confirma que SHTelemetry está activo y que has entrado en

  partida; el mod reintenta la conexión
  cada ~10 s.

- **«La pipe ya está en uso»:** otro programa (normalmente el backend) la tiene. Cierra uno de los

  dos o deja que la GUI lea del backend
  (`--source http`).

- **Sin datos en modo backend:** abre `http://127.0.0.1:8080/api/telemetry/current` y mira

  `Dashboard/backend/logs/`.

- **Probar sin el juego:** `start_with_mock.bat`.

---

## 📝 Licencia

MIT License.

**Última actualización:** 31 de octubre de 2026 · **Estado:** en desarrollo activo
