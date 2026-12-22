---
schema: anchor.record/1
id: dec_01MAFN769H583BH1Q5GGT3G8SK
type: memory.decision
title: "Búsqueda: todas las palabras y, si no hay resultados, alguna (con raíz aproximada)"
status: proposed
verification: unverified
confidence: 1.0
importance: 3
category: index
scope: [code:src/anchor/index/**]
provenance:
  actor: agent:claude-code:claude-opus-5-5
  session: ses_01MAFN1TPP6V0GT4SBFJCZWD82
  source: src/anchor/index/sqlite_index.py
valid_from: null
valid_to: null
created_at: 2026-12-22T19:56:25.777853Z
updated_at: 2026-12-22T19:56:25.777853Z
supersedes: []
superseded_by: null
links: []
---
`anchor query` exige primero todas las palabras (la última con prefijo). Si ningún registro las tiene todas, busca registros con alguna, sin palabras vacías (ES/EN) y con una raíz aproximada (5 primeros caracteres de las palabras de más de 6), ordenados por bm25 con el título pesando 10×.

Motivo: un agente pregunta en lenguaje natural ("cómo protegemos los archivos"); con AND estricto no salía nada. Descubierto usando ANCHOR sobre este repo.

Limitación: la raíz aproximada mete algo de ruido ("prote" también encuentra "protocolo"). Sin embeddings en el núcleo (§11).
