# Estructura del proyecto

## Árbol

```text
```

## Flujo de datos

```text
```

Solo un programa puede tener la pipe (la GUI en modo local o el backend). Con `--source auto` la GUI
prueba primero la pipe y, si está
ocupada, lee del backend.

## Qué se graba

Una muestra por segundo, con el mismo formato en la GUI y en el backend
(`Data/sessions/<campo_N|sin_campo>/AAAA-MM-DD_vehiculo_TIPO.jsonl`):

- **Trabajo en campo:** apero bajado, en movimiento y con un tipo de implemento reconocido. Va a la

  carpeta del campo (el detectado por el
  mod o el elegido a mano).

- **Transporte:** sin trabajar y a 3 km/h o más (también con el apero subido); `workType:

  TRANSPORT`, siempre en `sin_campo`, con la carga
  que llevan el vehículo y sus remolques para distinguir vacío y cargado.

Campos: [GUIA_DATOS_TELEMETRIA.md](./Docs/GUIA_DATOS_TELEMETRIA.md).

## Documentación

Índice: [Docs/README.md](./Docs/README.md). Pendientes y mejoras:
[Docs/Development/ANALISIS_Y_MEJORAS.md](./Docs/Development/ANALISIS_Y_MEJORAS.md).
