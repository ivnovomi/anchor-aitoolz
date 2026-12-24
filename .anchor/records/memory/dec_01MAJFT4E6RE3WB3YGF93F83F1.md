---
schema: anchor.record/1
id: dec_01MAJFT4E6RE3WB3YGF93F83F1
type: memory.decision
title: "Hook antes de editar: ruta rápida sin pydantic sobre un índice de ámbitos"
status: proposed
verification: unverified
confidence: 1.0
importance: 3
category: null
scope: [code:src/anchor/adapters/**, code:plugins/anchor/bin/**]
provenance:
  actor: agent:claude-code:claude-opus-5-5
  session: ses_01MAFRFF3CSCGW5XEW7JY14F2S
  source: "Auditoría de rendimiento 2026-12-23; elegido por el usuario"
valid_from: null
valid_to: null
created_at: 2026-12-23T22:19:38.310589Z
updated_at: 2026-12-23T22:19:38.310589Z
supersedes: []
superseded_by: null
links: []
---
Para cumplir FR-907 (PreToolUse p95 < 150 ms) el hook usa una entrada ligera que lee un índice de ámbitos precalculado, sin cargar pydantic ni el CLI. Va después de la caché de registros. Un test dorado obliga a que el resultado sea idéntico al de la ruta normal (scope.matches y el mismo evento).