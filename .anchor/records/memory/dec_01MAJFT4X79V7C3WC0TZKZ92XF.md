---
schema: anchor.record/1
id: dec_01MAJFT4X79V7C3WC0TZKZ92XF
type: memory.decision
title: "No usar libyaml: el analizador de YAML sigue siendo el de Python"
status: proposed
verification: unverified
confidence: 1.0
importance: 3
category: null
scope: [code:src/anchor/store/safe_yaml.py]
provenance:
  actor: agent:claude-code:claude-opus-5-5
  session: ses_01MAFRFF3CSCGW5XEW7JY14F2S
  source: "Auditoría de rendimiento 2026-12-23; elegido por el usuario"
valid_from: null
valid_to: null
created_at: 2026-12-23T22:19:38.791203Z
updated_at: 2026-12-23T22:19:38.791203Z
supersedes: []
superseded_by: null
links: []
---
libyaml lee 8–14 veces más rápido, pero en 20.000 entradas mutadas aceptó o rechazó distinto 474 veces (sobre todo tabuladores) y cambia los mensajes de error. Sobre entradas no confiables se prefiere un único comportamiento; con la caché de registros, la velocidad del analizador apenas importa.