# Informe de pruebas
## Cloud (sandbox de Claude, 26-nov-2026)
- `pytest`: **39 passed** (booleano, normalización, filtros, deduplicación, XML, extracción, SQLite/exportación, diagnóstico).
- Conectividad: `articlemeta.scielo.org` y `www.scielo.br` → *Could not resolve host* (curl y `main.py probe`).
  Evidencia: `docs/INFORME_PRIMER_ARTICULO_cloud.md`. **Integración con SciELO: NO probada en cloud.**
- El panel de diagnóstico explicó correctamente el cero ("no se obtuvo ni un identificador… errores de red").
## Local (Windows) — PENDIENTE
Completar tras ejecutar: `python -m pytest -q`, `python main.py probe --collection per`, `python main.py search ...`.
| Prueba | Resultado | Fecha |
|---|---|---|
| pytest | | |
| probe (colecciones, identificadores, JSON, XML, extracción) | | |
| search pequeña (5–20 artículos) | | |
