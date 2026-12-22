# Informe 0003 — Especificación de Agent Skills y su soporte en Claude Code y Codex

- **Estado:** Verificado contra fuentes oficiales el 2026-12-22
- **Responde a:** §13.2 de la [especificación](../spec/0001-product-specification.md) (FR-801)
- **Etiquetas:** [V] fuente oficial leída literalmente · [V-res] fuente oficial, pero leída como resumen automático · [NV] no verificado · [O] opinión/diseño

## 0. Fuentes y fiabilidad

| Tema | URL | Cobertura |
|---|---|---|
| Especificación | <https://agentskills.io/specification>, <https://agentskills.io/> | Literal |
| Gobernanza / herramienta de validación | <https://github.com/agentskills/agentskills> (GOVERNANCE.md, `skills-ref/`) | Parafraseado de páginas de GitHub |
| Claude Code | <https://code.claude.com/docs/en/skills> | ~73 % literal; el resto como resumen (recarga en caliente, ciclo de vida, Windows) |
| Codex | <https://learn.chatgpt.com/docs/build-skills> (redirección 308 desde `developers.openai.com/codex/skills`) | **Todo como resumen automático** → todo lo relativo a Codex es [V-res] |

---

## 1. La especificación abierta [V]

### 1.1 Estructura

Una skill es un directorio con **`SKILL.md` como único elemento obligatorio**. `scripts/`, `references/` y `assets/` son convenciones opcionales; se permite cualquier otro archivo.

### 1.2 Frontmatter: los seis campos definidos

| Campo | Obligatorio | Restricciones |
|---|---|---|
| `name` | Sí | 1–64 caracteres; minúsculas, dígitos y guiones; sin guion inicial ni final ni `--`; **igual al nombre del directorio**. Hay una ambigüedad en el texto sobre si admite Unicode → ANCHOR exige ASCII `[a-z0-9-]`. |
| `description` | Sí | 1–1024 caracteres; debe decir qué hace y cuándo usarla. |
| `license` | No | Nombre o referencia a un archivo incluido. |
| `compatibility` | No | 1–500 caracteres; requisitos de entorno. |
| `metadata` | No | Mapa de cadena → cadena, libre. |
| `allowed-tools` | No | Lista separada por espacios; **experimental**, el soporte varía según el agente. |

### 1.3 Cuerpo y divulgación progresiva

Tres niveles: metadatos (~100 tokens, cargados al inicio) → cuerpo de `SKILL.md` (al activarse; se recomiendan <500 líneas y <~5 000 tokens) → recursos (bajo demanda, rutas relativas, un solo nivel de profundidad).

### 1.4 Lo que la especificación **no** define [V]

Versionado (no hay campo `version`; solo aparece como ejemplo dentro de `metadata`), dependencias entre skills, firma, procedencia o integridad, seguridad de los scripts (sandbox, confianza, confirmación), rutas de descubrimiento o instalación, tratamiento de campos desconocidos, número de versión de la propia especificación, esquema JSON formal y proceso de conformidad.

### 1.5 Gobernanza y licencia [V]

GOVERNANCE.md, adoptado el 2026-11-04: el proyecto pasa a ser una *Series of LF Projects, LLC*, con un TSC y un representante ante la Agentic AI Foundation. Código y especificación bajo **Apache-2.0**; documentación bajo CC-BY-4.0. Las versiones de la especificación "se etiquetarán con changelog", pero **no vi ninguna versión publicada**.

### 1.6 `skills-ref` [V]

Biblioteca de referencia con `validate`, `read-properties` y `to-prompt`. Su README advierte que es **solo para demostración y no apta para producción**. → **ANCHOR no debe depender de ella** [O]: la validación de seis campos es trivial y se implementa en el núcleo.

---

## 2. Claude Code

### 2.1 Ubicaciones y precedencia [V]

| Ámbito | Ruta |
|---|---|
| Empresarial | `<managed-settings-dir>/.claude/skills/<name>/` (solo se documenta el ejemplo de Linux) |
| Personal | `~/.claude/skills/<name>/` |
| Proyecto | `.claude/skills/<name>/`, buscando desde el directorio de inicio hasta la raíz del repositorio |
| Anidado | `<subdir>/.claude/skills/<name>/` |
| Plugin | `<plugin>/skills/<name>/` → `/plugin:skill` |

Precedencia: **empresarial > personal > proyecto**; los plugins tienen espacio de nombres propio. **No se documentan rutas específicas de Windows** ni la lectura de `.agents/skills`.

### 2.2 Frontmatter [V]

Acepta los seis campos estándar (`license`, `compatibility` y `metadata` se aceptan, pero no tienen efecto) y además **extensiones propias**: `when_to_use`, `argument-hint`, `arguments`, `disable-model-invocation`, `user-invocable`, `allowed-tools`, `disallowed-tools`, `model`, `effort`, `context: fork`, `agent`, `background`, `hooks`, `paths`, `shell`.

- Las claves desconocidas **se ignoran en silencio**. **Si el YAML no se puede parsear, la skill se carga sin ningún campo.**
- ⚠️ **claude.ai, la Skills API y `package_skill.py` solo aceptan los seis campos estándar; cualquier otra clave es un error fatal.**

### 2.3 Carga [V]

- Al inicio solo se cargan las descripciones, con un presupuesto del **1 % de la ventana de contexto**; si se excede, se descartan primero las menos usadas. Cada entrada se trunca a **1 536 caracteres**.
- Al invocarla, el cuerpo entra **una sola vez** en la conversación y no se vuelve a leer.
- Tras compactar, se vuelven a adjuntar los primeros 5 000 tokens de cada skill (25 000 en total).

### 2.4 Recarga en caliente [V-res]

Claude Code **vigila** `~/.claude/skills/` y `.claude/skills/`: **una edición se aplica dentro de la misma sesión**. Existe `/reload-skills`.

### 2.5 Ejecución y seguridad [V]

- Los scripts de `scripts/` **no se ejecutan solos**: solo cuando Claude los invoca con sus herramientas.
- ⚠️ **Comandos inyectados** (`` !`cmd` `` y bloques ```` ```! ````): **se ejecutan automáticamente al invocar la skill**, antes de que Claude vea el contenido. Se comprueban contra las reglas de permisos, pero **`PreToolUse` no se dispara**; para eso existe `PreSkillShellCommand`. Se desactivan con `disableSkillShellExecution: true`.
- ⚠️ El `allowed-tools` de una skill de proyecto **se aplica incluso con `-p` en una carpeta nunca marcada como de confianza**. La documentación recomienda revisarlo. `allowManagedPermissionRulesOnly` lo ignora.

### 2.6 Distribución [V]

Por plugins y marketplaces (`/plugin install …`), por política gestionada o haciendo commit de `.claude/skills/`. No hay un esquema de versiones para skills individuales.

---

## 3. Codex [V-res, todo como resumen automático]

| Aspecto | Dato |
|---|---|
| Ubicaciones | **`.agents/skills`** desde el directorio actual hasta la raíz del repositorio; **`$HOME/.agents/skills`**; admin `/etc/codex/skills`; skills de sistema incluidas; plugins. **No se documentan rutas de Windows.** |
| Colisiones | Las skills con el mismo `name` no se fusionan; ambas pueden aparecer. No hay precedencia documentada. |
| Frontmatter | Solo `name` y `description` documentados. Las extensiones van en un archivo aparte: **`agents/openai.yaml`** (interfaz, `policy.allow_implicit_invocation`, `dependencies.tools`). |
| Configuración | `[[skills.config]]` (`path`/`name` + `enabled`) y `skills.max_context_tokens` en `config.toml` |
| Carga | Lista con un presupuesto del **2 % de la ventana** (8 000 caracteres si la ventana es desconocida; hasta 10 000 tokens configurables). **Desde la CLI 0.176.0, por defecto solo se listan nombres y ubicaciones, sin descripción.** |
| Invocación | Automática, `$skill` o `/skills` |
| Recarga | Detecta cambios automáticamente; si no, reiniciar |
| Scripts y seguridad | **No documentado** |
| Instalación | `$skill-installer`; desinstalación no documentada |

---

## 4. Consecuencias para ANCHOR [O]

### 4.1 Formato canónico: estrictamente estándar

Una skill gestionada por ANCHOR tiene un `SKILL.md` **solo con los seis campos estándar**. Es la única forma de que funcione en todos los agentes, incluidos claude.ai y la Skills API, que rechazan claves extra.

Las **extensiones específicas de cada agente** se declaran en un archivo aparte, `anchor-skill.toml`, y **las genera el adaptador al instalar**:
- Claude Code: se fusionan en el frontmatter de la copia instalada, por ejemplo `disable-model-invocation`.
- Codex: se escriben en `agents/openai.yaml`.

### 4.2 Versionado, identidad e integridad (lo que la especificación no da)

`anchor-skill.toml` contiene `id`, `version` (SemVer), procedencia (origen, commit o hash) y extensiones por agente. `.anchor/extensions.lock` registra, por skill instalada, la versión, el origen y el **hash del directorio completo** (SHA-256 sobre la lista ordenada de rutas y contenidos normalizados a LF). La versión de `SKILL.md` no se toca; como mucho se refleja en `metadata.version`, que es informativo.

### 4.3 Instalación: copia verificada, no enlaces simbólicos

Origen canónico: `.anchor/skills/<name>/` (texto versionado, coherente con ADR-0001). Los adaptadores **copian** a `.claude/skills/<name>/` y a `.agents/skills/<name>/`. No se usan enlaces simbólicos, aunque ambos agentes los siguen, porque en Windows exigen el modo desarrollador o privilegios de administrador [NV en detalle]. `anchor doctor` compara el hash de cada copia con el lock y **detecta derivas**.

### 4.4 Las skills son superficie de ataque y de deriva

- **Recarga en caliente** + agente con permiso de escritura = **el agente puede reescribir sus propias instrucciones a mitad de sesión**. → Los directorios de skills instaladas (`.claude/skills/**`, `.agents/skills/**`, `.anchor/skills/**`) pasan a **L2** en la política por defecto (FR-510).
- **Comandos inyectados**: código que se ejecuta automáticamente al invocar la skill. → El instalador **escanea** `SKILL.md` en busca de `` !` `` y ```` ```! ````, y de `allowed-tools` y `hooks`. Los muestra antes de habilitar la skill y **las skills de terceros que los contengan quedan deshabilitadas por defecto** hasta su aprobación explícita.
- El adaptador de Claude Code registra **`PreSkillShellCommand`** para el Guardian, porque `PreToolUse` no cubre esos comandos.
- Toda skill con `scripts/` recibe el mismo trato de confianza que un plugin.

### 4.5 Validación y estilo

- `name`: ASCII `^[a-z0-9]+(-[a-z0-9]+)*$`, ≤64 caracteres, igual al nombre del directorio; `description` ≤1 024 caracteres (aviso a partir de ~300 para no gastar el presupuesto de listado); cuerpo <500 líneas; referencias de un solo nivel.
- **El YAML debe parsear de forma estricta**: Claude Code carga en silencio una skill sin campos si el YAML es inválido, así que `doctor` debe detectarlo.
- **El nombre de la skill debe ser autoexplicativo**: Codex, desde 0.176.0, lista por defecto solo nombres y ubicaciones.

### 4.6 Preguntas abiertas

- Rutas de skills en Windows para cada agente (`~` → `%USERPROFILE%`, que se supone [NV]).
- ¿Lee Claude Code `.agents/skills`? No documentado → instalar en ambas rutas.
- Modelo de seguridad de los scripts de skills en Codex (no documentado).
- Contenido actual del directorio `skills/` de este repositorio (no inspeccionado): ¿son skills propias de ANCHOR? Si lo son, deberán migrar al formato de §4.1.
