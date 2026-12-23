---
schema: anchor.record/1
id: dec_01MAGXAZ75RFXZ1GYQHNFXGET8
type: memory.decision
title: "Motor de contexto: ámbitos code:<patrón>, lo obligatorio siempre, sin grafo todavía"
status: proposed
verification: unverified
confidence: 1.0
importance: 4
category: context
scope: [code:src/anchor/context/**]
provenance:
  actor: agent:claude-code:claude-opus-5-5
  session: ses_01MAFRFF3CSCGW5XEW7JY14F2S
  source: "chat 2026-12-23; FR-401–FR-404"
valid_from: null
valid_to: null
created_at: 2026-12-23T07:37:32.645290Z
updated_at: 2026-12-23T07:37:32.645290Z
supersedes: []
superseded_by: null
links: []
---
El motor de contexto decide qué se aplica a unos archivos con las entradas `code:<patrón>` del ámbito de cada registro; sin ámbito, el registro vale para todo el proyecto. Las restricciones y decisiones vigentes que se aplican entran siempre (resumidas a su título si no caben, con aviso); después la tarea, las propuestas que tocan esos archivos y los relacionados por FTS5. Los tokens se estiman (caracteres / 4), sin dependencias nuevas. Sin grafo ni NetworkX hasta que haya nodos de código (D5). Sin inyección automática por hook hasta medir su latencia; mientras, el briefing pide llamar a anchor_context antes de editar.