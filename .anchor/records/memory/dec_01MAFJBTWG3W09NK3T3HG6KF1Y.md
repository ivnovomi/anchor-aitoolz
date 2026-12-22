---
schema: anchor.record/1
id: dec_01MAFJBTWG3W09NK3T3HG6KF1Y
type: memory.decision
title: Texto plano en .anchor/ como fuente de verdad
status: proposed
verification: unverified
confidence: 1.0
importance: 5
category: architecture
scope: [code:.anchor/**]
provenance:
  actor: agent:claude-code:claude-opus-5-5
  session: ses_01MAFJBT6GN4M4BS1MH1FEPNGQ
  source: docs/decisions/ADR-0001-knowledge-source-of-truth.md
valid_from: null
valid_to: null
created_at: 2026-12-22T19:06:32.208128Z
updated_at: 2026-12-22T19:06:32.208128Z
supersedes: []
superseded_by: null
links: []
---
Los registros en `.anchor/` (Markdown con frontmatter YAML, versionados en Git) son la fuente de verdad. El índice SQLite es derivado y reconstruible: si discrepan, ganan los archivos.

Decisión D1, aprobada por el usuario el 2026-12-22. Ver ADR-0001.
