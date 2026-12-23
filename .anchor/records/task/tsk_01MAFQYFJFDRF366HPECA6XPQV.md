---
schema: anchor.record/1
id: tsk_01MAFQYFJFDRF366HPECA6XPQV
type: task.item
title: "anchor recover y anchor checkpoint (FR-701, FR-702, FR-603)"
status: proposed
state: done_claimed
verification: unverified
confidence: 1.0
importance: 5
category: recovery
scope: [code:src/anchor/recovery/**, code:src/anchor/state/**]
provenance:
  actor: agent:claude-code:claude-opus-5-5
  session: ses_01MAFQYF5R088QQKW3K9VDN64S
  source: "docs/spec/0001-product-specification.md#FR-702"
valid_from: null
valid_to: null
created_at: 2026-12-22T20:44:06.095231Z
updated_at: 2026-12-23T07:28:09.853546Z
supersedes: []
superseded_by: null
links: []
---
Informe de inicio de sesión y puntos de control.

- `anchor checkpoint [--summary TEXTO]`: registro `checkpoint.session` derivado del diff real de Git y de los eventos; el resumen del agente va aparte, marcado como no verificado.
- `anchor recover`: estado de Git, cambios desde el último checkpoint (incluido lo hecho fuera de ANCHOR), decisiones vigentes, propuestas pendientes, tareas abiertas, restricciones e integridad. Cabe en ≤10 000 caracteres (límite de `additionalContext` de Claude Code).
- Estado de Git con el CLI `git`, si existe.

Hecho cuando: los tests pasan y `anchor recover` da un informe útil sobre este repo.
