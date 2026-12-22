---
schema: anchor.record/1
id: dec_01MAFJBW6VR53RRN9N8PW8GYFB
type: memory.decision
title: "PyYAML >=6.0.5 tras un lector restringido sobre BaseLoader"
status: proposed
verification: unverified
confidence: 1.0
importance: 4
category: stack
scope: [code:src/anchor/store/safe_yaml.py]
provenance:
  actor: agent:claude-code:claude-opus-5-5
  session: ses_01MAFJBT6GN4M4BS1MH1FEPNGQ
  source: docs/research/0004-yaml-and-mcp-sdk.md
valid_from: null
valid_to: null
created_at: 2026-12-22T19:06:33.563096Z
updated_at: 2026-12-22T19:06:33.563096Z
supersedes: []
superseded_by: null
links: []
---
Leer YAML solo con el lector propio (`anchor.store.safe_yaml`): todo escalar es texto, sin alias, etiquetas, claves `<<` ni duplicadas, con límites de tamaño y profundidad. Escribir con el serializador propio.

Veredicto del informe 0004; implementado en los pasos 3 y 5. Pendiente de aceptación explícita.
