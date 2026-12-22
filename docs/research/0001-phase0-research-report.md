# ANCHOR — Informe de investigación Fase 0

- **Estado:** BORRADOR, pendiente de revisión del usuario
- **Fecha:** 2026-12-22
- **Alcance:** Fase 0 (investigación y descubrimiento) y propuesta inicial de arquitectura. No incluye implementación.
- **Autor:** sesión de agente (Claude Code). Este documento no es un registro de decisiones: es una propuesta. Ninguna decisión es firme hasta que la apruebe el usuario.

---

## 0. Método y límites de este informe

Para que el informe sea honesto sobre su propia fiabilidad, cada afirmación externa lleva una de estas etiquetas:

| Etiqueta | Significado |
|---|---|
| **[V]** | Verificado en la documentación oficial o en el repositorio/página del proyecto, leído en esta sesión (2026-12-22). |
| **[S]** | Fuente secundaria (blog, comparativa, mirror). Plausible, pero sin confirmar en la fuente oficial. |
| **[NV]** | No verificado. Hipótesis, conocimiento general o dato que hay que comprobar antes de depender de él. |
| **[O]** | Opinión/recomendación de arquitectura del autor. |

**Qué NO se ha podido hacer en esta sesión (declarado explícitamente):**

1. **No se ha inspeccionado el contenido local del proyecto.** Solo se ha visto el listado del directorio `anchor-aitoolz/`: `LICENSE` (0 bytes), `README` (0 bytes), `skills/`, `src/`, `venv/`. Se desconoce qué hay dentro de `skills/`, `src/` y `venv/`, y con qué versión de Python se creó `venv/`. **Estado del proyecto: desconocido más allá de esa estructura.** Tampoco es un repositorio Git.
2. **No se ha leído el código fuente de Graphify instalado localmente** (la lectura fue rechazada/bloqueada). El análisis de Graphify se basa en su README de GitHub y su página de PyPI.
3. **No se han comprobado programáticamente versiones, licencias ni vulnerabilidades del stack en PyPI** (el script fue rechazado). Los datos de dependencias proceden de búsquedas web y deben revalidarse antes de fijar versiones (ver §9).

Entorno observado: Windows 11 Pro, Python del sistema **3.15.2** (único intérprete registrado en `py`), `uv` 0.11.21, Git 2.56, Node 26. `graphify` está instalado como herramienta en `~/.local/bin`. `codex` no está en el PATH.

---

## 1. Resumen ejecutivo

1. **Graphify no debe reimplementarse ni bifurcarse: debe integrarse como fuente de datos de la capa de código.** Ya resuelve bien la extracción AST local con tree-sitter, el clustering y la consulta. Pero es un grafo de *código y documentos*, no un sistema de *conocimiento de proyecto*: no tiene decisiones, políticas, tareas, ciclo de vida, supersesión ni verificación. Ese es exactamente el hueco de ANCHOR. **[O]**
2. **Los sistemas de memoria de agentes existentes (Mem0, Letta, Zep/Graphiti, Cognee) no encajan como núcleo.** Están pensados para memoria conversacional, con escrituras mediadas por un LLM. ANCHOR necesita lo contrario: escrituras explícitas, auditables y reversibles. Sí conviene copiar una idea concreta: el **modelo bi-temporal de Graphiti** (los hechos tienen periodo de validez y no se borran al ser sustituidos). **[S]/[O]**
3. **El Guardian es el subsistema con más riesgo de prometer lo que no cumple.** En **Windows nativo**, el sandbox de Bash de Claude Code **no está disponible** **[V]**: los comandos se ejecutan sin aislamiento. Un hook `PreToolUse` puede denegar llamadas a herramientas **[V]**, pero un agente con shell sin restricciones puede escribir en cualquier archivo que el usuario pueda escribir. **Conclusión: con hooks solo se consigue protección *cooperativa*. Una protección *real* en L3/L4 exige que el agente se ejecute con una identidad del sistema operativo distinta (otro usuario local, WSL2 o contenedor) y que esa identidad no tenga permiso de escritura sobre los recursos protegidos.** **[O]**
4. **La fuente de verdad del conocimiento debería ser texto plano versionado en Git dentro del propio proyecto (`.anchor/`), con SQLite como índice derivado y reconstruible.** Así el conocimiento es revisable en diffs, sobrevive a la corrupción de la base de datos, no depende de ANCHOR para leerse y viaja con el repositorio. Esta es la decisión de arquitectura más importante del informe y requiere tu aprobación (§11, D1). **[O]**
5. **Stack:** Python + Pydantic v2 + `sqlite3` de la stdlib (con FTS5) + NetworkX + Typer/Rich + SDK oficial de MCP v2. **Recomiendo posponer o descartar** SQLAlchemy, Watchdog, Pluggy y GitPython (este último está en modo mantenimiento **[V-secundario: README del proyecto]**; es preferible invocar el CLI `git`). Tree-sitter solo si llega a hacer falta un extractor propio. **[O]**
6. **Conflicto de versión de Python a resolver:** Graphify exige `>=3.11.5,<3.15` **[V: PyPI]** y tu único Python del sistema es 3.15.2. ANCHOR debería apuntar a **3.12–3.14** con intérpretes gestionados por `uv`, no al Python del sistema (§11, D3).

---

## 2. Graphify — análisis

Fuentes: [README](https://github.com/safishamsi/graphify) y [PyPI `graphifyy`](https://pypi.org/project/graphifyy/), leídos el 2026-12-22.

### 2.1 Hechos

| Aspecto | Dato | Fuente |
|---|---|---|
| Paquete | `graphifyy` en PyPI (doble "y"); CLI `graphify`. Otros paquetes `graphify*` no son del proyecto. | [V] |
| Versión | 0.9.132 (2026-12-20); ~230 versiones desde abril de 2026 | [V, extracción resumida] |
| Licencia | Apache-2.0 según PyPI; el repo incluye `LICENSE` y `LICENSE-MIT` (posible licencia dual). **Abrir ambos archivos antes de integrar.** | [V parcial] |
| Python | `>=3.11.5,<3.15` | [V] |
| Extracción de código | tree-sitter, local y determinista; ~40 lenguajes; "nada sale de la máquina" | [V] |
| Extracción semántica | Docs, PDF, imágenes y transcripciones pasan por un LLM: el modelo del asistente o un backend configurado (Claude, OpenAI, Gemini, Ollama, etc.). `GRAPHIFY_BACKEND=none` lo desactiva. | [V/S] |
| Clustering | Leiden (extra `leiden`) y, si no está, Louvain de NetworkX **sin avisar** | [V] |
| Salidas | `graphify-out/graph.json` (con `schema_version`), `GRAPH_REPORT.md`, `graph.html`, caché | [V] |
| Confianza de aristas | `EXTRACTED` (explícito en la fuente) e `INFERRED` (derivado por resolución). La confianza de un camino es la de su salto más débil. **No encontré definida una etiqueta `AMBIGUOUS`.** | [V] |
| Incremental | `--update` reextrae solo los archivos modificados; hook de Git; `graphify watch`. **No consta que detecte cambios por hash de contenido.** | [V]/[NV] |
| Consulta | `query`, `path`, `explain`, más `def`, `callers`, `callees`, `importers`, etc.; presupuesto de tokens por defecto 2000, profundidad 2 | [V/S] |
| MCP | Servidor stdio local `graphify-mcp` sobre tu `graph.json`; también existe un MCP alojado (`api.graphify.com`), que es un producto comercial | [V] |
| Claude Code | Hook `PreToolUse` sobre Read/Glob/Grep/Bash que orienta al agente hacia el grafo; `--strict` puede denegar | [V] |
| Codex | Vía `AGENTS.md`, sin hooks | [V] |

### 2.2 Conceptos que merece la pena adoptar

- **Separar extracción determinista (AST) de extracción probabilística (LLM)** y etiquetar la procedencia en cada arista. ANCHOR debe generalizar esto a todos sus nodos.
- **La confianza de un camino es la de su eslabón más débil.** Es una regla simple y útil para el Context Engine.
- **Consultas con presupuesto de tokens y profundidad acotada.** Es lo que el Context Engine necesita.
- **Un hook que orienta antes de buscar**, en lugar de cargar todo en el contexto.

### 2.3 Limitaciones relevantes para ANCHOR

- **Modelo de datos:** un grafo de código y documentos, sin decisiones, políticas, tareas, eventos ni ciclo de vida. **[O]**
- **Persistencia:** un único `graph.json` regenerado. No hay historia temporal de nodos ni supersesión. **[V/O]**
- **Privacidad:** la extracción semántica envía contenido a un LLM, salvo que se desactive. ANCHOR debe ser offline por defecto, así que solo puede importar la parte AST o exigir `GRAPHIFY_BACKEND=none`/`ollama`. **[V/O]**
- **Ritmo de versiones muy alto** (~230 en 9 meses) y un esquema versionado: hace falta un adaptador tolerante, que fije la `schema_version` soportada y falle de forma explícita si no la reconoce. **[O]**
- **Restricción `<3.15`.** **[V]**
- **Comportamiento silencioso** (el cambio Leiden→Louvain lo reordena todo). Las comunidades **no** deben usarse como identificadores estables en ANCHOR. **[O]**

### 2.4 Recomendación

**Plugin `anchor-graphify` (importador).** Lee `graph.json`, valida la `schema_version` y mapea los nodos de código y documentos a nodos `code.*` de ANCHOR, con `provenance = graphify@<versión>` y la confianza original. ANCHOR no ejecuta Graphify implícitamente, ni durante la instalación ni en segundo plano. **[O]**

---

## 3. Otras soluciones de grafo de código

| Solución | Qué es | Interés para ANCHOR | Fuente |
|---|---|---|---|
| **Codebase-Memory** ([arXiv 2603.27277](https://arxiv.org/html/2603.27277)) / `codebase-memory-mcp` | Grafo tree-sitter en **SQLite**, 66 lenguajes, 14 herramientas MCP, reindexación por *hash de contenido* y vigilancia de archivos. Binario Go único. | **Valida el diseño SQLite + tree-sitter + reindexación por hash.** Reindexación incremental ~1,2 s frente a ~6 s completa en un proyecto de 49K nodos (cifra del propio autor). | [S] |
| **code-graph** (brandyn-s) | Servidor MCP persistente, SQLite por proyecto, extracción en procesos *worker* supervisados (un archivo que hace fallar al parser se salta). | **Idea a copiar:** aislar los parsers en procesos para que un archivo malformado no tumbe el indexador. | [S] |
| CodeQL / Code Property Graphs | Análisis estático profundo | Demasiado pesado para este propósito (coincide con lo que dice el paper anterior). Descartado. | [S/O] |
| Serena, code-graph-rag y otros | — | **No investigados en esta sesión.** Pendiente si hiciera falta un extractor propio. | — |

**Conclusión [O]:** el patrón dominante y probado es *tree-sitter → SQLite → herramientas MCP acotadas → reindexación incremental por hash*. ANCHOR debe usar ese patrón para su almacenamiento y **delegar la extracción de código** (Graphify primero, otros importadores después) hasta que haya una razón concreta para escribir un extractor propio.

---

## 4. Memoria de agentes y preservación de contexto

| Sistema | Modelo | Encaje con ANCHOR | Fuente |
|---|---|---|---|
| **Zep / Graphiti** ([paper](https://arxiv.org/html/2501.13956v1)) | Grafo temporal: episodios → entidades/hechos con **validez bi-temporal** → comunidades. Añade información nueva sin descartar la antigua. | **Adoptar el concepto bi-temporal** (`valid_from`/`valid_to` + `recorded_at`), no la dependencia: la extracción es mediada por LLM y requiere una base de datos de grafos (infraestructura **[NV]**). | [S] |
| **Mem0** | Recuperación por similitud vectorial; la capa de grafo opcional fue retirada del rewrite open-source v3 **[S, fuentes contradictorias]** | Memoria de usuario/conversación. No encaja. | [S] |
| **Letta (MemGPT)** | Memoria por niveles tipo sistema operativo; edita bloques de texto y archivos. Su propio benchmark sostiene que el almacenamiento en archivos planos compite con sistemas especializados. | **Refuerza la decisión D1**: texto plano como fuente de verdad + índice. | [S] |
| **Cognee** | Pipelines de grafo + vectores | No analizado a fondo. | — |
| **basic-memory** | Notas Markdown como grafo de conocimiento vía MCP | **No verificado en esta sesión**; es el más parecido conceptualmente a D1. Merece revisión antes de la Fase 1. | [NV] |

**Hallazgos transversales [S/O]:**
- Varias fuentes indican que la recuperación simple compite con jerarquías complejas en los benchmarks actuales. **No hay justificación para meter embeddings en el núcleo desde el inicio.**
- Todos estos sistemas tratan la memoria como algo que *el modelo* escribe. ANCHOR debe tratarla como **un registro que el proyecto posee**, donde el agente *propone* y la política decide si la propuesta se acepta automáticamente o necesita revisión.

**Técnicas de contexto relevantes [O]:**
1. **Expansión estructural acotada**: semillas (nodos vinculados a la tarea, archivos tocados) + vecindario de k saltos filtrado por tipo de relación.
2. **Búsqueda léxica con FTS5** de SQLite: offline, sin dependencias.
3. **Embeddings opcionales** (plugin), no en el núcleo.
4. **Empaquetado por presupuesto**: prioridad *restricciones activas > decisiones vigentes > tarea y bloqueos > código relevante > investigación*, con truncado por secciones y **citas obligatorias** a ID de nodo, archivo, línea y hash.
5. **Inyección por punteros, no por volcado**: el archivo de instrucciones del agente (CLAUDE.md/AGENTS.md) contiene una sección breve generada que indica cómo pedir contexto, no el contexto entero.

---

## 5. Claude Code, Codex, MCP y Agent Skills

### 5.1 Claude Code

| Capacidad | Dato | Fuente |
|---|---|---|
| Hooks `PreToolUse` | Se ejecutan antes de la herramienta y **pueden bloquearla** (`permissionDecision: "deny"`); se filtran con matcher y condición `if` (p. ej. `Bash(rm *)`) | [V] [hooks](https://code.claude.com/docs/en/hooks) |
| Otros eventos (SessionStart, PostToolUse, PreCompact, Stop…) | Existen según fuentes secundarias; **hay que verificar la lista exacta y los payloads** en la [referencia](https://code.claude.com/docs/en/hooks-reference) antes de la Fase 1 | [NV] |
| Sandbox de Bash | Funciona en macOS, Linux y WSL2. **En Windows nativo, los comandos se ejecutan sin sandbox.** Si el sandbox no está disponible, por defecto se continúa sin él; `sandbox.failIfUnavailable: true` hace que falle al arrancar. | [V] [sandboxing](https://code.claude.com/docs/en/sandboxing) |
| WSL2 | Los comandos en sandbox no pueden lanzar binarios de Windows (`/mnt/c/...`, `powershell.exe`) | [V] |
| Skills, MCP, CLAUDE.md | Puntos de integración estándar | [V general] |

**Implicación crítica [O]:** en tu entorno actual (Windows nativo), un hook de ANCHOR solo puede inspeccionar *lo que el agente declara* como comando. Un comando ofuscado (`python -c ...`, scripts intermedios, alias) puede evadir cualquier filtro por patrones. **Un hook es un punto de control y auditoría, no una frontera de seguridad.**

### 5.2 OpenAI Codex

| Capacidad | Dato | Fuente |
|---|---|---|
| `AGENTS.md` | Se descubre subiendo desde el directorio de trabajo hasta la raíz del proyecto | [V] |
| Política de aprobación | Define cuándo pedir permiso (salir del sandbox, red, comandos no confiables). Hay rechazo granular por categoría (`approval_policy = { reject = {...} }`). Fuentes en conflicto sobre si `untrusted` sigue soportado. | [V/conflicto] |
| Hooks | Existen (`hooks.json` o `[hooks]` en `config.toml`). Los hooks de proyecto solo se cargan si la capa `.codex/` del proyecto es de confianza. | [V] [config-advanced](https://developers.openai.com/codex/config-advanced) |
| Sandbox en Windows | **Sí existe nativo.** Modo *elevado* (preferido): usuarios locales dedicados de menor privilegio, ACL, reglas de firewall. Modo *no elevado*: token de escritura restringida derivado del usuario + SID sintético `sandbox-write` con ACL. | [V] [blog](https://openai.com/index/building-codex-windows-sandbox/), [docs](https://developers.openai.com/codex/windows.md) |
| MCP | Soportado (`codex mcp add` según fuentes secundarias) | [V/S] |

**Implicación [O]:** el sandbox de Codex en Windows **demuestra que el enfoque correcto en Windows es identidad + ACL**, no filtrar comandos. ANCHOR puede reutilizar el mismo principio para L3/L4, sea cual sea el agente.

### 5.3 MCP

- Especificación estable actual: **2026-07-28**; el cambio principal es que el protocolo pasa a ser **sin estado** (cada petición lleva versión y capacidades en `_meta`). **[V/S]** ([changelog](https://modelcontextprotocol.io/specification/latest/changelog))
- SDK oficial de Python: **`mcp` v2 estable**; la rama 1.x queda en mantenimiento. FastMCP 4.x está construido sobre él. **[S]** Hay que verificarlo en PyPI antes de fijar versiones.
- **Rol en ANCHOR [O]:** MCP es la **interfaz principal agnóstica del proveedor** (Claude Code, Codex y otros la hablan). El CLI es la segunda interfaz. Los hooks son adaptadores específicos de cada agente.

### 5.4 Agent Skills

- Estándar abierto publicado por Anthropic en diciembre de 2025; especificación en [agentskills.io/specification](https://agentskills.io/specification); repositorio [agentskills/agentskills](https://github.com/agentskills/agentskills). **[V]**
- Una skill es una carpeta con `SKILL.md` (frontmatter YAML con `name` y `description` obligatorios) más scripts, referencias y recursos opcionales; se recomienda divulgación progresiva y no superar ~500 líneas. Existe un validador `skills-ref validate`. **[V/S]**
- Gobernanza bajo la Agentic AI Foundation (Linux Foundation): **[S, una sola fuente]**.
- **Pendiente [NV]:** leer los campos exactos de la especificación y las rutas de instalación que usa cada agente (`.claude/skills/`, la de Codex, etc.) antes de diseñar el Skill Manager.

---

## 6. Mecanismos de protección del sistema de archivos

### 6.1 Escalera de garantías (de menor a mayor)

| Nivel de garantía | Mecanismo | ¿Lo puede eludir un agente con shell? | Notas |
|---|---|---|---|
| G0 Instrucción | CLAUDE.md/AGENTS.md/skills | Sí, trivialmente | Solo orienta. |
| G1 Interceptación cooperativa | Hooks `PreToolUse` (Claude Code, Codex) | **Sí**, mediante comandos indirectos | Útil para auditar y para frenar errores honestos. |
| G2 Detección y recuperación | Instantáneas (Git o copias), hashes, verificación de integridad, cuarentena | No impide el daño, pero **lo detecta y lo revierte** | Es fundamental: siempre debe estar activo. |
| G3 Sandbox del agente | Sandbox de Claude Code (no disponible en Windows nativo), sandbox de Codex en Windows | Depende de la configuración del agente, que el propio agente *podría* cambiar | ANCHOR puede *exigirlo* y *comprobarlo*, pero no es quien lo aplica. |
| G4 Identidad del SO | El agente se ejecuta como otro usuario local, dentro de WSL2 o en un contenedor; los recursos protegidos son de solo lectura para esa identidad (ACL NTFS o montaje `ro`) | **No**, salvo escalada de privilegios | La única garantía real. Exige configuración administrativa. |

**Advertencia sobre ACL con el mismo usuario [O, NV en detalle]:** poner una ACE de denegación al *propio* usuario no basta, porque el propietario de un archivo puede volver a cambiar su ACL (derecho implícito `WRITE_DAC` del propietario). Por eso G4 exige una **identidad distinta** y que esa identidad **no sea propietaria** de los recursos protegidos. Este punto debe validarse experimentalmente en la Fase 5.

### 6.2 Propuesta de mapeo de L0–L4 a garantías [O]

| Nivel | Significado | Garantía mínima | Comportamiento |
|---|---|---|---|
| L0 | Estándar | — | Sin control. |
| L1 | Monitorizado | G1 + G2 | Se audita; instantánea antes de una modificación detectada. |
| L2 | Protegido | G1 + G2 | Denegación cooperativa de operaciones destructivas (borrar, sobrescribir, renombrar, mover); instantánea obligatoria. |
| L3 | Crítico (requiere autorización) | **G4** o, si no está disponible, G1 + G2 con el estado marcado como **DEGRADADO** | El agente no escribe directamente: usa `anchor propose` y un humano aprueba con `anchor approve`. |
| L4 | Administrativo | **G4 obligatorio** | Solo cambia con credenciales de administrador, fuera de la sesión del agente. |

**Requisito no negociable [O]:** `anchor guard status` debe informar, por cada recurso, la garantía *efectivamente activa* en el entorno actual (p. ej. *"L3 solicitado, garantía efectiva G1+G2: DEGRADADO, el agente puede eludirla vía shell"*). Así se cumple la regla de no afirmar que algo está protegido cuando no lo está.

**Crítica a la propuesta original [O]:** cinco niveles definidos solo por su etiqueta no aportan nada si L3 y L4 se aplican con el mismo mecanismo. Propongo **definir cada nivel por la garantía que exige** (tabla anterior) y no por su nombre.

### 6.3 Recuperación

- **Instantáneas con Git sin tocar el historial del usuario [O, NV en detalle]:** usar un repositorio sombra en `.anchor/snapshots` (o un `GIT_DIR` alternativo) para no ensuciar las ramas ni el índice del usuario.
- **Cuarentena:** mover a `.anchor/quarantine/<timestamp>/` en lugar de borrar.
- El proyecto **no es un repositorio Git hoy**: inicializarlo es una decisión tuya (§11, D4).

---

## 7. Arquitecturas de plugins y skills

| Opción | Descubrimiento | Contrato | Aislamiento | Veredicto [O] |
|---|---|---|---|---|
| `importlib.metadata` entry points | stdlib, estándar de empaquetado | Se define en la aplicación (`typing.Protocol`) | **Ninguno**: `ep.load()` ejecuta el código del plugin en el proceso | Válido para plugins **de primera parte / confiables**. |
| Pluggy | Entry points | Hookspecs/hookimpls, ordenación, múltiples implementaciones | Ninguno | Aporta poco con pocos puntos de extensión. **Posponer.** |
| Fuera de proceso (subprocess + JSON-RPC por stdio) | Manifiesto | Protocolo explícito | Proceso separado; se puede ejecutar con otra identidad o en sandbox | **Obligatorio para terceros no confiables.** |
| **Plugin = servidor MCP** | Manifiesto | MCP | Proceso separado | **Muy atractivo:** reutiliza un protocolo estándar ya soportado por los agentes y no obliga a inventar un IPC propio. Hay que evaluarlo en la Fase 1. |

Fuentes: [Packaging guide](https://packaging.python.org/guides/creating-and-discovering-plugins/) [V], [Pluggy case study](https://eli.thegreenplace.net/2026/plugins-case-study-pluggy/) [S].

**Instalación segura [O]:**
1. Descargar el artefacto **sin ejecutarlo** (wheel o sdist; las sdist pueden ejecutar código al construirse, así que **solo se aceptan wheels** para terceros).
2. Verificar el hash contra el *lockfile* de ANCHOR y, cuando exista, la atestación de procedencia (Sigstore/PEP 740 **[NV]**).
3. Mostrar el manifiesto: permisos declarados, dependencias y compatibilidad.
4. Instalar en un **venv propio por plugin** con `uv`.
5. El plugin queda **instalado pero deshabilitado**; `anchor plugin enable` es un paso explícito y separado.
6. Rollback = volver al lockfile anterior (los venvs se pueden reconstruir).

**Crítica [O]:** la directiva pide "resolución de dependencias, actualizaciones y rollback". **No hay que construir un gestor de paquetes.** `uv` ya resuelve, bloquea y aísla. ANCHOR solo debe orquestarlo y mantener su propio registro (manifiesto + lock + estado de habilitación).

**Skills [O]:** el Skill Manager instala carpetas conformes a la especificación de Agent Skills en las rutas de cada agente mediante adaptadores, con un registro de versiones en `.anchor/extensions.lock`. Una skill es solo texto, pero sus `scripts/` son código: se tratan con el mismo modelo de confianza que un plugin.

---

## 8. Context Engine — diseño propuesto [O]

```
tarea (texto + nodos task.*) ──► semillas ──► expansión k-saltos (tipos filtrados)
                                   │                 │
                     FTS5 (léxico) ┘                 ▼
                                         ranking (tipo, importancia, confianza,
                                         estado del ciclo de vida, recencia, distancia)
                                                     ▼
                         empaquetado por presupuesto (secciones con prioridad)
                                                     ▼
                     ContextPackage { secciones, citas[nodo, archivo:línea, hash],
                                      excluidos[motivo], tokens_estimados }
```

- **Restricciones activas y decisiones vigentes que afecten a los archivos de la tarea** se incluyen siempre, aunque el presupuesto obligue a resumir.
- **Estimación de tokens agnóstica del proveedor:** heurística configurable (caracteres/4) con un tokenizador opcional como plugin. No hay que depender de `tiktoken` en el núcleo.
- Cada paquete se **registra como evento** (qué se entregó a qué agente y cuándo), lo que permite auditar las decisiones del agente.

---

## 9. Evaluación del stack Python

> Las versiones y el estado de mantenimiento deben revalidarse en PyPI/GitHub antes de la Fase 3 (no se pudo comprobar automáticamente en esta sesión).

| Candidata | Veredicto [O] | Justificación | Alternativa |
|---|---|---|---|
| **Python 3.12+** | **Sí, rango 3.12–3.14**, gestionado con `uv` | Graphify no admite 3.15 [V] y es probable que algunas wheels nativas (tree-sitter, etc.) vayan por detrás de 3.15 [NV] | — |
| **Pydantic v2** | **Sí**, en las fronteras | Validación de manifiestos, configuración, Memory/Research Points, E/S de MCP; generación de JSON Schema para los contratos | `msgspec` (más rápido, menos ecosistema) |
| **SQLite** (`sqlite3` de la stdlib) | **Sí** | WAL, FTS5, CTE recursivas para recorridos; local y sin servidor | — |
| **SQLAlchemy** | **No por ahora** | Esquema pequeño y estable; SQL explícito + capa de repositorios fina + migraciones numeradas propias. Un ORM sumaría complejidad sin beneficio. Reconsiderar si aparece otro motor de base de datos. | SQLAlchemy Core más adelante |
| **NetworkX** | **Sí**, en memoria sobre subgrafos | Algoritmos (caminos, centralidad) sobre el subgrafo cargado desde SQLite. **No** como almacenamiento. Graphify ya lo usa. | `rustworkx` si el rendimiento lo exige |
| **Tree-sitter** | **Posponer** | Graphify ya cubre la extracción. Adoptarlo solo para un extractor propio justificado. Paquete de gramáticas: `tree-sitter-language-pack` (MIT según registros [S]). | — |
| **Watchdog** | **Posponer** | Basta con detectar cambios por hash al invocar o en hooks de Git. La vigilancia continua añade procesos residentes y casos límite en Windows. | `watchfiles` |
| **GitPython** | **No** | En modo mantenimiento, sin funcionalidades nuevas [S: su propio README] | **CLI `git` por subprocess** (`--porcelain=v2`, `-z`) o `pygit2` |
| **Typer + Rich** | **Sí** | CLI tipada y salida legible; dependencias pequeñas y maduras | `click` directamente |
| **Pluggy** | **Posponer** | Entry points + `Protocol` bastan para plugins de primera parte; los de terceros van fuera de proceso | — |
| **MCP SDK** | **Sí, `mcp` v2** | SDK oficial; especificación 2026-07-28 [V/S] | FastMCP 4 si simplifica [S] |
| `sqlite-vec` | **Opcional (plugin)** | Pre-1.0, con cambios incompatibles anunciados [S] | Vec1 de sqlite.org [S] |
| `platformdirs` | Probable | Rutas de configuración multiplataforma | — |
| `pytest` + `hypothesis` | Sí (desarrollo) | Tests de propiedades para el ciclo de vida y la supersesión | — |
| `import-linter` | Recomendado (desarrollo) | **Hace cumplir los límites entre paquetes** del monolito modular en CI | — |

---

## 10. Propuesta de arquitectura del producto [O]

### 10.1 Principios

1. **El proyecto posee el conocimiento:** está en el repositorio, en texto plano y versionado.
2. **El agente propone y ANCHOR decide:** ninguna escritura del agente modifica conocimiento establecido sin pasar por la política.
3. **Nada se borra:** se sustituye (*supersede*), se archiva o se pone en cuarentena.
4. **Verificado ≠ declarado:** un estado solo pasa a `verified` con evidencia que **ANCHOR ha obtenido por sí mismo** (ejecución de tests, SHA de commit, hash de archivo).
5. **Garantías honestas:** cada protección informa del mecanismo que realmente la aplica.
6. **Monolito modular, offline y agnóstico del proveedor.**

### 10.2 Capas

```
┌──────────────────────── Interfaces ────────────────────────┐
│  CLI (Typer)        Servidor MCP        Adaptadores de agente │
│                                         (claude-code, codex:  │
│                                          hooks, instrucciones,│
│                                          skills)              │
└──────────────┬─────────────────┬──────────────┬─────────────┘
               ▼                 ▼              ▼
┌────────────────────── Servicios de aplicación ─────────────┐
│ Context  │ Recovery │ State    │ Guardian │ Extension       │
│ Engine   │ Engine   │ Tracker  │ (policy, │ Manager         │
│          │          │          │  audit)  │ (skills/plugins)│
└────┬─────┴────┬─────┴────┬─────┴────┬─────┴───────┬─────────┘
     ▼          ▼          ▼          ▼             ▼
┌────────────────────────── Núcleo de dominio ───────────────┐
│ Knowledge Graph (nodos/aristas tipados, procedencia,        │
│ bi-temporalidad, ciclo de vida)  ·  Memory  ·  Research      │
│ · Policy  · Task  · Event (log append-only)                 │
└────┬───────────────────────────────────────────────────────┘
     ▼
┌────────────────────────── Almacenamiento ──────────────────┐
│ .anchor/ (fuente de verdad, texto, en Git)                  │
│   records/<tipo>/<id>.md|yaml   events/YYYY-MM.jsonl         │
│   policy.toml   extensions.lock   snapshots/  quarantine/   │
│ .anchor/cache/index.sqlite  (derivado, reconstruible,        │
│                              ignorado por Git)              │
└────────────────────────────────────────────────────────────┘
```

**Regla de dependencias:** Interfaces → Servicios → Dominio → Almacenamiento; nunca al revés. Se hace cumplir con `import-linter`.

### 10.3 Modelo de datos (borrador para la Fase 1)

**Nodo (común a todos los tipos):**
`id` (ULID con prefijo de tipo, p. ej. `dec_01J...`), `type` (`code.function`, `memory.decision`, `research.finding`, `policy.protected_resource`, `task.milestone`, `event.checkpoint`…), `title`, `body`, `status` (ciclo de vida: `proposed | active | superseded | archived | rejected`), `verification` (`unverified | documented | verified | disputed`), `confidence` (0–1), `importance` (1–5), `provenance` {`source_kind`: `human | agent:<id> | plugin:<id> | importer:<id>`, `source_ref`, `session_id`}, `valid_from`, `valid_to`, `created_at`, `updated_at`, `supersedes[]`, `superseded_by`, `content_hash`.

**Arista:** `id`, `type` (`depends_on`, `implements`, `constrains`, `supersedes`, `contradicts`, `evidence_for`, `derived_from`, `protects`, `blocks`, `touches`…), `src`, `dst`, `provenance`, `confidence`, `extraction` (`EXTRACTED | INFERRED | ASSERTED`), `valid_from/valid_to`.

**Research Point** = nodo `research.*` con `question`, `methodology`, `sources[]` {url, fecha de acceso, extracto corto, hash}, `findings`, `limitations`, `conclusion`, `epistemic_status` (`fact | hypothesis | observation | unverified_claim`), `revalidate_after`.

**Detección de conflictos:** al proponer un nodo `memory.decision` o `policy.*`, se buscan nodos activos con el mismo ámbito (archivos o componentes enlazados) y se genera una arista `contradicts`. El conflicto **bloquea la activación automática** y pasa a revisión.

### 10.4 Flujos de sesión

- **Inicio** (hook `SessionStart` donde exista, o la herramienta MCP `anchor_recover`): estado verificado + checkpoint más reciente + restricciones activas + tareas en curso. Todo resumido y con citas.
- **Durante:** los hooks envían eventos al log; el Guardian evalúa las operaciones; el agente pide contexto bajo demanda por MCP.
- **Fin / antes de compactar:** `anchor checkpoint`: trabajo realizado (según los **diffs reales**, no según lo que diga el agente), decisiones propuestas, problemas y próximos pasos. El **handoff** es un artefacto generado a partir de los registros, no de la conversación.

### 10.5 Roadmap de alcance (corrección a la directiva) [O]

La directiva describe seis familias de nodos y ocho subsistemas. **Riesgo principal: construirlos todos a medio hacer.** Propongo un **MVP vertical** que resuelva tu problema central de punta a punta antes de ampliar:

1. **Fundación:** paquete, `.anchor/`, esquema, índice SQLite reconstruible, CLI `init/status/doctor`.
2. **Memoria + Decisiones + Tareas** con ciclo de vida, supersesión y conflictos.
3. **Servidor MCP + adaptador de Claude Code** (instrucciones + `SessionStart` + checkpoint).
4. **Guardian G1+G2** con estado honesto (sin prometer G4).
5. **Importador de Graphify.**
6. Después: Research Engine completo, adaptador de Codex, Guardian G4, extensiones de terceros.

---

## 11. Decisiones que requieren tu aprobación

| ID | Decisión | Recomendación | Alternativa | Consecuencia si se cambia después |
|---|---|---|---|---|
| **D1** ✅ **APROBADA 2026-12-22** → [ADR-0001](../decisions/ADR-0001-knowledge-source-of-truth.md) | Fuente de verdad del conocimiento | Texto plano en `.anchor/` versionado en Git + SQLite derivado | SQLite como fuente de verdad (más simple al consultar, opaco en diffs, punto único de corrupción) | Alta: migración de todos los datos |
| **D2** | Alcance del Guardian en la primera versión | G1+G2 con informe honesto de garantías; G4 (usuario dedicado o WSL2) en la Fase 5 | Diseñar G4 desde el inicio | Media |
| **D3** ✅ APROBADA 2026-12-22: **3.12–3.15** (ver informe 0004 §3) | Versión de Python | 3.12–3.14 con `uv`, sin usar el 3.15 del sistema | Exigir 3.15 (rompe la compatibilidad con Graphify y quizá con wheels nativas) | Media |
| **D4** ✅ **APROBADA 2026-12-22** (repositorio inicializado, rama `main`) | Inicializar Git en `anchor-aitoolz` | Sí, antes de cualquier cambio de código (es requisito de la Regla 3) | — | — |
| **D5** | Integración con Graphify | Importador de `graph.json`, sin fork y sin ejecución implícita | Extractor propio con tree-sitter | Media |
| **D6** | Protocolo de plugins de terceros | Fuera de proceso; evaluar "plugin = servidor MCP" en la Fase 1 | Pluggy en proceso (sin aislamiento) | Alta |
| **D7** | Licencia de ANCHOR | **Desconocida**: `LICENSE` está vacío. Es decisión tuya. | — | — |

---

## 12. Preguntas abiertas e investigación pendiente

1. Contenido actual de `src/`, `skills/` y `venv/` (no se inspeccionó en esta sesión).
2. Lista exacta y payloads de los eventos de hooks de Claude Code y Codex.
3. Campos exactos de la especificación de Agent Skills y rutas de instalación por agente.
4. Licencia exacta de Graphify (abrir `LICENSE` y `LICENSE-MIT`) y estabilidad de `graph.json`.
5. basic-memory, Serena y code-graph-rag: no evaluados.
6. Validación experimental de ACL NTFS con un usuario dedicado (¿puede el agente recuperar el permiso de escritura?).
7. Atestaciones de procedencia en PyPI (PEP 740) para verificar plugins.
8. Versiones actuales y CVE del stack (comprobación automatizada pendiente).

---

## 13. Fuentes

- Graphify: <https://github.com/safishamsi/graphify>, <https://pypi.org/project/graphifyy/>
- Codebase-Memory: <https://arxiv.org/html/2603.27277>; <https://pkg.go.dev/github.com/DeusData/codebase-memory-mcp@v0.3.1>; <https://pkg.go.dev/github.com/brandyn-s/code-graph>
- Zep/Graphiti: <https://arxiv.org/html/2501.13956v1>; comparativas: <https://codepointer.substack.com/p/agent-memory-systems-and-knowledge>, <https://forum.letta.com/t/agent-memory-solutions-letta-vs-mem0-vs-zep-vs-cognee/85>, <https://atlan.com/know/best-ai-agent-memory-frameworks-2026/>
- Claude Code: <https://code.claude.com/docs/en/hooks>, <https://code.claude.com/docs/en/hooks-reference>, <https://code.claude.com/docs/en/sandboxing>, <https://code.claude.com/docs/en/sandbox-environments>
- Codex: <https://developers.openai.com/codex/agent-approvals-security>, <https://developers.openai.com/codex/config-advanced>, <https://openai.com/index/building-codex-windows-sandbox/>, <https://developers.openai.com/codex/windows.md>
- MCP: <https://modelcontextprotocol.io/specification/latest/changelog>, <https://blog.modelcontextprotocol.io/posts/2026-07-28/>, <https://gofastmcp.com/docs/updates>
- Agent Skills: <https://agentskills.io/>, <https://github.com/agentskills/agentskills>
- Plugins: <https://packaging.python.org/guides/creating-and-discovering-plugins/>, <https://eli.thegreenplace.net/2026/plugins-case-study-pluggy/>
- GitPython: <https://pypi.org/project/GitPython>; tree-sitter-language-pack: <https://pypi.org/project/tree-sitter-language-pack>; sqlite-vec: <https://raw.githubusercontent.com/asg017/sqlite-vec/main/README.md>
