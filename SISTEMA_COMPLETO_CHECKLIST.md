# 🎯 Checklist — validación del sistema

Marca cada punto para comprobar que todo está bien configurado.

## ✅ Instalación

- [ ] Python 3.10+ con tkinter (`python -c "import tkinter"` sin errores)
- [ ] (Opcional, backend) Node.js 21+ y `install.bat` completado sin errores

## ✅ Mods de FS25

- [ ] SHTelemetry activado (versión actual: envía `fieldId`, `workWidth`, `speedLimit`, `fuelPricePerLiter`, `cargo*`)
- [ ] MoreRealistic_FS25 activado
- [ ] Partida cargada y dentro de un vehículo

## ✅ GUI de eficiencia

- [ ] `start_eficiencia.bat` abre la ventana sin errores
- [ ] Arriba: «● FS25 en vivo · local» (o «· backend» si usas `start.bat`)
- [ ] Vehículo, herramienta y tipo de trabajo aparecen en la barra superior
- [ ] Las casillas muestran `auto`: campo, ancho, velocidad máxima y gasoil
- [ ] Al trabajar con el apero bajado, el pie dice «● Grabando en campo N…» y crece el contador de muestras
- [ ] Al circular a 3 km/h o más sin trabajar, el pie dice «● Grabando transporte vacío/cargado…»
- [ ] Al cargar un remolque, la barra superior pasa a «Transporte · cargado N %»
- [ ] Aparecen archivos nuevos en `Data/sessions/` (`campo_N/` o `sin_campo/`, este último con `*_TRANSPORT.jsonl`)

## ✅ Backend (solo si lo usas)

- [ ] `start.bat` arranca el backend y no hay errores en su consola
- [ ] `http://127.0.0.1:8080/api/health` responde `OK`
- [ ] `http://127.0.0.1:8080/api/telemetry/current` devuelve datos del vehículo
- [ ] Logs en `Dashboard/backend/logs/` sin errores
- [ ] Recuerda: solo un programa puede tener la pipe (GUI local **o** backend)

## ✅ Tests

```bat
run_tests.bat
```

- [ ] Backend (`npm test`) — 37 tests
- [ ] Eficiencia — 117 tests
- [ ] Fuente local (pipe) — 26 tests

Detalle: [Docs/Setup/TESTING.md](./Docs/Setup/TESTING.md).

## 🐛 Si hay problemas

- [ ] Revisa el pie de la GUI: indica por qué no hay datos o por qué no graba
- [ ] Revisa `Dashboard/backend/logs/` si usas el backend
- [ ] Comprueba que SHTelemetry y MoreRealistic están activos y que has entrado en partida
