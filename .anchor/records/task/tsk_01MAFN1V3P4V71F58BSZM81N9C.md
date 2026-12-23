---
schema: anchor.record/1
id: tsk_01MAFN1V3P4V71F58BSZM81N9C
type: task.item
title: Índice SQLite con búsqueda de texto completo (FR-004)
status: proposed
state: done_claimed
verification: unverified
confidence: 1.0
importance: 4
category: index
scope: [code:src/anchor/index/**]
provenance:
  actor: agent:claude-code:claude-opus-5-5
  session: ses_01MAFN1TPP6V0GT4SBFJCZWD82
  source: "docs/spec/0001-product-specification.md#FR-004"
valid_from: null
valid_to: null
created_at: 2026-12-22T19:53:30.486569Z
updated_at: 2026-12-23T07:28:10.548303Z
supersedes: []
superseded_by: null
links: []
---
Índice derivado en `.anchor/cache/index.sqlite` (en .gitignore), reconstruible desde los archivos.

- Sincronización incremental por hash de contenido de cada archivo.
- Búsqueda FTS5 sobre título, cuerpo, categoría y ámbito.
- Comandos: `anchor index rebuild`, `anchor index status`, `anchor query`.
- `anchor doctor` avisa si el índice está desactualizado.

Hecho cuando: los tests pasan y `anchor query` encuentra los registros de este repo.
