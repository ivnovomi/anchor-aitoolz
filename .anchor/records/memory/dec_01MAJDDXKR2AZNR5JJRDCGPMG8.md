---
schema: anchor.record/1
id: dec_01MAJDDXKR2AZNR5JJRDCGPMG8
type: memory.decision
title: "Hook antes de editar: rechazar una vez la primera edición si obligan decisiones"
status: proposed
verification: unverified
confidence: 1.0
importance: 4
category: null
scope: [code:plugins/anchor/bin/**, code:src/anchor/adapters/**]
provenance:
  actor: agent:claude-code:claude-opus-5-5
  session: ses_01MAFRFF3CSCGW5XEW7JY14F2S
  source: "Conversación con el usuario, 2026-12-23; pruebas reales con claude -p"
valid_from: null
valid_to: null
created_at: 2026-12-23T21:38:00.952100Z
updated_at: 2026-12-23T21:38:00.952100Z
supersedes: []
superseded_by: null
links: []
---
Claude Code entrega el additionalContext de PreToolUse junto al resultado de la herramienta, es decir, después de editar (comprobado en dos sesiones reales: el agente escribía primero y corregía después). Por eso, cuando decisiones o restricciones en vigor con ámbito code: cubren el archivo, la primera edición de ese archivo en la sesión se rechaza una vez (permissionDecision: deny) con los registros como motivo, y el reintento pasa porque bin/anchor-pre-edit ya apuntó el archivo. Sin esa marca solo se avisa, para no rechazar en bucle. Las propuestas pendientes solo se avisan. Nunca se aprueba nada. Elegido por el usuario frente a solo avisar.