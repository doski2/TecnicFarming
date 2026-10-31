# 🌾 Dashboard Telemetría - Farming Simulator 25

Dashboard en tiempo real para monitorear rendimiento de maquinaria en FS25

![Version](https://img.shields.io/badge/version-0.1.0-blue)
![Status](https://img.shields.io/badge/status-development-yellow)
![License](https://img.shields.io/badge/license-MIT-green)

---

## 🎯 Características

- ⚡ **Telemetría en Tiempo Real** — 60 FPS datos en vivo
- 📊 **Gráficos Interactivos** — Tachómetro, consumo, RPM
- 🎨 **Interfaz Profesional** — Diseño Glassmorphism oscuro
- 📈 **Análisis de Rendimiento** — Detecta ineficiencias
- 🔧 **Datos Precisos** — Integración con MoreRealistic_FS25
- 📱 **Responsive** — Optimizado para 1080p (2ª pantalla)

---

## 🚀 Inicio Rápido

### Requisitos

- Windows 10/11
- Node.js 16+
- Python 3.10+ (opcional, para tests de análisis y `analyze_session.py`)
- Farming Simulator 2025
- SHTelemetry + MoreRealistic_FS25 (mods)

### Instalación (3 pasos)

Ver **[INSTALACION.md](./Docs/Setup/INSTALACION.md)** — resumen: `cd Dashboard/backend`, `npm
install`, `npm start`.

Luego abre en navegador:

<http://localhost:8080>

📖 **[Guía de Instalación Completa →](./Docs/Setup/INSTALACION.md)**

---

## 📚 Documentación

| Sección                                                | Descripción                             |
| ------------------------------------------------------ | --------------------------------------- |
| [Setup](./Docs/Setup/)                                 | Instalación, backend, WebSocket y tests |
| [Desarrollo](./Docs/Development/)                      | Tracción, carga de ejes, IA telemetría  |
| [Datos de telemetría](./Docs/GUIA_DATOS_TELEMETRIA.md) | Campos JSONL y flujo de grabación       |
| [Índice completo](./Docs/README.md)                    | Todas las guías disponibles             |

---

## 🧪 Testing y Validación

Suite de **43 tests** en 3 módulos (`run_tests.bat` desde la raíz).

📖 **[Guía completa de tests →](./Docs/Setup/TESTING.md)** (tabla de suites, comandos y simulador sin
juego)

---

## 📂 Estructura del Proyecto

Ver **[ESTRUCTURA_PROYECTO.md](./ESTRUCTURA_PROYECTO.md)**.

---

## 💡 Características Principales

### Tachómetro Dinámico

- RPM en tiempo real
- Líneas ECO/OPTIMAL ajustadas por carga
- Animación suave de aguja

### Monitoreo de Telemetría

- Consumo de combustible (L/h)
- Par motor (Nm)
- Carga motor (%)
- Inclinación terreno (Pitch/Roll)
- Velocidad, marcha, temperatura

### Análisis de Eficiencia

- Zona óptima de RPM basada en torque
- Zona ecológica según consumo
- Indicadores de rendimiento

### Eficiencia v2 (GUI de escritorio en Python)

`start_eficiencia.bat` abre una sola pantalla (tkinter, sin instalar nada) que responde a "¿a qué velocidad
trabajar con este vehículo, herramienta y campo?". **No necesita el backend Node**: la GUI recibe la telemetría
del mod por la Named Pipe `\\.\pipe\SHTelemetry` (el mod no cambia) y graba las sesiones en `Data/sessions`
con el mismo formato que el backend. Solo uno de los dos puede tener la pipe: si el backend ya está en marcha,
la GUI lo detecta y lee de él (`--source auto|pipe|http`).

- Puntuación 0-100 (carga, velocidad, patinaje, RPM, combustible por hectárea) y velocidad recomendada.
- Pedal del acelerador: el actual y el recomendado para la velocidad objetivo, calculado con la curva pedal→velocidad de tu historial.
- Peso e inclinación: potencia que cuesta la pendiente (m·g·sen θ·v), carga «sin pendiente» y avisos de subida/bajada (en bajada nunca recomienda acelerar).
- L/ha, ha/h, coste por hectárea y autonomía; acumulado de la sesión.
- Histórico por velocidad (desde `Data/sessions`) con la mejor velocidad que no sobrecarga ni patina.
- Protección de maquinaria: carga, temperatura, régimen, patinaje, límite del apero, desgaste, pendiente y depósito.
- Tabla vehículo × herramienta × campo.

Todo lo de la barra superior se detecta solo con el mod (casillas vacías = automático; escribir un valor lo fuerza a mano y se guarda en `Data/efficiency_config.json`):

- **Campo:** por la posición del vehículo (parcela → campo del juego). En «Auto» también decide en qué carpeta se graba.
- **Ancho de trabajo:** el de la herramienta enganchada (marcas de IA y áreas de trabajo, como la dirección automática del juego).
- **Velocidad máxima:** el límite efectivo que calcula el juego (con MoreRealistic incluye el recorte de cosechadoras y empacadoras).
- **Gasoil:** el precio que cobra el juego; si el mod no lo envía, el de tu última partida guardada (`economy.xml`) y, si no, 1,50 €/L.
- El pie de la pantalla muestra la partida leída (mapa, dificultad económica y ajuste de consumo).

Los campos nuevos del mod (`fieldId`, `workWidth`, `speedLimit`, `fuelPricePerLiter`) requieren cargar la versión actual de `SHTelemetry`. Los umbrales y las velocidades de referencia son orientativos: están en `Scripts/efficiency_core.py`.

---

## 🛠️ Stack Tecnológico

| Capa          | Tecnología                            |
| ------------- | ------------------------------------- |
| **Backend**   | Node.js + Express                     |
| **Real-time** | Socket.io (WebSocket)                 |
| **Frontend**  | HTML5 + CSS3 + Vanilla JS             |
| **Gráficos**  | SVG + gráficos históricos             |
| **Datos**     | SHTelemetry → Named Pipe              |
| **Análisis**  | Python (`analyze_session.py`)         |
| **Tests**     | Node.js test runner + Python unittest |

---

## 📊 Mi Contribución al Proyecto

### ✅ Completado

- [x] Dashboard diseño visual completo
- [x] Tachómetro SVG con dinámicas
- [x] Tarjetas de telemetría e inclinación de terreno
- [x] Backend Node.js + Socket.io + Named Pipe
- [x] Datos en tiempo real y grabación de sesiones JSONL
- [x] Análisis de sesiones y perfiles de campo (Python)
- [x] Suite de tests automatizada (43 tests)

### ⏳ En Desarrollo

- [ ] Análisis IA avanzado (TensorFlow.js)
- [ ] Optimización de payload (MessagePack)

---

## 🔧 Configuración

Ver [.env.example](./Dashboard/backend/.env.example) para todas las opciones.

**Puerto por defecto:**

- HTTP + WebSocket + frontend estático: `8080`

---

## 📈 Rendimiento

- **Actualización:** 60 FPS (16.66ms)
- **Latencia:** ~50ms (WebSocket)
- **Bundle:** ~450KB (con deps)
- **CPU:** <5% (idle mode)

---

## 🐛 Solucionar Problemas

### Dashboard no muestra datos

1. Abre DevTools (F12)
2. Ve a Console
3. Revisa errores de WebSocket

### SHTelemetry no se conecta

1. Confirma mod **SHTelemetry** activo en FS25
2. Verifica Named Pipe: `\\.\pipe\SHTelemetry`
3. Reinicia el servidor backend
4. Alternativa de prueba: `node Tests\mock_telemetry_provider.js`

📖 **[Guía de tests →](./Docs/Setup/TESTING.md)** · **[Backend →](./Docs/Setup/GUIA_BACKEND.md)**

---

## 📝 Licencia

MIT License — Ver LICENSE.md para detalles.

---

## 👤 Autor

Dashboard desarrollado para optimizar análisis de rendimiento en Farming Simulator 25.

---

## 🙋 Soporte

¿Preguntas o sugerencias?

- 📖 Lee la [documentación](./Docs/)
- 🐛 Abre un issue
- 💬 Crea una discusión

---

**Última actualización:** 13 de junio de 2026
**Estado:** En desarrollo activo 🚀
