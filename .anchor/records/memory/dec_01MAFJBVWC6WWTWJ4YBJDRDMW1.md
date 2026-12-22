---
schema: anchor.record/1
id: dec_01MAFJBVWC6WWTWJ4YBJDRDMW1
type: memory.decision
title: "Forma canónica: se escriben todos los campos"
status: proposed
verification: unverified
confidence: 1.0
importance: 3
category: format
scope: [code:src/anchor/store/**]
provenance:
  actor: agent:claude-code:claude-opus-5-5
  session: ses_01MAFJBT6GN4M4BS1MH1FEPNGQ
  source: "docs/spec/0001-product-specification.md#7.3"
valid_from: null
valid_to: null
created_at: 2026-12-22T19:06:33.228982Z
updated_at: 2026-12-22T19:06:33.228982Z
supersedes: []
superseded_by: null
links: []
---
Al escribir un registro, ANCHOR incluye todos los campos del modelo en su orden, también los que tienen valor por defecto. Los archivos escritos a mano pueden omitir los opcionales; `anchor fmt` los completa.

Decidido por el usuario el 2026-12-22 ("Mantener todos").
