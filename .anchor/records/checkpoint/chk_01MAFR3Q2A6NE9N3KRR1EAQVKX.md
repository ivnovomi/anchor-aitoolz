---
schema: anchor.record/1
id: chk_01MAFR3Q2A6NE9N3KRR1EAQVKX
type: checkpoint.session
title: "Paso 10 implementado: anchor recover y anchor checkpoint, con estado de Git y detección de cambios fuera de ANCHOR. 195 tests pasan."
status: active
verification: unverified
confidence: 1.0
importance: 3
category: checkpoint
scope: []
provenance:
  actor: agent:claude-code:claude-opus-5-5
  session: ses_01MAFQYF5R088QQKW3K9VDN64S
  source: null
valid_from: null
valid_to: null
created_at: 2026-12-22T20:46:57.610250Z
updated_at: 2026-12-22T20:46:57.610250Z
supersedes: []
superseded_by: null
links: []
---
## Repository

- Branch `main` at `a84ca43` feat(site): redesign the landing page with a calm, light identity
- Uncommitted files: 12
  - `.anchor/events/2026-12/ses_01MAFQYF5R088QQKW3K9VDN64S.jsonl`
  - `.anchor/records/memory/dec_01MAFR3PABXQJTVAV2Z5G1Y19C.md`
  - `.anchor/records/task/tsk_01MAFQYFJFDRF366HPECA6XPQV.md`
  - `.claude/launch.json`
  - `src/anchor/interfaces/cli.py`
  - `src/anchor/recovery/__init__.py`
  - `src/anchor/recovery/external.py`
  - `src/anchor/recovery/report.py`
  - `src/anchor/services/records.py`
  - `src/anchor/state/__init__.py`
  - `src/anchor/state/git.py`
  - `tests/test_recovery.py`

## Recent activity

- Commits: 5
  - `a84ca43` feat(site): redesign the landing page with a calm, light identity
  - `a36478f` chore(anchor): record step 9 task, search decision and owner reviews
  - `bf698db` feat: add SQLite search index and anchor query
  - `46ad1d7` feat(site): add the ANCHOR landing page and GitHub Pages deployment
  - `d96bc94` ci: use stable Python from setup-python instead of uv's 3.15 beta
- ANCHOR events: 21 (17 proposed, 3 accepted, 1 rejected)

## Open

- Tasks: 2
  - tsk_01MAFQYFJFDRF366HPECA6XPQV (proposed) anchor recover y anchor checkpoint (FR-701, FR-702, FR-603)
  - tsk_01MAFN1V3P4V71F58BSZM81N9C (proposed) Índice SQLite con búsqueda de texto completo (FR-004)
- Waiting for review: 11
  - dec_01MAFJBX6H0D0HGW32PR1CGETE D2 Guardian: alcance de la protección
  - dec_01MAFKTN66PKPSKN9BJNTTKQW8 Experiencia: instalar el plugin y usar /anchor, sin consola obligatoria
  - dec_01MAFJBW6VR53RRN9N8PW8GYFB PyYAML >=6.0.5 tras un lector restringido sobre BaseLoader
  - dec_01MAFJBWHNB9EAXK5GQD06TMFT SDK oficial de MCP (mcp >=2.4.0), solo stdio
  - dec_01MAFJBXV5XRHV2HK9C66AY0RW D6 Plugins de terceros: protocolo
  - dec_01MAFR3PABXQJTVAV2Z5G1Y19C Los checkpoints nacen activos y se derivan de Git y de los eventos
  - dec_01MAFJBVHZCW28Z38YZACCV8XK Repositorio Git en la rama main
  - dec_01MAFJBVWC6WWTWJ4YBJDRDMW1 Forma canónica: se escriben todos los campos
  - dec_01MAFJBWVVDJSS6EGS7800K8FE Pydantic >=2.14.2 para validar modelos
  - dec_01MAFJBXGZ5PJJ2JHP3B8D7WV8 D5 Graphify: integración como importador
  - dec_01MAFN769H583BH1Q5GGT3G8SK Búsqueda: todas las palabras y, si no hay resultados, alguna (con raíz aproximada)

## Agent summary (unverified)

> Paso 10 implementado: anchor recover y anchor checkpoint, con estado de Git y detección de cambios fuera de ANCHOR. 195 tests pasan.
> Siguiente: commit del paso 10; después estados de tareas (FR-601) y el plugin con el hook SessionStart.
