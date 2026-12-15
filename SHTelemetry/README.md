# SHTelemetry - Mod de Telemetría para Farming Simulator 2025

## 📋 Descripción

SHTelemetry es un mod para Farming Simulator 2025 que captura datos de telemetría en tiempo real del
vehículo y los envía a través de una Named Pipe (Windows) a la GUI de eficiencia
(`start_eficiencia.bat`), que los analiza y graba. El backend Node.js que hacía de intermediario se
retiró el 2026-11-20.

**Versión actual:** 2.2
**Estado:** ✅ Producción
**Compatibilidad:** FS 2025, Windows 7+

## 🎯 Características

### Datos capturados automáticamente

- ✅ Velocidad (m/s y km/h)
- ✅ RPM del motor
- ✅ Marcha actual
- ✅ Nivel de combustible
- ✅ Temperatura del motor
- ✅ Daño del vehículo
- ✅ Estado de luces (intermitentes, balizas)
- ✅ Control de crucero
- ✅ Posición XYZ
- ✅ Rotación XYZ
- ✅ Tiempo de operación

### Soporte para mods adicionales

- ✅ **MoreRealistic_FS25**: Consumo, desgaste, temperaturas
- ✅ Extensible a otros mods

## 📁 Estructura de archivos

```text
SHTelemetry/
├── modDesc.xml                    ← Manifiesto del mod
├── SHTelemetry.lua                ← Lógica principal (Lua)
├── SHTelemetry_Extensions.lua     ← Capturas extendidas (v2.2+)
└── simhub.dds                     ← Icono del mod
```

## 🚀 Instalación

1. **Descarga el mod**

   ```text
   Comprimir el contenido de SHTelemetry/ como SHTelemetry.zip (modDesc.xml en la raíz del zip) y copiarlo en:
   C:\Users\[Usuario]\Documents\My Games\FarmingSimulator2025\mods\
   ```

2. **Inicia Farming Simulator 2025**

3. **Activa el mod** en el gestor de mods

4. **Inicia la GUI** (crea la pipe y recibe los datos)

   ```bat
   start_eficiencia.bat
   ```

   Solo puede haber un programa escuchando en la pipe (la GUI).

## 📊 Cómo funciona

### Flujo de datos

```text
Juego (FS25)
    ↓ (Lua: SHTelemetry.lua + SHTelemetry_Extensions.lua)
Named Pipe: \\.\pipe\SHTelemetry
    ↓ (JSON línea por línea)
GUI de escritorio (telemetry_source.py)
    ↓
Pantalla de eficiencia en vivo + grabación JSONL en Data/sessions
```

### Ciclo de captura

1. **Cada 33 ms** (~30 Hz) el mod captura datos del vehículo
2. **Serializa** a JSON
3. **Envía** a Named Pipe
4. **La GUI lee** la línea y la normaliza
5. **La GUI calcula y dibuja**, y graba la muestra cada segundo

## 🔧 Configuración

### archivo: `modDesc.xml`

```xml
<?xml version="1.0" encoding="utf-8" standalone="no" ?>
<modDesc descVersion="92">
    <author>wotever</author>
    <version>1.0.0.0</version>
    <title>
        <en>SimHub Telemetry Interface</en>
    </title>
    <extraSourceFiles>
        <sourceFile filename="SHTelemetry.lua"/>
        <sourceFile filename="SHTelemetry_Extensions.lua"/>
    </extraSourceFiles>
</modDesc>
```

**Variables importantes:**

- `pipeName` (en `SHTelemetry.lua`): `\\.\pipe\SHTelemetry`
- Frecuencia de envío: cada 33 ms (`UpdateDt >= 33`, en `SHTelemetry.lua`)

## 📖 Desarrollo

### Agregar nuevos datos

**Paso 1:** Edita `SHTelemetry_Extensions.lua`

```lua
function SHTelemetry:captureMyModData(vehicle, telemetry)
    if vehicle.spec_mymod ~= nil then
        local spec = vehicle.spec_mymod
        telemetry.mymod_customValue = spec.customValue
    end
end
```

**Paso 2:** Llámalo en `captureExtendedData()`

```lua
pcall(function()
    SHTelemetry:captureMyModData(vehicle, telemetry)
end)
```

**Paso 3:** Reinicia el juego

### Probar sin abrir el juego

Desde la raíz del proyecto TecnicFarming:

```bat
start_with_mock.bat siembra
```

Abre la GUI y un simulador (`Scripts/mock_telemetry.py`) que se conecta a la pipe como lo haría este
mod y envía telemetría falsa (escenarios `ciclo`, `siembra`, `trabajo`, `cosecha`, `transporte`).

### Debugging

Abre la consola del juego (F10) y ejecuta:

```lua
-- Ver especializaciones y campos de MoreRealistic (mr*) del vehículo actual
local vehicle = g_localPlayer:getCurrentVehicle()
for name, value in pairs(vehicle) do
    if string.match(tostring(name), "^spec_") or string.match(tostring(name), "^mr%u") then
        print(tostring(name) .. " = " .. tostring(value))
    end
end
```

## 📚 Documentación

Documentación del proyecto TecnicFarming:

- **[README principal](../README.md)** — Visión general
- **[Guía de datos](../Docs/GUIA_DATOS_TELEMETRIA.md)** — Campos JSONL y flujo
- **[Guía de tests](../Docs/Setup/TESTING.md)** — Simulador y suite de tests
- **[Tracción de ruedas](../Docs/Development/TRACCION_RUEDAS.md)** — Datos extendidos v2.2+

## 🐛 Troubleshooting

### "La telemetría no aparece en la GUI"

1. ¿Está el mod activado en el gestor de mods?
2. ¿Está abierta la GUI (`start_eficiencia.bat`)? Solo puede haber una abierta.

3. ¿La barra superior de la GUI dice «FS25 en vivo»? Si dice «Esperando a FS25», espera ~10 s: el

   mod reintenta la conexión.

4. Verifica los logs en F10 (consola del juego) y el último `Data/logs/validacion_*.log`

### "spec_moreRealistic es nil"

- El mod MoreRealistic_FS25 NO está instalado
- O NO está cargado antes que SHTelemetry
- Verifica el orden de carga en `modDesc.xml`

### "Error: EPIPE o escritura a pipe fallida"

- La GUI no está abierta (es quien crea la Named Pipe) o se cerró
- El mod suelta la pipe y reintenta la conexión cada ~10 s: abre la GUI y espera

## 🤝 Soporte

Para reportar bugs o sugerir features:

1. Abre una issue en GitHub
2. Adjunta:
   - Versión del juego
   - Mods instalados
   - Logs (F10 en juego)
   - El último `Data/logs/validacion_*.log`

## 📝 Licencia

Este mod se distribuye bajo la misma licencia que el original de SimHub.

## 🔗 Enlaces útiles

- [SimHub Official](https://www.simhubdash.com)
- [MoreRealistic_FS25](https://github.com/quadural/MoreRealistic_FS25)
- [GIANTS Engine Documentation](https://gdn.giants-software.com/)
- [Farming Simulator Forums](https://www.farming-simulator.com/)

---

**Última actualización:** 13 de junio de 2026
**Versión:** 2.2
**Autor original:** wotever
**Mantenedor actual:** [tu nombre aquí]
