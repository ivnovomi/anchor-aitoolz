---
schema: anchor.record/1
id: dec_01MAGWSS8Y1VX1B4B3WKG5WTW3
type: memory.decision
title: "Tareas: estado de trabajo aparte del ciclo de vida; el agente marca hecho, el humano cierra"
status: proposed
verification: unverified
confidence: 1.0
importance: 4
category: model
scope: []
provenance:
  actor: agent:claude-code:claude-opus-5-5
  session: ses_01MAFRFF3CSCGW5XEW7JY14F2S
  source: "chat 2026-12-23; FR-601"
valid_from: null
valid_to: null
created_at: 2026-12-23T07:28:09.502912Z
updated_at: 2026-12-23T07:28:09.502912Z
supersedes: []
superseded_by: null
links: []
---
Las tareas tienen un campo `state` (todo, in_progress, blocked, done_claimed, done_verified) separado de `status` (proposed, active, archived...). Solo las tareas lo llevan y, si falta, la tarea está en todo, así que los archivos anteriores no cambian. Un agente puede moverlo con `anchor task` o `anchor_task`, pero como mucho hasta done_claimed. Cerrar una tarea (archivarla como hecha) solo lo puede hacer un humano, con `anchor task <id> close` o con los botones de /anchor:review. done_verified queda para la verificación por tests de FR-602. Coste: las versiones de ANCHOR anteriores no leen tareas con `state`.