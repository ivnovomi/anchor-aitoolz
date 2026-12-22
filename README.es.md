<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="brand/social/readme-hero-dark-1280x400.png">
    <source media="(prefers-color-scheme: light)" srcset="brand/social/readme-hero-light-1280x400.png">
    <img alt="ANCHOR: los agentes cambian, el proyecto se mantiene." src="brand/social/readme-hero-dark-1280x400.png" width="100%">
  </picture>
</p>

<p align="center">
  <b>Continuidad local para agentes de IA que programan.</b><br>
  Las decisiones, tareas e historial de tu proyecto, en texto plano dentro de Git,<br>
  para que cada sesión nueva empiece desde la verdad y no desde cero.
</p>

<p align="center">
  <a href="https://ivnovomi.github.io/anchor-aitoolz/es/"><b>Web</b></a> ·
  <a href="#empieza-en-un-minuto"><b>Empezar</b></a> ·
  <a href="#hoja-de-ruta"><b>Hoja de ruta</b></a> ·
  <a href="README.md"><b>English</b></a>
</p>

---

## El problema

Abres una sesión nueva y tu agente se ha olvidado de todo.

- **Vuelve a discutir** lo que decidisteis la semana pasada.
- **Pierde el hilo** cuando se compacta la conversación.
- **Pisa trabajo** porque nadie le dijo que ese archivo importaba.
- Cambias de agente y **empiezas de cero**.

El historial del chat no es la memoria del proyecto. **ANCHOR sí.**

## Qué hace

ANCHOR guarda el conocimiento del proyecto en `.anchor/`, al lado del código y versionado con él:

- **Decisiones con ciclo de vida.** Un agente *propone*; tú *aceptas*. Lo que cambia se *sustituye*, nunca se borra.
- **Historial a prueba de despistes.** Cada cambio es un evento con quién, cuándo, en qué sesión, por qué y el hash antes y después.
- **`anchor doctor`.** Detecta IDs duplicados, referencias rotas, ciclos y archivos mal colocados, sin tocar nada.
- **Texto plano.** Markdown y JSONL que lees, comparas con `git diff` y revisas en una pull request. Sin nube, sin cuenta y sin telemetría.

## Empieza en un minuto

> [!NOTE]
> ANCHOR está en **alfa** (v0.1.0). Estos comandos ya funcionan. La integración con agentes (plugin, hooks, MCP) es lo siguiente.

Necesitas [uv](https://docs.astral.sh/uv/).

```bash
uv tool install git+https://github.com/ivnovomi/anchor-aitoolz
anchor init
anchor propose memory.decision "Usar uv para Python" --importance 4
anchor review
anchor accept dec_01… --reason "de acuerdo"
anchor log
anchor doctor
```

## Hoja de ruta

| | Hito | Qué consigues |
|:---:|---|---|
| ✅ | **Registros y validación** | IDs, esquema, formato canónico, `check` · `show` · `fmt` |
| ✅ | **Proyecto e integridad** | `init`, `doctor` |
| ✅ | **Historial y ciclo de vida** | Eventos, `propose` · `accept` · `reject` · `supersede` · `log` |
| 🔨 | **Índice de búsqueda** | SQLite y búsqueda de texto completo: `anchor query "yaml"` |
| 🔨 | **Recuperación** | `anchor recover`: al empezar cada sesión, un informe de qué pasó, qué está a medias y qué decisiones mandan |
| 🔜 | **Motor de contexto** | Paquetes de contexto con presupuesto de tokens y citas |
| 🔜 | **Plugin para agentes** | Instalar una vez y escribir `/anchor:start`. El resumen llega solo, incluso tras compactar |
| 🔜 | **Guardian** | Protección de archivos (L0–L4) con un informe honesto de lo que se garantiza de verdad |

El diseño completo está en la [especificación](docs/spec/0001-product-specification.md).

## Licencia

[Apache License 2.0](LICENSE).
