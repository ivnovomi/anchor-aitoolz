# Informe 0002 — Eventos de hooks de Claude Code y Codex

- **Estado:** Verificado contra la documentación oficial el 2026-12-22
- **Responde a:** §13.1 de la [especificación](../spec/0001-product-specification.md) (FR-903, FR-904)
- **Etiquetas:** [V] documentación oficial leída · [V-res] documentación oficial, pero tramo leído como resumen automático · [NV] no verificado · [O] opinión/diseño

## 0. Fuentes y fiabilidad

| Agente | URL leída | Cobertura |
|---|---|---|
| Claude Code | <https://code.claude.com/docs/en/hooks-reference> | ~78 % literal; el tramo final (PreCompact/PostCompact, SessionEnd, variables de entorno, seguridad) leído como resumen; los últimos ~8,9k caracteres sin leer |
| Codex | <https://learn.chatgpt.com/docs/hooks> (destino de la redirección 308 de `developers.openai.com/codex/hooks`) | Literal |

**Advertencia:** ambas superficies cambian muy deprisa. Claude Code documenta campos introducidos en versiones `v2.1.2xx–v2.1.34x`, y el changelog de Codex muestra cambios de hooks en las versiones 0.175–0.178 (diciembre de 2026). **No conozco la versión de Claude Code ni de Codex que usas** (`claude` y `codex` no están en el PATH). Los adaptadores deben detectar la versión y comprobar capacidades en tiempo de ejecución, sin presuponerlas.

---

## 1. Claude Code

### 1.1 Eventos relevantes para ANCHOR (de 35 documentados) [V]

| Evento | Matcher | ¿Bloquea? | Uso en ANCHOR [O] |
|---|---|---|---|
| `SessionStart` | `startup`, `resume`, `clear`, `compact`, `fork` | No (solo contexto) | **Inyectar el resumen de `recover`** con `additionalContext`. Con `source=compact`: **reinyectar tras la compactación**. |
| `PreToolUse` | Nombre de herramienta (Bash, PowerShell, Write, Edit, Read, `mcp__<srv>__<tool>`…) | **Sí**: `permissionDecision` = `allow` / `deny` / `ask` / `defer`; precedencia deny > defer > ask > allow; también `updatedInput` | **Punto de control del Guardian** (G1). |
| `PostToolUse` | Herramienta | No deshace nada; puede sustituir lo que ve el modelo | Log de eventos (`tool.completed`), hashes antes/después. |
| `PostToolUseFailure` | Herramienta | No | Log de errores. |
| `PermissionRequest` / `PermissionDenied` | Herramienta | Allow/deny / no | Auditoría de permisos. |
| `PreCompact` | `manual`, `auto` | Sí (exit 2) | La salida estándar con exit 0 **se convierte en instrucciones de compactación** [V-res]: sirve para pedir que se conserven los IDs de ANCHOR. Evento ligero de checkpoint. |
| `PostCompact` | `manual`, `auto` | No | Evento `compact.completed`. |
| `Stop` / `SubagentStop` | — / `agent_type` | Sí (obliga a continuar) | Solo registrar. **No usarlo para forzar checkpoints**, porque genera bucles y fricción. |
| `SessionEnd` | `clear`, `resume`, `logout`, … | No | **Presupuesto compartido de 1,5 s** [V-res]: solo da para añadir un evento `session.ended`, nunca un checkpoint completo. |
| `ConfigChange` | `user_settings`, `project_settings`, `local_settings`, `policy_settings`, `skills` | **Sí**: puede bloquear la recarga (salvo `policy_settings`) | **Autodefensa:** bloquear recargas que eliminen los hooks de ANCHOR. |
| `FileChanged` | Nombres de archivo literales | No (se ejecuta después del cambio) | Detección de integridad (G2) sobre archivos vigilados. |
| `InstructionsLoaded` | `load_reason` | No | Auditar qué instrucciones cargó el agente. |
| `UserPromptSubmit` | — | Sí | No previsto en el MVP. |

### 1.2 Entrada (stdin JSON) [V]

Campos comunes: `session_id`, `transcript_path`, `cwd`, `permission_mode`, `hook_event_name`, `model` (v2.1.345+), `agent_id`/`agent_type` en subagentes. `PreToolUse` añade `tool_name`, `tool_input` y `tool_use_id`. Para Write/Edit/Read, **`file_path` siempre es absoluto, con barras invertidas en Windows**. Bash y PowerShell incluyen `command`.

### 1.3 Contrato de salida [V]

- **Exit 0**: éxito; se aplica el JSON de stdout (stdout debe contener **solo** JSON).
- **Exit 2**: bloqueo; stderr es el motivo. **Bloquea aunque el JSON diga `allow`.**
- **Cualquier otro código, o fallo al arrancar: error no bloqueante; la acción continúa**, salvo que el hook tenga `onFailure: "block"` (v2.1.295+).
- `additionalContext`: máximo **10 000 caracteres** por campo; si se supera, se guarda en un archivo con una vista previa de 2 000.
- Los hooks de un mismo evento **se ejecutan en paralelo**. Los duplicados exactos entre archivos de configuración se ejecutan una sola vez.
- Timeout por defecto: 600 s (command/http/mcp_tool).

### 1.4 Configuración y confianza [V]

- Ubicaciones: `~/.claude/settings.json`, `.claude/settings.json` (compartible), `.claude/settings.local.json`, política gestionada, plugins y frontmatter de skills/subagentes. **Los hooks se combinan entre niveles.**
- `disableAllHooks` a nivel de usuario o proyecto **no** desactiva los hooks gestionados. `allowManagedHooksOnly` (gestionado) bloquea todos los demás.
- En sesiones interactivas, los hooks de proyecto **esperan a que la carpeta sea de confianza**.

### 1.5 Windows [V]

- En forma *shell*, el comando se ejecuta con **Git Bash si está instalado; si no, con PowerShell**. Se puede forzar con `shell: "bash" | "powershell"`.
- **Sin Git Bash, en `PreToolUse` solo cuentan como veredicto los códigos 0 y 2**; cualquier otro es un fallo.
- La forma *exec* (`args`) exige un **`.exe` real**: los shims `.cmd`/`.bat` no sirven.
- En PowerShell se usa `$env:CLAUDE_PROJECT_DIR`.

### 1.6 Huecos de cobertura [V]

- `PreToolUse` **no** se dispara para los comandos shell inyectados por skills (para eso existe `PreSkillShellCommand`), ni para archivos referenciados con `@`.
- Un hook en modo *auto* que devuelve `updatedInput` sin `permissionDecision` puede ser denegado.
- **Lo que hace un comando Bash por dentro es opaco:** el hook ve la cadena del comando, no sus efectos.

---

## 2. Codex

### 2.1 Eventos (13 documentados) [V]

| Evento | Matcher | ¿Bloquea? | Uso en ANCHOR [O] |
|---|---|---|---|
| `SessionStart` | `startup`, `resume`, `clear`, `compact`, `fork` | No | Inyectar `recover`; reinyectar tras `compact`. |
| `PreToolUse` | `tool_name` (Bash, `apply_patch`/Edit/Write, MCP, funciones locales) | **Sí**: solo `allow` (con `updatedInput`) y `deny` | Punto de control del Guardian (G1). |
| `PermissionRequest` | `tool_name` | allow/deny | Auditoría; no se ejecuta si no hace falta aprobación. |
| `PostToolUse` | `tool_name` | `block` sustituye el resultado, sin deshacer nada | Log de eventos. |
| `PreCompact` / `PostCompact` | `manual`, `auto` | `continue:false` detiene | Eventos de checkpoint ligero. |
| `Stop` / `SubagentStop` | — / `agent_type` | `block` → crea una continuación | Solo registrar. |
| `SessionEnd` | `reason` | Consultivo | **1 s por defecto, 3 s como máximo** → solo `session.ended`. |
| `UserPromptSubmit`, `SubagentStart`, `Interrupt`, `Pre/PostModelRequest` | — | Varios / diagnóstico | No previstos en el MVP. |

### 2.2 Entrada [V]

Comunes: `session_id`, `transcript_path` (el formato del transcript **no es una interfaz estable**), `cwd`, `hook_event_name`, `model`, `permission_mode` y `turn_id`. `PreToolUse`: `tool_name`, `tool_use_id`, `tool_input`. **Para Bash y `apply_patch`, el contenido está en `tool_input.command`**, es decir, en el caso de `apply_patch`, el texto del parche. Los esquemas completos se generan en el repositorio `openai/codex` (`codex-rs/hooks/schema/generated`).

### 2.3 Contrato de salida [V]

- Exit 0 = éxito; **exit 2 = bloqueo** (motivo por stderr) en PreToolUse, PostToolUse, UserPromptSubmit, SubagentStop y Stop. **Los demás códigos no están especificados.**
- Denegar: `hookSpecificOutput.permissionDecision: "deny"` + `permissionDecisionReason`.
- ⚠️ **`ask` no está soportado en `PreToolUse`: el hook se marca como fallido y la herramienta SE EJECUTA.** Lo mismo pasa si se devuelven campos no admitidos (`continue`, `stopReason`, `suppressOutput`).
- `additionalContext`: ~**2 500 tokens** por defecto, configurable con `additionalContextLimit`.
- Los hooks de un mismo evento se lanzan **en paralelo**; **los registros duplicados se ejecutan dos veces**.
- Timeout por defecto: 600 s.

### 2.4 Configuración y confianza [V]

- `hooks.json` o `[hooks]` en `config.toml` (hay que usar un solo formato por capa). Capas: sistema (`%ProgramData%\OpenAI\Codex\hooks.json` en Windows), usuario (`%USERPROFILE%\.codex\hooks.json`), proyecto (`.codex/hooks.json`, **solo si el proyecto es de confianza**), plugins y gestionada (`requirements.toml`).
- **Confianza por hash:** los hooks no gestionados se revisan (`/hooks`) y la confianza se guarda contra su hash. **Si el hook cambia, se ignora hasta que se vuelva a aprobar.**
- Habilitados por defecto; `[features] hooks = false` los desactiva. `allow_managed_hooks_only` existe para el modo gestionado.
- Windows: existe una variante `commandWindows`.

### 2.5 Cobertura [V]

Cubre Bash/`exec_command`, `apply_patch`, herramientas MCP llamadas por el modelo y funciones locales. **No cubre** las herramientas alojadas (WebSearch) ni las llamadas directas de MCP Apps. Algunas rutas especializadas "pueden excluirse" sin que la documentación diga cuáles. La propia documentación califica los hooks como **"a useful guardrail, not a complete enforcement boundary"**. En la nube, un error, timeout o respuesta malformada de `PreToolUse` puede dejar que la herramienta se ejecute.

---

## 3. Consecuencias para ANCHOR [O]

### 3.1 Confirmación del modelo de garantías

Ambos fabricantes confirman lo que el informe 0001 anticipaba: **un hook es G1 (cooperativo)**, nunca una frontera de seguridad. Además, **los dos fallan en abierto en casos documentados**: Claude Code con códigos distintos de 0/2 si no hay `onFailure: "block"`; Codex con `ask`, con campos no admitidos y en la nube. Por eso:

- **Claude Code:** los hooks del Guardian se registran con `onFailure: "block"` (si la versión lo admite) y el script **sale con 2 ante cualquier error interno** cuando la operación afecta a L2+. Si la versión no admite `onFailure`, `guard status` marca **DEGRADED**.
- **Codex:** ANCHOR **nunca emite `ask`**. `require_approval` se traduce a `deny` con un motivo que indique el comando de aprobación (`anchor approve …`). Como el fallo en abierto no se puede descartar, **Codex se considera siempre G1 sin fail-closed** y su estado es **DEGRADED** para L2+, salvo que su sandbox esté verificado.

### 3.2 Modelo de eventos normalizado

Los adaptadores traducen los payloads de cada agente a eventos internos únicos:

| Evento ANCHOR | Claude Code | Codex |
|---|---|---|
| `session.started` (+ inyección de recover) | SessionStart | SessionStart |
| `context.reinjected` | SessionStart `source=compact` | SessionStart `source=compact` |
| `tool.requested` → `guard.decision` | PreToolUse | PreToolUse |
| `tool.completed` / `tool.failed` | PostToolUse / PostToolUseFailure | PostToolUse |
| `compact.started` / `compact.completed` | PreCompact / PostCompact | PreCompact / PostCompact |
| `turn.stopped` | Stop | Stop |
| `session.ended` | SessionEnd (≤1,5 s) | SessionEnd (≤1–3 s) |
| `config.changed` (autodefensa) | ConfigChange | — (no existe) |

### 3.3 Requisitos nuevos derivados

1. **Latido de hooks (heartbeat):** si una sesión llama a herramientas MCP de ANCHOR sin que se haya registrado un `session.started` emitido por un hook, los hooks no están activos (carpeta o proyecto no confiable, hash de Codex sin reaprobar, hooks desactivados). `recover` y `guard status` deben avisarlo. Es la única forma de detectar que la protección desapareció en silencio.
2. **Proteger la configuración de los agentes:** la política por defecto debe marcar como L2 los archivos `.claude/settings*.json`, `.codex/hooks.json`, `.codex/config.toml` y las secciones generadas de CLAUDE.md/AGENTS.md. En Claude Code, `ConfigChange` bloquea las recargas que eliminen los hooks de ANCHOR.
3. **Rendimiento del hook:** `PreToolUse` se ejecuta **en cada llamada a una herramienta**. El arranque del intérprete de Python en Windows añade latencia en cada invocación [NV: hay que medirla]. Objetivo provisional: p95 < 150 ms. Si no se alcanza, la alternativa es un proceso residente local (decisión de la Fase 2, no ahora).
4. **Punto de entrada único y `.exe` real:** `anchor hook <agente> <evento>`, que lee stdin. En Windows, Claude Code exige un `.exe` real en forma exec. Hay que verificar que el lanzador que genera `uv tool install` es un `.exe` válido [NV].
5. **Normalización de rutas:** convertir rutas absolutas de Windows (barras invertidas, mayúsculas/minúsculas) a rutas POSIX relativas al proyecto antes de evaluar la política. En Codex, **extraer las rutas de las cabeceras del parche** de `apply_patch` [NV: verificar la gramática del parche].
6. **Bash/PowerShell es opaco:** la evaluación de comandos shell es heurística (busca rutas protegidas en el texto del comando) y se registra como `best_effort`. La garantía real para L2+ frente a la shell sigue siendo G2 (integridad) y, en el futuro, G4.
7. **Presupuesto de contexto por agente:** el resumen que inyecta `recover` debe caber en **≤10 000 caracteres (Claude Code)** y **≤~2 500 tokens (Codex, por defecto)**, con un puntero a la herramienta MCP `anchor_context` para el resto.
8. **El checkpoint no va en `SessionEnd`:** el presupuesto de 1–3 s no da. En los eventos de fin y compactación solo se añaden eventos; el checkpoint completo es explícito (`anchor checkpoint` / herramienta MCP) o lo propone `recover` en la sesión siguiente a partir del diff real.
9. **Usar `PreCompact` (Claude Code)** para pedir a la compactación que conserve los IDs de las tareas y decisiones activas [V-res: hay que confirmar el comportamiento en una prueba].
10. **No usar `updatedInput`:** ANCHOR no reescribe silenciosamente lo que el agente pidió; deniega con motivo. Así se mantiene la transparencia y se evita el problema en modo *auto*.

### 3.4 Preguntas abiertas

- Versiones mínimas soportadas de Claude Code y Codex (dependen de `onFailure` y de las capacidades usadas).
- Gramática exacta de `apply_patch` (repositorio `openai/codex`).
- Comportamiento real de `PreCompact` y de `ConfigChange` en una prueba.
- Latencia real de `anchor hook` en Windows.
