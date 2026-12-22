---
schema: anchor.record/1
id: dec_01MAFR3PABXQJTVAV2Z5G1Y19C
type: memory.decision
title: Los checkpoints nacen activos y se derivan de Git y de los eventos
status: proposed
verification: unverified
confidence: 1.0
importance: 4
category: recovery
scope: [code:src/anchor/recovery/**]
provenance:
  actor: agent:claude-code:claude-opus-5-5
  session: ses_01MAFQYF5R088QQKW3K9VDN64S
  source: src/anchor/recovery/report.py
valid_from: null
valid_to: null
created_at: 2026-12-22T20:46:56.843704Z
updated_at: 2026-12-22T20:46:56.843704Z
supersedes: []
superseded_by: null
links: []
---
Un checkpoint (`checkpoint.session`) es una foto del estado generada por ANCHOR, no una opinión: nace `active`, sin revisión.

- Su contenido sale de Git (rama, commit, commits y archivos) y del registro de eventos, como exige FR-701.
- El resumen del agente va en una sección aparte, "Agent summary (unverified)".
- El commit de Git se guarda en el evento `checkpoint.created`, así `recover` sabe desde dónde comparar.
- Si ese commit desaparece (rebase, otra rama), `recover` lo dice en lugar de inventar.
