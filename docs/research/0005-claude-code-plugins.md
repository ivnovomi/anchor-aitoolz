# Informe 0005: Plugins de Claude Code

**Fecha:** 2026-12-22
**Fuente:** documentación oficial en <https://code.claude.com/docs/en/plugins> y sus subpáginas `plugins/components`, `plugins/manifest-reference`, `plugins/install`, `plugins/create-marketplace`, `plugins/security` y `plugins/loading`.
**Cobertura:** lectura literal, salvo el final de `plugins/loading` (reglas de actualización automática), que se leyó como resumen. No se leyeron `plugins/marketplace-reference`, `plugins/host-marketplace` ni `plugins/publish`.
**Contexto:** el objetivo de experiencia "instalar + `/anchor`" (§1 y FR-908 de la especificación).

## 1. Estructura

```
anchor-plugin/
├── .claude-plugin/plugin.json   # manifiesto (opcional; solo `name` es obligatorio, kebab-case)
├── skills/<nombre>/SKILL.md     # skills (preferidas a commands/ para plugins nuevos)
├── hooks/hooks.json             # {"hooks": {...}}; SessionStart soportado
├── .mcp.json                    # {"mcpServers": {...}}; corre en cada sesión con el plugin activado
└── bin/                         # se añade al PATH de la herramienta Bash mientras está activado
```

- **Variables:** `${CLAUDE_PLUGIN_ROOT}` apunta a la carpeta de la versión instalada y cambia al actualizar. `${CLAUDE_PLUGIN_DATA}` es para el estado persistente.
- **Instrucciones:** un `CLAUDE.md` en la raíz del plugin **no se carga**. Las instrucciones van en una skill.
- **Servidor MCP:** aparece en `/mcp` como `plugin:<plugin>:<servidor>`.

## 2. Nombres de los comandos: no hay `/anchor` a secas

Las skills y los comandos de un plugin llevan siempre el nombre del plugin como prefijo, con la forma `/<plugin>:<skill>`. Un plugin `anchor` con la skill `anchor` se invoca como **`/anchor:anchor`**, y la documentación no muestra ninguna forma sin prefijo.

Hay tres consecuencias para el diseño:

- Nombrar las skills por verbo: `/anchor:start`, `/anchor:status`, `/anchor:review`. El usuario escribe `/anchor` y el autocompletado le ofrece todas.
- Una skill la puede invocar también el modelo. Una frase como "activa ANCHOR" o "¿qué decidimos sobre X?" funciona sin barra, si la descripción de la skill lo indica.
- `/anchor` a secas solo existe con una skill de usuario o de proyecto (`.claude/skills/anchor/`), fuera del plugin. Instalarla escribiría fuera del plugin, así que solo se haría a petición explícita y de forma reversible (FR-905). [NV: comprobar si una skill de usuario y una de plugin pueden convivir con el mismo prefijo.]

## 3. Instalación y distribución

- **Marketplace:** un repositorio con `.claude-plugin/marketplace.json`. Sus campos obligatorios son `name`, `owner` (con `name`) y `plugins[]`, y cada entrada de `plugins[]` lleva `name` y `source`. El `source` puede ser una ruta del propio repositorio (`./plugins/anchor`), `github`, `git-subdir`, `url`, `archive`, `npm` o `command`.
- **Usuario:** `/plugin marketplace add <owner>/<repo>` y después `/plugin install anchor@<marketplace>`. Equivalentes de terminal: `claude plugin marketplace add …` y `claude plugin install … [--scope project]`.
- **Versiones:** si `version` está fijada, el usuario se queda en esa versión. Si no lo está, se usa el SHA del commit. Fuera de los marketplaces oficiales, la actualización automática viene desactivada por defecto.
- **Validación:** `claude plugin validate` avisa si faltan `version`, `description` o `author`.

## 4. Seguridad y confianza

- Al instalar, Claude Code avisa de que el plugin ejecuta código con los permisos del usuario. Los hooks y los servidores MCP **corren fuera del sandbox**.
- No hay aprobación por hook más allá de ese aviso. La revisión la hace el usuario antes de instalar.
- Los plugins declarados en el proyecto solo se cargan tras la comprobación de confianza del espacio de trabajo, y sus servidores MCP necesitan aprobación uno a uno.
- **Implicación para ANCHOR** (directiva: "never execute an extension silently during installation"): instalar el plugin no puede crear `.anchor/` ni modificar el repositorio. El hook `SessionStart` en un proyecto sin `.anchor/` solo informa, y `/anchor:start` es el único que inicializa.

## 5. Arranque sin instalar Python a mano

Los hooks y el servidor MCP pueden ejecutar `uvx --from <fuente> anchor …`, que descarga ANCHOR y lo aísla. El único requisito del usuario es `uv`.

[NV: medir el arranque en frío. Hay que comprobar si cabe en el presupuesto de un hook `SessionStart` y si `uvx` mantiene una caché estable entre sesiones. La alternativa es un ejecutable en `bin/` o un `uv tool install` explícito la primera vez.]

## 6. Abierto

- Versiones mínimas de Claude Code con soporte de plugins y de `SessionStart` en `hooks/hooks.json`.
- Equivalente en Codex: capa de plugins para hooks (informe 0002) y Agent Skills (informe 0003). Falta verificar el formato de un paquete de Codex que agrupe skills, hooks y MCP.
- Latencia de `uvx` en Windows.
