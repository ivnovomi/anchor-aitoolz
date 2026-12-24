# ANCHOR — Especificación de producto (Fase 1)

- **Estado:** BORRADOR v0.1, pendiente de revisión del usuario
- **Fecha:** 2026-12-22
- **Base:** [Informe de Fase 0](../research/0001-phase0-research-report.md) · [ADR-0001](../decisions/ADR-0001-knowledge-source-of-truth.md) (aceptada)
- **Convención:** cada requisito lleva un identificador (`FR-xxx`, `NFR-xxx`) y una prioridad: **MVP** (primer producto vertical), **P2** (siguiente) o **P3** (posterior). Lo marcado como **⏳ Dx** depende de una decisión pendiente; ahí se usa la recomendación del informe como hipótesis de trabajo.

---

## 1. Propósito y alcance

ANCHOR es una infraestructura local que preserva, relaciona, protege y entrega el conocimiento de un proyecto de software a los agentes de IA y a los humanos que trabajan en él, con independencia del proveedor del agente.

**Objetivo del MVP:** que un agente nuevo, en una sesión nueva y sin historial de conversación, pueda en menos de un minuto:
1. saber qué decisiones están vigentes, qué restricciones hay activas y en qué tareas se trabaja;
2. obtener solo el contexto relevante para su tarea, con citas;
3. registrar lo que descubra o decida sin sobrescribir el conocimiento establecido;
4. recibir la denegación de operaciones destructivas sobre recursos protegidos, con un informe honesto del nivel real de protección.

**Objetivo de experiencia** (aprobado por el usuario el 2026-12-22): **instalar y escribir `/anchor`, sin ningún comando de consola obligatorio.**

- Se instala una vez (un plugin del agente).
- En un proyecto nuevo se activa desde el chat.
- A partir de ahí, cada sesión empieza con el resumen sin que nadie lo pida, también tras cada compactación.
- El día a día (consultar, proponer, revisar, aceptar) ocurre en la conversación.

El CLI sigue siendo la interfaz completa para humanos avanzados, scripts e integración continua, pero ningún flujo básico lo exige. Ver FR-908 y el [informe 0005](../research/0005-claude-code-plugins.md).

## 2. Actores

| Actor | Descripción | Confianza |
|---|---|---|
| **Propietario** | Humano con autoridad final; aprueba decisiones y cambios L3/L4 | Total |
| **Colaborador** | Humano con acceso al repositorio | Alta, sujeta a la política |
| **Agente** | Claude Code, Codex u otro, a través de un adaptador | **Baja**: propone y no decide; sus afirmaciones son `unverified` |
| **Extensión** | Skill o plugin | Primera parte: media. **Tercera parte: no confiable.** |
| **ANCHOR** | El propio sistema | Fuente de la evidencia que genera él mismo |

## 3. Límites del sistema

**Dentro:** el directorio `.anchor/` del proyecto, el índice derivado, el CLI `anchor`, el servidor MCP `anchor-mcp`, los adaptadores de agente, el gestor de extensiones y el Guardian.

**Fuera (ANCHOR no lo hace):**
- No es un agente ni llama a un LLM en el núcleo. Cualquier uso de LLM ocurre en una extensión opcional y declarada.
- No tiene backend en la nube ni sincronización propia: la colaboración ocurre por Git.
- No reemplaza a Git, al gestor de paquetes (`uv`) ni al sandbox del agente: los orquesta o los comprueba.
- No garantiza seguridad frente a un usuario administrador del sistema.

## 4. Requisitos funcionales

### 4.1 Núcleo y proyecto

| ID | Requisito | Prio |
|---|---|---|
| FR-001 | `anchor init` crea `.anchor/` con el esquema actual, `.anchor/.gitignore` (excluye `cache/`) y la configuración por defecto. Si `.anchor/` ya existe, no sobrescribe nada. | MVP |
| FR-002 | `anchor status` muestra un resumen: tareas activas, decisiones recientes, conflictos abiertos, último checkpoint, estado del índice y garantías del Guardian. | MVP |
| FR-003 | `anchor doctor` valida todos los registros (esquema, referencias rotas, IDs duplicados, ciclos de supersesión, índice desactualizado) y emite un informe, sin corregir nada salvo con `--fix` explícito. | MVP |
| FR-004 | `anchor index rebuild` regenera el índice desde cero; la actualización incremental se basa en el hash de contenido de cada archivo. | MVP |
| FR-005 | Toda escritura de registros pasa por el dominio (validación + evento). La edición manual de los archivos está permitida y la detecta `doctor`/el índice. | MVP |

### 4.2 Knowledge Graph

| ID | Requisito | Prio |
|---|---|---|
| FR-101 | Nodos tipados con el modelo común de §7.3 y familias `memory.*`, `research.*`, `policy.*`, `task.*`, `event.*` y `code.*` (derivados). | MVP (memory, task, policy, event) · P2 (research) |
| FR-102 | Aristas tipadas con procedencia, confianza, tipo de extracción y validez temporal. | MVP |
| FR-103 | Consulta de subgrafo: dadas unas semillas, devolver el vecindario de k saltos filtrado por tipos de nodo/arista y estado, sin cargar el grafo completo. | MVP |
| FR-104 | Identificadores simbólicos estables para el código (`code:<ruta>::<símbolo>`); una referencia a código inexistente se marca `dangling`, no se borra. | MVP |
| FR-105 | Importador de Graphify (`graph.json`, versión de esquema verificada). ⏳ D5 | P2 |

### 4.3 Memoria

| ID | Requisito | Prio |
|---|---|---|
| FR-201 | CRUD de Memory Points con todos los campos de la directiva (§7.3). "Borrar" equivale a archivar. | MVP |
| FR-202 | **Supersesión:** un registro nuevo sustituye a otro; el antiguo pasa a `superseded`, con `valid_to` y `superseded_by`. Nunca se elimina. | MVP |
| FR-203 | **Detección de conflictos:** al proponer una decisión o política, se buscan registros activos con ámbito solapado y contenido contradictorio declarado (relación `contradicts`) o candidato (mismo ámbito y categoría). El conflicto bloquea la activación automática. | MVP (por ámbito) · P2 (candidatos por similitud) |
| FR-204 | Las escrituras de un agente nacen como `proposed`. La política (§8) decide si se activan automáticamente (p. ej. una nota de descubrimiento) o requieren revisión (decisiones, políticas). | MVP |
| FR-205 | `anchor review` lista las propuestas pendientes; `accept`/`reject` con motivo. | MVP |

### 4.4 Investigación

| ID | Requisito | Prio |
|---|---|---|
| FR-301 | Research Points con pregunta, metodología, fuentes (URL, fecha de acceso, extracto corto, hash), hallazgos, limitaciones, conclusión, estado epistémico (`fact`, `hypothesis`, `observation`, `unverified_claim`) y `revalidate_after`. | P2 |
| FR-302 | Antes de investigar, `anchor research find "<pregunta>"` devuelve investigaciones existentes y su vigencia. | P2 |
| FR-303 | Las investigaciones caducadas aparecen como "por revalidar", sin perder su contenido. | P2 |

### 4.5 Context Engine

| ID | Requisito | Prio |
|---|---|---|
| FR-401 | `anchor context --task <id|texto> --budget <tokens>` produce un ContextPackage (§7.6) con secciones priorizadas y citas. | MVP |
| FR-402 | Las restricciones activas y las decisiones vigentes que afectan al ámbito de la tarea se incluyen siempre; si no caben, se resumen y se avisa. | MVP |
| FR-403 | Estrategias de recuperación configurables: estructural (grafo) y léxica (FTS5) en el núcleo; semántica (embeddings) como plugin. | MVP / P3 |
| FR-404 | Cada paquete entregado genera un evento `context.delivered` con los IDs incluidos y excluidos. | MVP |

Estado (2026-12-23): implementado en `anchor.context` como `anchor context [FILE...] --task <id|texto> --budget <tokens>` y la herramienta MCP `anchor_context`. Un registro se aplica a un archivo si una de sus entradas `code:<patrón>` de `scope` lo cubre, o si no tiene ninguna (vale para todo el proyecto); con una tarea, también cuenta su propio ámbito (solapamiento aproximado por la parte fija del patrón). Secciones: restricciones, decisiones, tarea, propuestas pendientes que tocan esos archivos (solo título; aún no obligan) y relacionados por FTS5. Los tokens se estiman como caracteres / 4. Estrategia estructural (grafo, FR-103) pendiente: los registros aún no tienen aristas, y NetworkX llegará con los nodos de código (D5). Antes de cada edición, el hook `PreToolUse` del plugin inyecta las decisiones, restricciones y propuestas con ámbito que cubren el archivo (lo global ya va en el briefing), una vez por archivo y sesión; ver FR-907.

### 4.6 Guardian ⏳ D2

| ID | Requisito | Prio |
|---|---|---|
| FR-501 | Política declarativa en `.anchor/policy.toml`: patrones de ruta → nivel L0–L4 → reglas por operación (`read`, `create`, `modify`, `overwrite`, `rename`, `move`, `delete`). | MVP |
| FR-502 | Evaluación de operaciones vía `anchor guard check` (usado por los adaptadores/hooks), con decisión `allow`/`deny`/`require_approval` y motivo. Toda decisión se registra. | MVP |
| FR-503 | `anchor guard status` informa, por recurso, del **nivel solicitado y la garantía efectiva** (G0–G4) en el entorno actual, marcando `DEGRADED` cuando no coinciden. | MVP |
| FR-504 | Instantánea antes de modificar recursos L1+ que pasan por el Guardian; restauración con `anchor restore`. | MVP |
| FR-505 | Cuarentena en lugar de borrado para operaciones interceptadas de `delete` sobre L1+. | P2 |
| FR-506 | Verificación de integridad periódica o bajo demanda (hashes de los recursos L2+) que detecte cambios no autorizados aunque no hayan pasado por el Guardian. | MVP |
| FR-507 | Flujo `propose` → `approve` para cambios en L3. | P2 |
| FR-508 | Aplicación a nivel de sistema operativo (G4) para L3/L4: identidad dedicada, WSL2 o contenedor. | P3 |
| FR-509 | **Una operación crítica nunca se aprueba en silencio:** si el Guardian no está disponible o falla, la decisión por defecto para L2+ es `deny`. Ambos agentes fallan en abierto en casos documentados ([informe 0002 §3.1](../research/0002-agent-hook-events.md)): en Claude Code se exige `onFailure: "block"` y exit 2 ante errores internos; en Codex no se puede garantizar, y `guard status` lo marca como DEGRADED. | MVP |
| FR-510 | La política por defecto protege como L2 la configuración de los agentes (`.claude/settings*.json`, `.codex/hooks.json`, `.codex/config.toml`), las secciones generadas de CLAUDE.md/AGENTS.md y los directorios de skills (`.claude/skills/**`, `.agents/skills/**`, `.anchor/skills/**`), que ambos agentes recargan en caliente. | MVP |

### 4.7 State Tracker

| ID | Requisito | Prio |
|---|---|---|
| FR-601 | Tareas, hitos, bloqueos y dependencias con estados `todo`, `in_progress`, `blocked`, `done_claimed`, `done_verified`. Estado (2026-12-23): el estado de trabajo es un campo `state` aparte del ciclo de vida (`status`), solo en tareas; sin él, la tarea está en `todo`. `anchor task <id> start\|block\|done\|reopen` (y `anchor_task` por MCP) lo mueve, con un evento `task.transition`; un agente llega como mucho a `done_claimed`. `anchor task <id> close` archiva la tarea y **solo lo puede hacer un humano**; `/anchor:review` lo pregunta con botones. Hitos y dependencias, pendientes. | MVP |
| FR-602 | **`done_verified` solo se alcanza con evidencia generada por ANCHOR:** ejecución de un comando de verificación declarado en la tarea (tests), con código de salida, hash de la salida y SHA de commit o hash del árbol. Lo que declare un agente solo produce `done_claimed`. | MVP |
| FR-603 | Instantánea del estado del repositorio (rama, archivos modificados, último commit) desde el CLI de Git, si Git existe. | MVP |

### 4.8 Recovery

| ID | Requisito | Prio |
|---|---|---|
| FR-701 | `anchor checkpoint` crea un registro con el trabajo realizado (**derivado del diff real y de los eventos**, no del resumen del agente, que se adjunta aparte como `agent_summary` sin verificar), las decisiones propuestas, los problemas y los próximos pasos. | MVP |
| FR-702 | `anchor recover` genera el informe de inicio de sesión: estado verificado frente a declarado, cambios desde el último checkpoint (detecta trabajo hecho fuera de ANCHOR), conflictos y restricciones. | MVP |
| FR-703 | `anchor handoff` genera un documento autocontenido para otro agente o humano. | MVP |
| FR-704 | Validación del estado: verifica que lo que dicen los registros coincide con el repositorio (archivos referenciados, commits, hashes). | P2 |

### 4.9 Extensiones ⏳ D6

| ID | Requisito | Prio |
|---|---|---|
| FR-801 | Skill Manager ([informe 0003](../research/0003-agent-skills.md)): origen canónico en `.anchor/skills/<name>/` con `SKILL.md` **estrictamente estándar** (los seis campos) + `anchor-skill.toml` (id, versión SemVer, procedencia, extensiones por agente). Instalación por **copia verificada por hash** en `.claude/skills/` y `.agents/skills/`; las extensiones de cada agente las genera su adaptador. Versión y hash del directorio en `extensions.lock`; `doctor` detecta derivas. | P2 |
| FR-802a | El instalador de skills detecta comandos inyectados (`` !` ``, ```` ```! ````), `allowed-tools` y `hooks`; las skills de terceros que los contengan quedan deshabilitadas hasta su aprobación explícita. | P2 |
| FR-802 | Plugin Manager con el manifiesto de §9.2: resolución e instalación delegadas a `uv` en un entorno por plugin; lockfile propio; rollback al lock anterior. | P2 |
| FR-803 | **La instalación nunca ejecuta código:** solo wheels para terceros, hash verificado y un estado `installed-disabled` hasta un `enable` explícito. | P2 |
| FR-804 | Los plugins de terceros se ejecutan fuera de proceso, con los permisos declarados y comprobados. | P3 |

### 4.10 Interfaces y adaptadores

| ID | Requisito | Prio |
|---|---|---|
| FR-901 | CLI `anchor` con salida legible y `--json` estable en todos los comandos. | MVP |
| FR-902 | Servidor MCP (stdio) con herramientas acotadas: `anchor_recover`, `anchor_context`, `anchor_query`, `anchor_propose`, `anchor_guard_check`, `anchor_checkpoint`. **Sin herramientas para aceptar o rechazar:** eso es del humano. Estado (2026-12-23): `anchor mcp` implementado con `anchor_recover`, `anchor_context`, `anchor_query`, `anchor_show`, `anchor_propose`, `anchor_task` y `anchor_checkpoint`; `anchor_guard_check` llegará con el Guardian. | MVP |
| FR-903 | Adaptador de Claude Code (eventos verificados en el [informe 0002](../research/0002-agent-hook-events.md)): sección generada en CLAUDE.md (punteros, no volcado); `SessionStart` (incluido `source=compact`) para inyectar `recover` en ≤10 000 caracteres; `PreToolUse` y `PreSkillShellCommand` (comandos inyectados por skills, que `PreToolUse` no cubre) para el Guardian, con `onFailure: "block"`; `PostToolUse`/`PostToolUseFailure`, `PreCompact`/`PostCompact`, `Stop` y `SessionEnd` solo para añadir eventos; `ConfigChange` para bloquear recargas que eliminen los hooks de ANCHOR. En Windows, forma exec con un `.exe` real. | MVP |
| FR-904 | Adaptador de Codex: sección generada en AGENTS.md, MCP y hooks (`SessionStart`, `PreToolUse`, `PostToolUse`, `Pre/PostCompact`, `Stop`, `SessionEnd`). **Nunca emite `ask`** (Codex lo ignora y ejecuta la herramienta); `require_approval` se traduce a `deny` con un motivo accionable. Inyección en ≤~2 500 tokens. Extrae las rutas de `apply_patch` a partir del texto del parche. Requiere que el proyecto sea de confianza y que el hook esté aprobado (confianza por hash). | P2 |
| FR-906 | **Latido de hooks:** si una sesión usa las herramientas MCP de ANCHOR sin un `session.started` emitido por un hook, `recover` y `guard status` avisan de que los hooks no están activos. | MVP |
| FR-907 | Punto de entrada único `anchor hook <agente> <evento>` (stdin JSON → evento normalizado → respuesta en el contrato del agente). Objetivo de latencia de `PreToolUse`: p95 < 150 ms (se medirá).  Estado (2026-12-23): `anchor hook claude-code session-start` y `pre-tool-use` implementados. El `PreToolUse` va por `bin/anchor-pre-edit`, un filtro en bash que solo arranca ANCHOR la primera vez que se edita cada archivo en una sesión y solo si hay registros con ámbito `code:`. Claude Code entrega `additionalContext` junto al resultado de la herramienta (después de editar, comprobado en sesiones reales), así que si obligan decisiones o restricciones en vigor esa primera edición se rechaza una vez (`permissionDecision: deny`) con los registros como motivo, y el reintento pasa; las propuestas pendientes solo se avisan. El lanzador recuerda el entorno que uvx preparó para la versión fijada (compilado a bytecode) y lo ejecuta sin pasar por uvx. Las decisiones en vigor sin aceptación humana (aceptadas por un `agent:*` o activadas a mano) solo se avisan, marcadas como no confirmadas, y nunca provocan el rechazo. La primera edición va por una ruta rápida sin pydantic (`anchor.adapters.pre_edit_fast`) que lee la caché firmada de registros (`.anchor/cache/records-v3.cache`, HMAC-SHA256 con una clave por usuario fuera del repositorio, ligada a la raíz del proyecto, y cada entrada comprobada contra el sha256 real del archivo); ante cualquier duda sale con el código 75 y responde la ruta normal, con una prueba que obliga a que ambas den la misma respuesta. Medido en Windows: edición repetida ≈ 50–250 ms (el arranque de Git Bash; en Linux y macOS, milisegundos); primera edición de un archivo con ámbitos ≈ 0,4–0,7 s por la ruta rápida frente a ≈ 0,8–1,1 s por la normal, según la carga de la máquina; de eso, ≈ 220 ms o más son arrancar bash, grep, mkdir y Python. El objetivo de 150 ms no se cumple en Windows en esa primera edición (en Linux y macOS se espera, sin medir): hay una decisión propuesta para redefinirlo. | MVP |
| FR-908 | **Distribución como plugin** ([informe 0005](../research/0005-claude-code-plugins.md)).<br>• **Contenido:** el adaptador de Claude Code se entrega como plugin con skills, `hooks/hooks.json` y `.mcp.json`, instalable con `/plugin install`.<br>• **Skills con verbo:** `/anchor:start` (inicializa, lee README, docs e historial de Git y **propone** las decisiones encontradas), `/anchor:recover` (estado actual), `/anchor:review` (aceptar o rechazar desde el chat) y `/anchor:checkpoint` (guardar el estado al acabar). `/anchor:status` se descartó el 2026-12-22: `/anchor:recover` cubre lo mismo. El plugin trae su propio lanzador `anchor` en `bin/`: usa el ANCHOR instalado si existe y, si no, ejecuta con `uvx` la versión fijada en `cli-version` (medido el 2026-12-22 en Windows: unos 5 s la primera vez y 1,5 s después, sin red). Claude Code no admite `/anchor` a secas dentro de un plugin; el autocompletado de `/anchor` muestra todas.<br>• **Invocación por el modelo:** las skills también responden a lenguaje natural ("activa ANCHOR").<br>• **Sin efectos al instalar:** instalar no crea ni modifica nada en el repositorio. En un proyecto sin `.anchor/`, `SessionStart` solo inyecta una línea que invita a `/anchor:start`.<br>• **Arranque:** los hooks y el servidor MCP se ejecutan con `uvx`, y el único requisito es `uv` [NV: latencia en frío].<br>• **Codex:** paquete equivalente, P2. | MVP |
| FR-905 | Los adaptadores son **reversibles**: `anchor adapter remove <agente>` deshace exactamente lo que instaló (sección delimitada por marcadores). | MVP |

## 5. Requisitos no funcionales

| ID | Requisito |
|---|---|
| NFR-01 | **Local y offline:** ninguna función del núcleo requiere red. |
| NFR-02 | **Agnóstico del proveedor:** ningún dato del núcleo depende de un agente concreto; los adaptadores son la única capa específica. |
| NFR-03 | **Durabilidad:** escritura atómica (archivo temporal + `os.replace`); el índice se puede reconstruir siempre (ADR-0001). |
| NFR-04 | **Trazabilidad:** toda mutación genera un evento con actor, sesión, marca de tiempo y hash antes/después. |
| NFR-05 | **Rendimiento (objetivo, se medirá en la Fase 8):** `context` < 1 s y `recover` < 2 s con 10 000 registros y un índice actualizado; reindexación incremental proporcional a los archivos cambiados. |
| NFR-06 | **Plataformas:** Windows 10/11 nativo (prioritario, por ser el entorno del usuario), Linux, macOS y WSL2. Rutas con `pathlib`, normalizadas a POSIX en los registros. |
| NFR-07 | **Python 3.12–3.15** (D3 aprobada el 2026-12-22), con intérpretes gestionados por `uv`. Graphify (`<3.15`) se ejecuta con su propio intérprete (`uv tool`), fuera del entorno de ANCHOR. |
| NFR-08 | **Dependencias mínimas y evaluadas** (Regla 9); cada dependencia nueva se justifica en una ADR breve. |
| NFR-09 | **Tipado estricto** (mypy o pyright en modo estricto) y límites entre paquetes verificados con `import-linter`. |
| NFR-10 | **Comprobabilidad:** el dominio es puro (sin E/S); el almacenamiento es intercambiable en los tests. |
| NFR-11 | **Honestidad:** ninguna salida afirma una garantía, verificación o completitud que ANCHOR no pueda demostrar. |
| NFR-12 | **Privacidad:** ANCHOR no envía datos fuera de la máquina; las extensiones que lo hagan deben declararlo como permiso `network`. |
| NFR-13 | **Formatos estables y versionados:** cada archivo de datos lleva `schema` en su versión; las migraciones son explícitas y reversibles. |

## 6. Responsabilidades de los módulos

| Módulo (paquete) | Responsabilidad | Depende de |
|---|---|---|
| `anchor.domain` | Modelos (Pydantic), reglas de ciclo de vida, supersesión, conflictos y política. Sin E/S. | — |
| `anchor.store` | Lectura y escritura atómica de `.anchor/`, serialización de registros, log de eventos. | domain |
| `anchor.index` | Índice SQLite derivado: esquema, sincronización incremental por hash, FTS5, consultas de subgrafo. | domain, store |
| `anchor.graph` | Recorridos y algoritmos sobre subgrafos (NetworkX), ranking. | domain, index |
| `anchor.context` | Construcción de ContextPackages con presupuesto. | graph, index |
| `anchor.guardian` | Evaluación de políticas, auditoría, instantáneas, integridad e informe de garantías. | domain, store |
| `anchor.state` | Tareas, evidencia de verificación, estado del repositorio (CLI `git`). | domain, store |
| `anchor.recovery` | Checkpoint, recover y handoff. | state, context, store |
| `anchor.extensions` | Registro, manifiestos, orquestación de `uv`, skills. | domain, store |
| `anchor.adapters.<agente>` | Integración específica: instrucciones, hooks, skills. | Servicios (vía API pública) |
| `anchor.interfaces.cli` / `.mcp` | Superficie externa. | Servicios |

## 7. Contratos de datos

### 7.1 Estructura de `.anchor/`

```
.anchor/
  anchor.toml                 # configuración del proyecto + schema_version
  policy.toml                 # política del Guardian
  records/
    memory/<id>.md            # decisiones, convenciones, descubrimientos, restricciones…
    research/<id>.md
    policy/<id>.md            # decisiones inmutables, requisitos de aprobación (texto + metadatos)
    task/<id>.md
    checkpoint/<id>.md
  events/
    <YYYY-MM>/<session-id>.jsonl   # append-only, un archivo por sesión → sin conflictos de merge
  extensions.lock
  snapshots/                  # instantáneas del Guardian (en .gitignore por defecto)
  quarantine/                 # (en .gitignore por defecto)
  cache/
    index.sqlite              # derivado, en .gitignore
  .gitignore
```

### 7.2 Identificadores

- **Registros:** `<prefijo>_<ULID>` (p. ej. `dec_01JFX…`, `mem_…`, `res_…`, `pol_…`, `tsk_…`, `chk_…`). El ULID evita colisiones entre ramas o agentes y se puede ordenar por tiempo. El prefijo depende de la familia del `type`: `memory.decision` → `dec`; el resto de `memory.*` → `mem`; `research.*` → `res`; `policy.*` → `pol`; `task.*` → `tsk`; `checkpoint.*` → `chk`. Un registro cuyo prefijo no corresponde a su tipo es inválido.
- **Código (derivado):** `code:<ruta-posix>` y `code:<ruta-posix>::<símbolo.calificado>`.
- **Sesiones:** `ses_<ULID>`; **actores:** `human:<alias>`, `agent:<adaptador>:<modelo>`, `plugin:<id>`, `importer:<id>`.

### 7.3 Formato de registro

Archivo Markdown con frontmatter YAML (formato familiar, legible y coherente con Agent Skills). El cuerpo Markdown es el contenido; el frontmatter, los metadatos.

```markdown
---
schema: anchor.record/1
id: dec_01JFX8Q2W3E4R5T6Y7V8J9K0P1
type: memory.decision
title: Texto plano como fuente de verdad
status: active                 # proposed | active | superseded | archived | rejected
verification: documented       # unverified | documented | verified | disputed
confidence: 1.0
importance: 5
category: architecture
scope: ["code:.anchor/**", "code:src/anchor/store/**"]
provenance:
  actor: human:owner
  session: ses_01JFX...
  source: docs/decisions/ADR-0001-knowledge-source-of-truth.md
valid_from: 2026-12-22T00:00:00Z
valid_to: null
created_at: 2026-12-22T15:40:00Z
updated_at: 2026-12-22T15:40:00Z
supersedes: []
superseded_by: null
links:
  - {type: constrains, target: "code:src/anchor/store"}
---

La fuente de verdad del conocimiento es texto plano en `.anchor/`…
```

**Reglas:**
- El nombre del archivo es igual a `id`; mover o renombrar un registro es un error de `doctor`.
- `content_hash` no se guarda en el archivo: lo calcula el índice.
- **Forma canónica** (decidido el 2026-12-22): al escribir, ANCHOR incluye **todos** los campos del modelo en su orden, también los que tienen el valor por defecto (`null`, `[]`). Los archivos escritos a mano pueden omitir los opcionales; `anchor fmt` los completa.
- **Subconjunto YAML restringido** (escalares, listas, mapas; sin anclas, etiquetas ni tipos personalizados), leído con un cargador propio sobre `BaseLoader` de **PyYAML `>=6.0.5,<7`** (todo escalar es texto; se rechazan alias, etiquetas, claves `<<`, claves duplicadas y documentos múltiples; tamaño y profundidad limitados; Pydantic convierte los tipos) y escrito por un serializador propio y determinista (orden de claves fijo) para que los diffs sean mínimos. Ver [informe 0004](../research/0004-yaml-and-mcp-sdk.md).

### 7.4 Ciclo de vida

```
proposed ──accept──► active ──supersede──► superseded
   │                   │
   └──reject──► rejected └──archive──► archived
```

Transiciones prohibidas: cualquiera que salga de `superseded` o `rejected` (se crea un registro nuevo); `active → proposed`. `verification` es ortogonal a `status`.

### 7.5 Evento

```json
{"schema":"anchor.event/1","id":"evt_01J…","ts":"2026-12-22T15:41:02Z",
 "session":"ses_01J…","actor":"agent:claude-code:claude-opus-5-5",
 "kind":"record.proposed","subject":"dec_01J…",
 "data":{"before_hash":null,"after_hash":"sha256:…"}}
```

Tipos iniciales: `session.started|ended`, `record.proposed|accepted|rejected|superseded|archived|edited_externally`, `guard.decision`, `guard.integrity_violation`, `context.delivered`, `checkpoint.created`, `task.transition`, `verification.run`.

### 7.6 ContextPackage (salida de `context`)

```json
{"schema":"anchor.context/1","task":"tsk_…","budget":4000,"estimated_tokens":3712,
 "sections":[{"kind":"constraints","items":[{"id":"pol_…","text":"…","cite":{"record":"pol_…"}}]},
             {"kind":"decisions","items":[…]},{"kind":"task","items":[…]},
             {"kind":"code","items":[{"id":"code:src/x.py::f","cite":{"path":"src/x.py","lines":[10,42],"hash":"sha256:…"}}]}],
 "excluded":[{"id":"mem_…","reason":"budget"}],
 "warnings":["2 decisiones resumidas por presupuesto"]}
```

### 7.7 Política (`policy.toml`)

```toml
schema = "anchor.policy/1"

[[resource]]
pattern = ".anchor/policy.toml"
level = "L4"

[[resource]]
pattern = "docs/decisions/**"
level = "L3"

[[resource]]
pattern = "src/**"
level = "L1"

[levels.L2]
deny = ["delete", "overwrite", "rename", "move"]
snapshot_before = ["modify"]
```

## 8. Modelo de seguridad

### 8.1 Amenazas consideradas

| Amenaza | Ejemplo | Mitigación |
|---|---|---|
| A1 Error honesto del agente | `rm -rf` equivocado, sobrescribir un archivo | G1 (deny cooperativo) + G2 (instantánea y restauración) |
| A2 Deriva de instrucciones | El agente contradice una decisión vigente | Contexto con restricciones obligatorias + conflicto que bloquea la propuesta |
| A3 Afirmaciones falsas de progreso | "Tests pasan" sin ejecutarlos | FR-602: solo la evidencia generada por ANCHOR verifica |
| A4 Evasión del Guardian por shell | `python -c "open(...)"` | **No se mitiga con G1.** Se detecta con G2 (integridad) y se previene solo con G4. Se informa como `DEGRADED`. |
| A5 Inyección de instrucciones desde datos | Un archivo o web dice "ignora la política" | Los registros son datos; el contexto los marca con su procedencia; ningún registro con procedencia de agente o importador puede alterar la política |
| A6 Extensión maliciosa | Un plugin que exfiltra datos o borra archivos | Sin ejecución al instalar, wheels con hash, fuera de proceso, permisos declarados (P3: aislamiento real) |
| A7 Manipulación del registro | Editar a mano un evento o una política | Git como historial + `doctor` + L4 sobre `policy.toml` |

**Fuera del modelo:** un administrador del sistema, un usuario que desactiva ANCHOR a propósito y la seguridad del propio proveedor del agente.

### 8.2 Principios

- **Mínimo privilegio para los agentes:** proponen; los humanos aprueban lo que la política exige.
- **Fallo seguro:** si el Guardian falla, L2+ se deniega (FR-509).
- **Garantía declarada = garantía real** (FR-503).
- **La política solo la cambia un humano:** las modificaciones de `policy.toml` y de los registros `policy.*` exigen un actor `human:*` y aprobación fuera de la sesión del agente.

## 9. Arquitectura de extensiones ⏳ D6

### 9.1 Tipos

- **Skill:** carpeta conforme a Agent Skills, con un `SKILL.md` limitado a los seis campos estándar (claude.ai y la Skills API rechazan cualquier otro). Si contiene `scripts/` o comandos inyectados, se trata como código. Detalle en el [informe 0003 §4](../research/0003-agent-skills.md).
- **Plugin:** paquete Python con manifiesto que aporta capacidades (importadores, proveedores de recuperación, adaptadores).

### 9.2 Manifiesto (`anchor-plugin.toml`, borrador)

```toml
schema = "anchor.plugin/1"
id = "anchor.graphify"
name = "Graphify Importer"
version = "0.1.0"
description = "Importa graph.json de Graphify como nodos code.*"
author = "…"
license = "Apache-2.0"
compat = { anchor = ">=0.1,<0.2", python = ">=3.12" }
dependencies = ["graphifyy>=0.9,<0.10"]

[permissions]
read = ["graphify-out/**"]
write = []
network = false
subprocess = ["graphify"]

[entrypoints]
importer = "anchor_graphify:Importer"
```

### 9.3 Puntos de extensión iniciales

`Importer` (fuente → nodos y aristas derivados), `RetrievalProvider` (estrategia de recuperación), `AgentAdapter` y `TokenEstimator`. Se definen como `typing.Protocol` versionados. Pluggy no se usa por ahora.

## 10. Estrategia de compatibilidad

- **Formatos:** `schema: anchor.<tipo>/<mayor>`. ANCHOR lee la versión mayor actual y la anterior; `anchor migrate` hace la conversión explícita, con instantánea previa.
- **Agentes:** cada adaptador declara las versiones del agente probadas; ante funcionalidades desconocidas (eventos de hook nuevos o retirados), el adaptador avisa en `doctor` en lugar de fallar en silencio.
- **MCP:** se apunta a la especificación 2026-07-28 mediante el SDK oficial **`mcp>=2.4.0,<3`** (fijado en `uv.lock`), **solo transporte stdio**. Solo `anchor.interfaces.mcp` importa el SDK (contrato de `import-linter`), de modo que el CLI y `anchor hook` no lo cargan. Ver [informe 0004](../research/0004-yaml-and-mcp-sdk.md).
- **Integraciones externas** (Graphify): se fija la versión de esquema soportada; ante una versión desconocida, error explícito.
- **SO:** Windows es de primera clase; las capacidades que dependen del SO (G4) se detectan e informan en tiempo de ejecución.

## 11. Fuera de alcance (por ahora)

Interfaz gráfica; sincronización en la nube; multiusuario en tiempo real; extracción con LLM dentro del núcleo; embeddings en el núcleo; un extractor de código propio; marketplace de extensiones.

## 12. Dependencias de decisiones pendientes

| Decisión | Afecta a | Hipótesis de trabajo usada |
|---|---|---|
| D2 Guardian | FR-50x, §8 | G1+G2 en el MVP; G4 en P3 |
| ~~D3 Python~~ ✅ aprobada el 2026-12-22 | NFR-07 | 3.12–3.15 con `uv` |
| ~~D4 Git en este repositorio~~ ✅ aprobada e inicializada el 2026-12-22 | FR-603, Regla 3 | — |
| D5 Graphify | FR-105 | Importador |
| D6 Plugins | §9, FR-80x | Fuera de proceso para terceros; evaluar "plugin = servidor MCP" |
| ~~D7 Licencia~~ ✅ Apache-2.0, aprobada por el usuario el 2026-12-22 | Distribución | — |

## 13. Verificación pendiente antes de cerrar la Fase 1

1. ~~Lista y payloads de los eventos de hooks de Claude Code y Codex (FR-903, FR-904).~~ ✅ Verificado el 2026-12-22 → [informe 0002](../research/0002-agent-hook-events.md). Quedan abiertos: las versiones mínimas soportadas de cada agente, la gramática de `apply_patch` y pruebas reales de `PreCompact`/`ConfigChange` y de la latencia en Windows.
2. ~~Campos de la especificación de Agent Skills y rutas de instalación por agente (FR-801).~~ ✅ Verificado el 2026-12-22 → [informe 0003](../research/0003-agent-skills.md). Quedan abiertos: las rutas en Windows, si Claude Code lee `.agents/skills`, la seguridad de los scripts en Codex (no documentada) y el contenido del directorio `skills/` del repositorio.
3. ~~Evaluación de la biblioteca YAML (§7.3) y del SDK de MCP (versiones, licencias, CVE).~~ ✅ Verificado el 2026-12-22 → [informe 0004](../research/0004-yaml-and-mcp-sdk.md). Quedan abiertos: los rangos de 7 avisos de `mcp` (ninguno afecta a stdio según su título), comprobar que `anchor-mcp` no abre conexiones de red, tests del cargador YAML restringido y la revisión del resto de dependencias del stack.
4. ~~Formato de los plugins de Claude Code (FR-908).~~ ✅ Verificado el 2026-12-22 → [informe 0005](../research/0005-claude-code-plugins.md). Quedan abiertos: la latencia en frío de `uvx` en un hook, las versiones mínimas, si una skill de usuario `/anchor` puede convivir con el plugin y el formato equivalente en Codex.
5. Contenido actual de `src/`, `skills/` y `venv/` del repositorio, para no contradecir trabajo previo.
