# CLAUDE.md

## Lectura de archivos grandes

- Nunca leas enteros `Scripts/efficiency_gui.py` ni `Scripts/test_efficiency_core.py` (unas 1.300 líneas cada uno). Busca en ellos con Grep o lee solo el rango de líneas que necesites (Read con `offset`/`limit`).
- `Scripts/efficiency_core.py` es solo una fachada (desde el 2026-12-03): el código está en `Scripts/ec_*.py`. Un nombre nuevo de un `ec_*.py` que se use desde fuera hay que añadirlo también a la fachada.
