---
schema: anchor.record/1
id: dec_01MAJAJX422J4YG5BPTNXEKY00
type: memory.decision
title: "FR-907: la latencia de PreToolUse se mide en las ediciones repetidas"
status: proposed
verification: unverified
confidence: 1.0
importance: 3
category: null
scope: [code:plugins/anchor/bin/**, code:src/anchor/adapters/**]
provenance:
  actor: agent:claude-code:claude-opus-5-5
  session: ses_01MAFRFF3CSCGW5XEW7JY14F2S
  source: docs/spec/0001-product-specification.md (FR-907)
valid_from: null
valid_to: null
created_at: 2026-12-23T20:48:18.562202Z
updated_at: 2026-12-23T20:48:18.562202Z
supersedes: []
superseded_by: null
links: []
---
Arrancar ANCHOR por el lanzador del plugin cuesta unos 1,7 s (uvx) y solo Python ya ronda los 150 ms, así que el objetivo p95 < 150 ms de FR-907 es imposible si se llama a ANCHOR en cada edición. El hook previo a editar pasa por un filtro en bash (bin/anchor-pre-edit) que solo llama a ANCHOR la primera vez que se edita cada archivo en una sesión, y solo si hay registros con ámbito code:. Propuesta: el objetivo de 150 ms se aplica a las ediciones repetidas y a los proyectos sin ámbitos; la primera edición de cada archivo con ámbitos puede tardar lo que tarde el CLI (hoy 0,7–1,7 s). En Windows, el arranque de Git Bash ya pone el suelo en unos 185 ms.