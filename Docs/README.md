# 📚 Documentación — TecnicFarming

Índice central del proyecto. Cada guía tiene un propósito único: enlaza a la fuente canónica en
lugar de duplicar tablas.

## 🚀 Comenzar rápido

1. **[INSTALACION.md](./Setup/INSTALACION.md)** — requisitos y primer arranque de la GUI
2. **[TESTING.md](./Setup/TESTING.md)** — suites de tests y simulador sin juego

## 📖 Por área

### Setup

| Documento                                              | Contenido                              |
| ------------------------------------------------------ | -------------------------------------- |
| [INSTALACION.md](./Setup/INSTALACION.md)               | Instalación y primer arranque          |
| [PAYLOAD_TELEMETRIA.md](./Setup/PAYLOAD_TELEMETRIA.md) | Contrato del payload (nombres del mod) |
| [TESTING.md](./Setup/TESTING.md)                       | Tests y simulador sin juego            |

### Datos y análisis

| Documento                                                    | Contenido                                         |
| ------------------------------------------------------------ | ------------------------------------------------- |
| [GUIA_DATOS_TELEMETRIA.md](./GUIA_DATOS_TELEMETRIA.md)       | Campos del mod y del `.jsonl`, flujo de grabación |
| [GUIA_RENDIMIENTO_COSECHA.md](./GUIA_RENDIMIENTO_COSECHA.md) | Guía de trabajo de campo y rendimiento            |

### Desarrollo

| Documento                                                                  | Contenido                        |
| -------------------------------------------------------------------------- | -------------------------------- |
| [ANALISIS_Y_MEJORAS.md](./Development/ANALISIS_Y_MEJORAS.md)               | Fallos abiertos y mejoras        |
| [TRACCION_RUEDAS.md](./Development/TRACCION_RUEDAS.md)                     | Tracción y slip por rueda        |
| [CARGA_EJES_CALCULO.md](./Development/CARGA_EJES_CALCULO.md)               | Carga de ejes y masa             |
| [IA_TELEMETRIA_INTELIGENTE.md](./Development/IA_TELEMETRIA_INTELIGENTE.md) | Análisis del historial: hoja de ruta |

### Raíz del proyecto

| Documento                                                         | Contenido                 |
| ----------------------------------------------------------------- | ------------------------- |
| [README.md](../README.md)                                         | Visión general y GUI      |
| [ESTRUCTURA_PROYECTO.md](../ESTRUCTURA_PROYECTO.md)               | Carpetas y flujo de datos |
| [SISTEMA_COMPLETO_CHECKLIST.md](../SISTEMA_COMPLETO_CHECKLIST.md) | Checklist de validación   |
| [MANTENIMIENTO.md](../MANTENIMIENTO.md)                           | Revisión general y registro |
| [SHTelemetry/README.md](../SHTelemetry/README.md)                 | El mod Lua                |

## 🧪 Validar cambios

```bat
run_tests.bat
```

Detalle de suites y comandos: **[TESTING.md](./Setup/TESTING.md)**.

---

**Última actualización:** 8 de diciembre de 2026
