# ADR-0001 — Fuente de verdad del conocimiento: texto plano en `.anchor/` + índice SQLite derivado

- **Estado:** ACEPTADA
- **Fecha:** 2026-12-22
- **Aprobada por:** el usuario (propietario del producto), en sesión, el 2026-12-22
- **Origen:** decisión D1 del [informe de Fase 0](../research/0001-phase0-research-report.md#11-decisiones-que-requieren-tu-aprobación)
- **Protección:** decisión de arquitectura protegida. Cambiarla exige el procedimiento de la Regla 2: decisión actual, problema, alternativa, consecuencias, migración y aprobación explícita.

## Contexto

ANCHOR debe preservar el conocimiento de un proyecto (decisiones, memoria, investigación, políticas, tareas y eventos) aunque cambien de proveedor los agentes, se pierdan sesiones o se corrompa una herramienta. El conocimiento pertenece al proyecto, no a ANCHOR ni a un modelo.

## Decisión

1. **La fuente de verdad del conocimiento propio del proyecto es texto plano** dentro de `.anchor/`, en la raíz del proyecto, diseñado para versionarse en Git junto al código.
2. **SQLite es un índice derivado** (`.anchor/cache/index.sqlite`), excluido de Git y **reconstruible en cualquier momento** a partir de los archivos de texto y de las fuentes de datos derivados.
3. Si el índice y los archivos discrepan, **ganan los archivos**. El índice nunca contiene información que no se pueda regenerar.

## Alcance

- **Dentro (fuente de verdad en texto):** Memory Points, decisiones, Research Points, políticas, tareas, checkpoints, handoffs, el log de eventos y el registro de extensiones.
- **Fuera (derivado, solo en el índice):** los nodos de código (archivos, clases, funciones…) que producen los importadores o extractores (p. ej. Graphify). Se regeneran desde el código fuente. Las aristas que **parten de** conocimiento propio **hacia** código se guardan en el registro de texto, con identificadores simbólicos estables del código (p. ej. `code:src/x.py::Clase.metodo`).

## Consecuencias

**Positivas:** el conocimiento se revisa en diffs y PR; queda historial completo vía Git; sobrevive a la corrupción de la base de datos; cualquier herramienta, o un humano, puede leerlo sin ANCHOR; viaja con el repositorio.

**Negativas y obligaciones derivadas:**
- Hay que diseñar el formato para que haya **pocos conflictos de merge**: un archivo por registro, identificadores sin colisiones (ULID) y logs de eventos separados por sesión.
- Hay que **detectar que el índice está desactualizado** (hash de contenido por archivo) y reconstruirlo de forma incremental.
- La edición manual de archivos debe **validarse** (`anchor doctor`) y las ediciones inválidas deben informarse, no ignorarse.
- Hace falta un parser para el frontmatter de los registros (dependencia que hay que evaluar según la Regla 9).
- ANCHOR debe **funcionar también sin Git**, con un historial degradado (sus propias instantáneas). Inicializar Git en este repositorio fue una decisión aparte (D4, aprobada el 2026-12-22).

## Alternativas descartadas

- **SQLite como fuente de verdad:** consultas más simples, pero opaco en diffs, con un punto único de corrupción y sin revisión natural en Git.
- **Un único archivo JSON/YAML grande:** conflictos de merge constantes y diffs ilegibles.
