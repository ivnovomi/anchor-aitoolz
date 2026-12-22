# Informe 0004 — Biblioteca YAML y SDK de MCP

- **Estado:** Verificado contra fuentes primarias (PyPI, GitHub y la base de datos de avisos de GitHub) el 2026-12-22
- **Responde a:** §13.3 de la [especificación](../spec/0001-product-specification.md) (§7.3, §10, FR-902)
- **Etiquetas:** [V] fuente primaria leída · [S] fuente secundaria · [NV] no verificado · [O] opinión/diseño · [I] inferencia
- **Método:** páginas leídas con un agente de lectura web (PyPI, JSON de PyPI, versiones y avisos de seguridad en GitHub). No se instaló ni se ejecutó ningún paquete. Las fechas de GitHub no muestran el año; se completó con PyPI.

---

## 1. Biblioteca YAML

### 1.1 Qué necesita ANCHOR

1. **Leer** el frontmatter de los registros (`anchor.record/1`) y de `SKILL.md`, incluidas las skills de terceros. Para ellas, el YAML es una entrada no confiable.
2. Un **subconjunto restringido**: escalares, listas y mapas, sin anclas, alias, etiquetas, claves de fusión (`<<`) ni tipos implícitos.
3. **Escribir** con un serializador propio y determinista (§7.3). La biblioteca **no se usa para escribir**, por lo que no hace falta conservar comentarios en ida y vuelta.

### 1.2 Candidatas

| | PyYAML | ruamel.yaml | strictyaml |
|---|---|---|---|
| Última versión | **6.0.5** (2026-12-15) [V] | 0.19.1 (2026-01-02) [V] | 1.7.3 (2023-03-10) [V] |
| Licencia | MIT [V] | MIT [V] | MIT [V] |
| Python | `>=3.10`; clasificadores 3.10–**3.15** [V] | `>=3.9`; clasificadores hasta 3.14 [S] | `>=3.7` [V] |
| Ruedas para Windows | `win_amd64` y `win_arm64` para cp312–cp315, también *free-threaded* [V] | Pura Python; libyaml como extra opcional [V] | Pura Python |
| Avisos de seguridad | 1 (CVE-2026-142207, corregido en 6.0.5) [V] | No buscados [NV] | No buscados [NV] |
| Mantenimiento | Activo: 3 versiones en 15 meses [V] | El autor avisa de que quizá no pueda seguir publicando en PyPI y anuncia más cambios de API incompatibles [V] | Sin versiones desde hace ~3,8 años [V] |

### 1.3 PyYAML: aviso de seguridad vigente

**GHSA-q489-h3j7-j39m / CVE-2026-142207** [V]
- **Severidad:** moderada (CVSS 4.0: 6,9). Publicado el 2026-12-02.
- **Afecta a** PyYAML "through 6.0.4", tanto en `safe_load` como en `SafeLoader`, `CSafeLoader` y `FullLoader`. Un entero en base 60 (sexagesimal) con muchos grupos fuerza una construcción de coste cuadrático, es decir, una denegación de servicio por CPU.
- **Corrección:** las notas de 6.0.5 lo enlazan y añaden el límite `SafeConstructor._max_base60_places` (1000 por defecto).
- **Salvedad:** el aviso está "Unreviewed" y su campo de versiones corregidas está vacío. Que 6.0.5 lo corrige se deduce de esas notas [I].

Otros datos de PyYAML:
- 6.0.4 corrigió una expansión exponencial de claves de fusión, y 6.0.5 corrigió regresiones de esa misma corrección [V]. Las claves de fusión son, por tanto, una zona delicada.
- El repositorio no tiene avisos publicados en su propia pestaña de seguridad; el CVE solo aparece en la base de datos global [V].

### 1.4 Veredicto [O]

**Adoptar PyYAML `>=6.0.5,<7`, solo para leer y a través de un cargador propio restringido.** No usar `yaml.safe_load` directamente.

El cargador propio:
1. Se construye sobre **`BaseLoader`**, que deja todos los escalares como texto. Así se evitan los tipos implícitos de YAML 1.1 (`no` → `False`, `1:30` → 90, fechas) y la ruta de código del CVE, que está en `SafeConstructor.construct_yaml_int` [I].
2. **Rechaza en la fase de composición** los alias y anclas, las etiquetas explícitas, las claves de fusión `<<`, las claves duplicadas y los documentos múltiples.
3. **Limita** el tamaño del frontmatter (por ejemplo, 64 KiB) y la profundidad de anidamiento.
4. Deja que **Pydantic** convierta los tipos según el esquema de cada registro (por ejemplo, de texto a `datetime` o a `int`).

Que `BaseConstructor` no expanda las claves de fusión es una inferencia a partir del diseño de PyYAML [I]. Se comprobará con tests de propiedades (hypothesis) y con un corpus de casos hostiles antes de darlo por bueno.

Para ANCHOR no hace falta libyaml (`CSafeLoader`). El frontmatter es pequeño, y el cargador en Python puro es más fácil de restringir.

Candidatas descartadas:
- **ruamel.yaml:** su ventaja, conservar comentarios en ida y vuelta, no aporta nada porque ANCHOR escribe con su propio serializador. Además, el autor anuncia cambios de API y que quizá no pueda seguir publicando en PyPI.
- **strictyaml:** sin mantenimiento (última versión en 2023). Además, incluye código de ruamel.yaml copiado dentro del paquete.
- **Un parser propio:** las skills de terceros traen YAML real, y escribir un parser de YAML correcto es un proyecto en sí mismo.

---

## 2. SDK de MCP

### 2.1 Qué necesita ANCHOR

- Un **servidor MCP por stdio**, `anchor-mcp` (FR-902), con unas pocas herramientas acotadas.
- No necesita cliente MCP, transporte HTTP, OAuth ni WebSocket en el MVP.
- Si D6 elige "plugin = servidor MCP", ANCHOR pasaría a ser también **cliente** de servidores de terceros, y eso cambia el análisis (§2.4).

### 2.2 El SDK oficial, `mcp`

| Dato | Valor |
|---|---|
| Última versión en PyPI | **2.4.0** (2026-12-18) [V]. GitHub ya marca **v2.4.1** (2026-12-21, "Bounded JSON decoding…"), pero aún no estaba en PyPI cuando se consultó [V] |
| Línea 1.x | Sigue recibiendo versiones de mantenimiento (1.30.1 del 2026-12-21: "`2.x` is the current stable line") [V]. No se encontró fecha de fin de soporte [NV] |
| Licencia | MIT [V] |
| Python | `>=3.11`; clasificadores 3.11–**3.15** [V] |
| Especificación MCP | 2.0.0 se publicó el 2026-07-28, el mismo día que la revisión de la especificación [V]. En las notas de 2.3.0: "2026-07-28 connections are unchanged" [V] |
| Windows / stdio | Las notas de 2.4.0 mencionan mejoras en stdio: lectura lineal de tramas grandes, tolerancia a UTF-8 inválido y herencia de variables de entorno del sistema en Windows [V] |

**Dependencias obligatorias de 2.4.0** [V, `requires_dist`]: 14 paquetes.
- `anyio`, `httpx2`, `jsonschema`, `mcp-types==2.4.0` (fijado exactamente), `opentelemetry-api`, `pydantic>=2.12`, `pyjwt[crypto]` (arrastra `cryptography` [I]), `python-multipart`, `sse-starlette`, `starlette`, `typing-extensions`, `typing-inspection` y `uvicorn`.
- `pywin32` solo en Windows.
- Extras opcionales: `cli` (typer, python-dotenv), `rich` y `skills` (pyyaml).

### 2.3 Avisos de seguridad (12 en el repositorio)

Todos los que se leyeron con detalle afectan a **HTTP, OAuth, WebSocket o al uso como cliente**. **Ninguno afecta a un servidor que solo usa stdio** [V en los 5 leídos con detalle; I en el resto, según su título].

| GHSA / CVE | Severidad | Dónde | Afectadas → corregida |
|---|---|---|---|
| GHSA-qx49-fqc8-xw99 / CVE-2026-115563 | Alta | Cliente OAuth (HTTP). Excluye expresamente los servidores y los clientes por stdio | `>=1.9.1,<1.30.0`, `>=2.0.0a1,<2.2.0` → 1.30.0 / 2.2.0 |
| GHSA-84m7-p3x7-pcfv / CVE-2026-59951 | Alta | Servidor Streamable HTTP con estado. Excluye expresamente stdio | `>=1.8.0,<1.30.0`, `>=2.0.0,<2.2.0` → 1.30.0 / 2.2.0 |
| GHSA-fmmv-w9g8-j3gc / CVE-2026-109527 | Alta | Servidor HTTP y OAuth sin límite de tamaño de cuerpo. Excluye expresamente stdio | `<1.29.1`, `>=2.0.0,<2.1.0` → 1.29.1 / 2.1.0 |
| GHSA-jpw9-pfvf-9f58 / CVE-2026-52869 | Alta | Servidor HTTP con autenticación bearer. Excluye expresamente stdio | `<=1.27.1` → 1.27.2 |
| GHSA-rwrf-2pqf-9j8j / CVE-2026-116686 | Moderada | **Cliente, en cualquier transporte** (sigue `$ref` elegidos por el servidor) | `>=1.10.0,<1.30.0`, `>=2.0.0,<2.2.0` → 1.30.0 / 2.2.0 |
| GHSA-5h93-6whr-6q8j / CVE-2026-116685 | Moderada | Cliente HTTP (redirecciones a otros orígenes) | No leído [NV] |
| GHSA-w4fh-qvv9-3v23 / CVE-2026-116684 | Moderada | Autenticación bearer del servidor | No leído [NV] |
| GHSA-hvrp-rf83-w775, GHSA-vj7q-gjh5-988w, GHSA-9h52-p55h-vw2f, GHSA-3qhf-m339-9g5v, GHSA-j975-95f5-7wqh | Alta | Tareas experimentales, WebSocket, DNS rebinding en localhost, validación de FastMCP, Streamable HTTP | No leído [NV] |

Todos los rangos que se leyeron quedan corregidos en **2.2.0** o antes. 2.4.0 está fuera de todos ellos [V].

### 2.4 Veredicto [O]

**Adoptar el SDK oficial `mcp>=2.4.0,<3`, fijado exactamente en `uv.lock`.** Subirlo a 2.4.1 cuando llegue a PyPI, porque limita el tamaño de la decodificación JSON.

El SDK tiene dos costes, y el diseño los contiene así:

1. **Árbol de dependencias pesado para un servidor que solo usa stdio.** Arrastra starlette, uvicorn, httpx2, sse-starlette, python-multipart, pyjwt/cryptography y opentelemetry aunque no se usen.
   - **Aislamiento:** solo `anchor.interfaces.mcp` importa `mcp`, y un contrato de `import-linter` lo impone. El CLI, y sobre todo `anchor hook`, cuyo objetivo es p95 < 150 ms en FR-907, nunca cargan el SDK.
   - **Solo stdio:** ANCHOR no expone transporte HTTP. Si algún día lo hiciera, haría falta una ADR nueva y otra revisión de estos avisos.
2. **Telemetría:** el SDK depende de `opentelemetry-api`, y las notas de la v2 hablan de trazas activadas por defecto [S]. Sin el SDK de OpenTelemetry instalado, la API no exporta nada [I].
   - Antes del MVP hay que comprobar que `anchor-mcp` no abre ninguna conexión de red, por NFR-01 y NFR-12. Esta comprobación queda pendiente [NV].

**Si D6 elige "plugin = servidor MCP"**, ANCHOR se convierte en cliente de servidores no confiables. GHSA-rwrf-2pqf-9j8j demuestra que eso tiene superficie propia incluso por stdio. Para ese caso:
- el suelo de versión es como mínimo 2.2.0;
- los esquemas de salida de terceros se validan sin resolver `$ref` remotos;
- y se vuelve a revisar la lista de avisos.

Descartado:
- **FastMCP 4.2.11** (Prefect, Apache-2.0) [V]. Es un proyecto aparte del SDK oficial: depende de `fastmcp-slim`, no de `mcp` directamente, y no se comprobó si `fastmcp-slim` depende de `mcp` [NV]. Tiene muchos extras (anthropic, openai, gemini, azure…), dos avisos propios de 2026 y publica versiones casi a diario. Para seis herramientas por stdio no aporta nada que justifique una dependencia más.
- **Línea 1.x del SDK:** sigue recibiendo mantenimiento, pero 2.x es la línea estable y la que implementa la revisión 2026-07-28.

---

## 2b. Pydantic (añadido el 2026-12-22, paso 4)

| Dato | Valor |
|---|---|
| Versión | **2.14.4** (v2.14.4 en GitHub: 2026-11-19) [V]; fija `pydantic-core==2.50.5` [V] |
| Licencia | MIT [V] |
| Python | `>=3.10`; clasificadores 3.10–**3.15** [V] |
| Dependencias | `annotated-types`, `pydantic-core`, `typing-extensions`, `typing-inspection` [V] |
| Windows | `uv add` instaló la rueda precompilada de `pydantic-core` en Windows x64 con Python 3.15.2, sin compilar [V: prueba local]. No se pudo leer la lista de ruedas de PyPI (el JSON supera el límite de descarga) [NV] |
| Línea 1.x | v1.10.27 (2026-10-29) se anuncia como la última versión de V1 [V] |

**Avisos de seguridad** [V: pestaña de avisos del repositorio y base de datos global]: 8 en el repositorio, todos moderados.
- Los dos que afectan a **v2** en 2026 son omisiones de validación de claves extra: GHSA-qpmf-fgh3-ff25 (validación de modelos desde JSON) y GHSA-3r8g-cqwr-jr29 (campos con alias en TypedDict y dataclasses). Se corrigieron en **2.14.2**.
- GHSA-955g-x97g-8mcp (URLs multihost) y GHSA-gj4f-r7mf-jjxh (exponentes en `Fraction`) se corrigieron en **2.14.0**.
- Los demás afectan solo a V1, o son de 2021 y 2024 (CVE-2021-29510 y CVE-2024-3772).
- `pydantic-core` no tiene avisos propios.
- Los rangos de versiones afectadas se deducen de las notas de versión, porque no se abrieron los avisos uno a uno [I].

**Veredicto [O]:** adoptar **`pydantic>=2.14.2,<3`**, que deja fuera todos los avisos de v2. ANCHOR valida diccionarios que salen del lector YAML (`model_validate`) y usa `extra="forbid"` en todos los modelos.

## 3. Efecto sobre D3 (versión de Python)

- PyYAML 6.0.5 y `mcp` 2.4.0 ya declaran soporte para **Python 3.15** [V]. El único bloqueo conocido para 3.15 sigue siendo Graphify (`<3.15`, informe 0001).
- Como Graphify se integra por importación de su `graph.json` (hipótesis de D5) y se ejecuta con su propio intérprete instalado por `uv tool`, el rango de ANCHOR podría ampliarse a **3.12–3.15** sin conflicto [I].
- **Decisión:** D3 aprobada el 2026-12-22 con el rango 3.12–3.15.

## 4. Pendiente

- Leer los 7 avisos de `mcp` cuyos rangos no se consultaron, aunque por su título no afectan a stdio.
- Confirmar que `anchor-mcp` no abre conexiones de red: prueba con la red bloqueada en la Fase 3 o 4.
- Confirmar con tests que el cargador basado en `BaseLoader` rechaza los alias y las claves `<<`, y que no expande estas últimas.
- Revisar las demás dependencias del stack con este mismo método: Pydantic, Typer, Rich, NetworkX, `python-ulid` o equivalente.
- Cuando 2.4.1 aparezca en PyPI, revisar sus notas y subir el suelo de versión.
