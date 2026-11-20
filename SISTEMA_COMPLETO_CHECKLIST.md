# 🎯 Checklist — validación del sistema

Marca cada punto para comprobar que todo está bien configurado.

## ✅ Instalación

- [ ] Python 3.10+ con tkinter (`install.bat` lo comprueba)

## ✅ Mods de FS25

- [ ] SHTelemetry activado (versión actual: envía `fieldId`, `fieldAreaHa`, `workWidth`,
  `speedLimit`, `fuelPricePerLiter`, `cargo*`, `tank*`, `seed*`, `fert*`)
- [ ] MoreRealistic_FS25 activado
- [ ] Partida cargada y dentro de un vehículo

## ✅ GUI de eficiencia

- [ ] `start_eficiencia.bat` abre la ventana maximizada en el segundo monitor
- [ ] Arriba: «● FS25 en vivo»
- [ ] Vehículo, herramienta y tipo de trabajo aparecen en la barra superior
- [ ] Las casillas muestran `auto`: campo, ancho, velocidad máxima y gasoil
- [ ] Al trabajar con el apero bajado, el pie dice «● Grabando en campo N…» y crece el contador
- [ ] Al circular a 3 km/h o más sin trabajar, el pie dice «● Grabando transporte vacío/cargado…»
- [ ] Al cargar un remolque, la barra superior pasa a «Transporte · cargado N %»
- [ ] Con una cosechadora, el panel de la derecha pasa a «Cosecha»
- [ ] Con una sembradora, el panel de la derecha pasa a «Siembra» (semilla, dosis, «semilla para»)
- [ ] Aparecen archivos nuevos en `Data/sessions/` (`campo_N/` o `sin_campo/`)

## ✅ Tests

```bat
run_tests.bat
```

- [ ] Eficiencia, cosecha y siembra (`test_efficiency_core.py`)
- [ ] Fuente local: pipe, normalización y grabación (`test_telemetry_source.py`)

Detalle: [Docs/Setup/TESTING.md](./Docs/Setup/TESTING.md).

## 🐛 Si hay problemas

- [ ] Revisa el pie de la GUI: indica por qué no hay datos o por qué no graba
- [ ] Revisa el último `Data/logs/validacion_*.log`
- [ ] Comprueba que SHTelemetry y MoreRealistic están activos y que has entrado en partida
- [ ] Solo una GUI abierta (la pipe admite un único servidor)
