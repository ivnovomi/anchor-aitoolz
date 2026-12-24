---
schema: anchor.record/1
id: dec_01MAJRW55QEPFQTKEKSTGBJMHX
type: memory.decision
title: Caché de registros firmada con una clave por usuario
status: proposed
verification: unverified
confidence: 1.0
importance: 4
category: null
scope: []
provenance:
  actor: agent:claude-code:claude-opus-5-5
  session: ses_01MAJA2BTXNNMVB55TJEQ16JQP
  source: "QA ciclo 2 (C1, F2)"
valid_from: null
valid_to: null
created_at: 2026-12-24T00:58:01.783705Z
updated_at: 2026-12-24T00:58:01.783705Z
supersedes: []
superseded_by: null
links: []
---
La caché de registros leídos (.anchor/cache/records-v3.cache) va firmada con HMAC-SHA256 y una clave aleatoria de 32 bytes guardada fuera del repositorio (%LOCALAPPDATA%\anchor\cache-key o ~/.cache/anchor/cache-key), ligada a la raíz del proyecto, y cada entrada se comprueba contra el sha256 real del archivo. Motivo: QA demostró que un proyecto distribuido en un archivo comprimido podía traer una caché falsificada que hacía pasar por decisión en vigor algo que los .md no decían. Coste: con 1.500 registros, query y context en caliente rondan 0,9 s en Windows. Amplía dec_01MAJFT41GBVRNP4A7T6PZ0041.