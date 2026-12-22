---
schema: anchor.record/1
id: dec_01MAFKTN66PKPSKN9BJNTTKQW8
type: memory.decision
title: "Experiencia: instalar el plugin y usar /anchor, sin consola obligatoria"
status: proposed
verification: unverified
confidence: 1.0
importance: 5
category: product
scope: []
provenance:
  actor: agent:claude-code:claude-opus-5-5
  session: ses_01MAFKTN63Q1F0KXPFAXCC0PN8
  source: docs/research/0005-claude-code-plugins.md
valid_from: null
valid_to: null
created_at: 2026-12-22T19:32:06.470806Z
updated_at: 2026-12-22T19:32:06.470806Z
supersedes: []
superseded_by: null
links: []
---
ANCHOR se distribuye como plugin del agente (skills + hooks + MCP). Tras instalarlo, el usuario activa un proyecto con `/anchor:start` y el resto ocurre en el chat; cada sesión recibe el resumen automáticamente por `SessionStart`, también tras compactar. Instalar nunca modifica el repositorio.

Aprobado por el usuario el 2026-12-22 ("Sí, añádelo"). Ver FR-908.
