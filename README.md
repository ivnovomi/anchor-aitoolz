<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="brand/social/readme-hero-dark-1280x400.png">
    <source media="(prefers-color-scheme: light)" srcset="brand/social/readme-hero-light-1280x400.png">
    <img alt="ANCHOR: Agents change. The project holds." src="brand/social/readme-hero-dark-1280x400.png" width="100%">
  </picture>
</p>

<p align="center">
  <b>Local-first continuity for AI coding agents.</b><br>
  Your project's decisions, tasks and history, as plain text in Git,<br>
  so every new session starts from the truth instead of from zero.
</p>

<p align="center">
  <a href="https://github.com/ivnovomi/anchor-aitoolz/releases"><img alt="Version" src="https://img.shields.io/badge/version-0.1.0-E9A23B?style=flat-square&labelColor=07131F"></a>
  <a href="#status"><img alt="Status: alpha" src="https://img.shields.io/badge/status-alpha-E9A23B?style=flat-square&labelColor=07131F"></a>
  <a href="pyproject.toml"><img alt="Python 3.12–3.15" src="https://img.shields.io/badge/python-3.12%E2%80%933.15-46C2B0?style=flat-square&labelColor=07131F&logo=python&logoColor=F3EFE6"></a>
  <a href="https://github.com/ivnovomi/anchor-aitoolz/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/ivnovomi/anchor-aitoolz/ci.yml?branch=main&style=flat-square&labelColor=07131F&label=tests"></a>
  <a href="LICENSE"><img alt="License: Apache-2.0" src="https://img.shields.io/badge/license-Apache--2.0-8FA3B6?style=flat-square&labelColor=07131F"></a>
  <a href="https://github.com/ivnovomi/anchor-aitoolz/stargazers"><img alt="GitHub stars" src="https://img.shields.io/github/stars/ivnovomi/anchor-aitoolz?style=flat-square&labelColor=07131F&color=E9A23B&logo=github&logoColor=F3EFE6"></a>
</p>

<p align="center">
  <a href="https://ivnovomi.github.io/anchor-aitoolz/"><b>Website</b></a> ·
  <a href="#quickstart"><b>Quickstart</b></a> ·
  <a href="#how-it-works"><b>How it works</b></a> ·
  <a href="#roadmap"><b>Roadmap</b></a> ·
  <a href="README.es.md"><b>Español</b></a>
</p>

---

## The problem

You open a new session and your agent has forgotten everything.

- It **re-litigates** decisions you settled last week.
- It **loses the thread** when the conversation is compacted.
- It **overwrites** work because nobody told it that file mattered.
- You switch from one agent to another and **start from zero**.

Chat history is not project memory. **ANCHOR is.**

## What ANCHOR does

ANCHOR keeps your project's knowledge in a `.anchor/` folder, next to your code and versioned with it:

```
.anchor/
├── records/
│   ├── memory/      decisions and facts      dec_01MAFJBTWG3W09NK3T3HG6KF1Y.md
│   ├── task/        work in progress          tsk_…
│   ├── research/    what was investigated     res_…
│   └── policy/      what must not be touched  pol_…
└── events/          append-only history, one file per session
```

Every record is a Markdown file with a small YAML header. You can read it, `git diff` it and review it in a pull request:

```markdown
---
schema: anchor.record/1
id: dec_01MAFJBTWG3W09NK3T3HG6KF1Y
type: memory.decision
title: Plain text in .anchor/ is the source of truth
status: active
importance: 5
category: architecture
scope: [code:.anchor/**]
provenance:
  actor: agent:claude-code:claude-opus-5-5
  session: ses_01MAFJBT6GN4M4BS1MH1FEPNGQ
  source: docs/decisions/ADR-0001-knowledge-source-of-truth.md
created_at: 2026-12-22T19:06:32.208128Z
supersedes: []
# … every field is always written, in the same order
---
Records in `.anchor/` are the source of truth. The SQLite index is derived
and can always be rebuilt: if they disagree, the files win.
```

## Principles

| | |
|---|---|
| 🏠 **Local-first** | No cloud, no account, no telemetry. It works offline. |
| 📄 **Plain text** | Markdown and JSONL in Git. No lock-in, no opaque database. |
| 🧭 **Human in charge** | Agents *propose*. Humans *accept*. ANCHOR's agent tools (MCP) cannot accept, reject or close anything. This is a working rule, not a lock: an agent with an unrestricted shell can still run `anchor accept` or edit the files, so ANCHOR records who did what and flags anything accepted by an agent or changed outside ANCHOR. That flag is a best-effort signal, not proof: events are plain text lines in `.anchor/events/`, so anyone who can write to the repository can add one to make an acceptance look like a human's (`anchor doctor` warns about lines that look hand-written). Review changes to `.anchor/` in Git for that. |
| 🪦 **Nothing is deleted** | Decisions are *superseded*, never erased. The "why" survives. |
| 🔍 **Traceable** | Every change is an event: who, when, which session, why, and SHA-256 hashes before and after. |
| 🤝 **Vendor-agnostic** | Built for Claude Code and Codex, open to any agent. |
| 🧱 **Honest** | It never claims a guarantee it cannot prove. |

## Quickstart

> [!NOTE]
> ANCHOR is **alpha** (v0.1.0). The commands below work today. The agent integration (plugin, hooks, MCP) is next on the [roadmap](#roadmap).

You need [uv](https://docs.astral.sh/uv/).

```bash
uv tool install git+https://github.com/ivnovomi/anchor-aitoolz
```

Then, in any project:

```bash
anchor init                                   # create .anchor/ (never overwrites)
anchor propose memory.decision "Use uv for Python tooling" --importance 4
anchor review                                 # what is waiting for you
anchor accept dec_01… --reason "agreed"       # you decide
anchor log                                    # the full history
anchor doctor                                 # check that everything holds together
```

```console
$ anchor doctor
project  ~/code/my-app
records  12 files, 12 valid

No problems found.
```

<details>
<summary><b>All commands</b></summary>

| Command | What it does |
|---|---|
| `anchor init [FOLDER]` | Create `.anchor/`. Idempotent: it never overwrites anything. |
| `anchor propose TYPE TITLE` | Create a record in `proposed` state (`--body`, `--body-file`, `--scope`, `--importance`, `--source`). |
| `anchor accept / reject ID` | Decide on a proposal (`--reason`). |
| `anchor archive ID` | Retire an active record. |
| `anchor supersede OLD NEW` | Replace a record and keep both linked in the history. |
| `anchor list` / `anchor review` | List records, or only the proposals waiting for review. |
| `anchor log` | Show the event history. |
| `anchor doctor` | Integrity report: invalid records, misplaced files, duplicate IDs, broken references, supersession cycles. |
| `anchor check PATH…` | Validate record files. |
| `anchor show FILE` | Show a record, readable or as `--json`. |
| `anchor fmt PATH…` | Rewrite records in canonical form (`--check` for CI). |

Every command accepts `--json` where it makes sense and returns `0` (OK), `1` (problems found) or `2` (usage error).

</details>

## How it works

```mermaid
flowchart LR
    A["🤖 Agent<br/>(any vendor)"] -- "propose" --> P["proposed"]
    H["🧑 You"] -- "accept" --> P
    P --> R["active"]
    R -- "supersede" --> S["superseded<br/>(kept forever)"]
    P -. "every change" .-> E[("events/*.jsonl<br/>who · when · why · hash")]
    R -. "every change" .-> E
```

1. **Records** live as files. Pydantic models validate each one strictly: unknown fields, impossible dates and inconsistent links are rejected.
2. **A paranoid YAML reader** refuses anchors, aliases, tags, merge keys, duplicate keys and oversized input. Your knowledge base cannot become an attack surface.
3. **Writes are atomic** (temp file, fsync, rename). A crash never leaves half a record.
4. **The event log is append-only**, one file per session. Two branches never touch the same file, so Git merges stay clean. The before/after hashes form a chain that exposes edits made outside ANCHOR.
5. **`anchor doctor`** checks the whole graph of records and reports problems. It never changes anything on its own.

## Roadmap

| | Milestone | What you get |
|:---:|---|---|
| ✅ | **Records and validation** | IDs, schema, canonical format, `check` · `show` · `fmt` |
| ✅ | **Project and integrity** | `init`, `doctor` |
| ✅ | **History and lifecycle** | Event log, `propose` · `accept` · `reject` · `supersede` · `log` |
| ✅ | **Search index** | SQLite + full-text search: `anchor query "which python version?"` |
| ✅ | **Recovery** | `anchor recover` and `anchor checkpoint`: a briefing at every session start, with what happened, what is half done and which decisions rule |
| 🔨 | **Claude Code plugin** (alpha) | Install once, run `/anchor:start`. The briefing is injected automatically at session start and after every compaction. See [`plugins/anchor`](plugins/anchor/) |
| 🔨 | **Context engine** | `anchor context <file>` and the MCP tool `anchor_context`: only the decisions and constraints that apply to the files at hand, with citations, within a token budget. Graph traversal and automatic injection before edits come next |
| 🔨 | **MCP server** | `anchor mcp` over stdio: recover, query, show, propose and checkpoint as agent tools. Accepting stays human: the MCP tools cannot accept, reject or close |
| 🔜 | **Codex** | The same experience in Codex |
| 🔜 | **Guardian** | File protection levels (L0–L4) with an honest report of what is really enforced |

The full design is in the [product specification](docs/spec/0001-product-specification.md), and every dependency choice is backed by a [research report](docs/research/).

## Status

ANCHOR is built in public, and it uses itself: [`.anchor/`](.anchor/) in this repository holds its own decisions.

Expect breaking changes before 1.0. Ideas, issues and stars are very welcome. ⭐

## Development

```bash
git clone https://github.com/ivnovomi/anchor-aitoolz
cd anchor-aitoolz
uv sync
uv run pytest
```

## Star history

<a href="https://star-history.com/#ivnovomi/anchor-aitoolz&Date">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=ivnovomi/anchor-aitoolz&type=Date&theme=dark">
    <img alt="Star history chart" src="https://api.star-history.com/svg?repos=ivnovomi/anchor-aitoolz&type=Date" width="600">
  </picture>
</a>

## License

[Apache License 2.0](LICENSE). Brand assets and fonts carry their own credits: see [`brand/CREDITS.md`](brand/CREDITS.md).
