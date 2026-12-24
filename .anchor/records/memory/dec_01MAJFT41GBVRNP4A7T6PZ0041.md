---
schema: anchor.record/1
id: dec_01MAJFT41GBVRNP4A7T6PZ0041
type: memory.decision
title: "Caché de registros leídos en .anchor/cache, derivada y desechable"
status: proposed
verification: unverified
confidence: 1.0
importance: 4
category: null
scope: [code:src/anchor/store/**]
provenance:
  actor: agent:claude-code:claude-opus-5-5
  session: ses_01MAFRFF3CSCGW5XEW7JY14F2S
  source: "Auditoría de rendimiento 2026-12-23; elegido por el usuario"
valid_from: null
valid_to: null
created_at: 2026-12-23T22:19:37.904711Z
updated_at: 2026-12-23T22:19:37.904711Z
supersedes: []
superseded_by: null
links: []
---
Leer y validar todos los registros en cada comando cuesta ~570 ms con 500 registros (el 80 % es PyYAML en Python puro). Se guarda una caché de los registros ya leídos en .anchor/cache, ignorada por git, con clave (mtime, tamaño) y la regla de mtime reciente de git; se revalida con pydantic y ante cualquier problema se vuelve a leer el archivo. El texto plano sigue siendo la fuente de verdad: borrar la caché nunca pierde nada.