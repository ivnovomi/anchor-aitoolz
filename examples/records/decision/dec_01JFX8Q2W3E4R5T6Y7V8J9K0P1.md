---
schema: anchor.record/1
id: dec_01JFX8Q2W3E4R5T6Y7V8J9K0P1
type: memory.decision
title: Texto plano como fuente de verdad
status: active
verification: documented
confidence: 1.0
importance: 5
category: architecture
scope: ["code:.anchor/**", "code:src/anchor/store/**"]
provenance:
  actor: human:owner
  source: docs/decisions/ADR-0001-knowledge-source-of-truth.md
created_at: 2026-12-22T15:40:00Z
updated_at: 2026-12-22T15:40:00Z
links: [{type: constrains, target: "code:src/anchor/store"}]
---
# Texto plano como fuente de verdad

Los archivos de `.anchor/` son la fuente de verdad, versionados en Git.
El índice SQLite es derivado y se puede reconstruir.
