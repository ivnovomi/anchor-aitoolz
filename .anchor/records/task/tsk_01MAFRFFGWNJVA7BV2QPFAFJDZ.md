---
schema: anchor.record/1
id: tsk_01MAFRFFGWNJVA7BV2QPFAFJDZ
type: task.item
title: "Plugin de Claude Code: hook SessionStart y skills /anchor:* (FR-903, FR-907, FR-908)"
status: proposed
state: done_claimed
verification: unverified
confidence: 1.0
importance: 5
category: plugin
scope: [code:plugins/anchor/**, code:src/anchor/adapters/**]
provenance:
  actor: agent:claude-code:claude-opus-5-5
  session: ses_01MAFRFF3CSCGW5XEW7JY14F2S
  source: docs/research/0005-claude-code-plugins.md
valid_from: null
valid_to: null
created_at: 2026-12-22T20:53:23.100029Z
updated_at: 2026-12-23T07:28:10.202172Z
supersedes: []
superseded_by: null
links: []
---
- `anchor hook claude-code session-start`: inyecta `recover` (≤10 000 caracteres) al empezar y tras compactar; en un proyecto sin `.anchor/` solo invita a `/anchor:start`; registra `session.started` (latido, FR-906); nunca rompe la sesión.
- Plugin `plugins/anchor/` con skills `/anchor:start`, `/anchor:recover`, `/anchor:review` y `/anchor:checkpoint`, y marketplace en `.claude-plugin/marketplace.json`.
- El servidor MCP queda para el paso siguiente.
