---
name: start
description: Set up ANCHOR in the current project. Creates the .anchor/ folder and proposes the decisions already documented in the repository, for the user to review. Use only when the user asks to start or enable ANCHOR.
disable-model-invocation: true
---

# Start ANCHOR in this project

Follow these steps in order. Keep the user informed in short sentences.

## 1. Check that ANCHOR runs

Run `anchor --version`. The plugin provides the `anchor` command itself; the first run downloads it, which takes a few seconds.

If it fails because **uv** is missing, stop. Tell the user that ANCHOR needs [uv](https://docs.astral.sh/uv/) (one install, from that page) and that they should restart the session afterwards. Do not install anything yourself.

If it fails for another reason, show the error to the user and stop.

## 2. Create the project memory

Run `anchor init`. It never overwrites anything. If `.anchor/` already exists, say so and go to step 4.

## 3. Propose what the repository already decided

Read what documents the project's intentions:
- `README*`
- `CONTRIBUTING*`
- `docs/` (especially decisions, ADRs and architecture notes)
- `CLAUDE.md` / `AGENTS.md`
- the last ~30 commit messages (`git log --oneline -30`)

Find **explicit decisions**: chosen tools and versions, architectural choices, conventions, things that must not be done. For each one, run:

```
anchor propose memory.decision "<short title>" --body "<what was decided and why, in 2-4 sentences>" --source "<file or commit where you found it>" --importance <1-5> [--scope "code:<pattern>" ...]
```

**Scope.** If a decision is about a part of the code, give it a scope: one `--scope "code:<pattern>"` per folder or file it covers, for example `--scope "code:src/payments/**"` or `--scope "code:docs/api.md"`. ANCHOR uses it to give an agent only the decisions that apply to the files it is about to change. Patterns are relative to the project root, with `/`, `*` (within a folder) and `**` (any depth). Leave the scope out only for decisions that apply to the whole project (language, license, privacy, general conventions). Check that the folders exist before using them.

Rules:
- Only propose what the repository actually states. Never invent or infer decisions that are not written down.
- At most 10 proposals. Prefer the most important ones.
- **Never run `anchor accept`.** Proposals wait for the user.

## 4. Report

Run `anchor recover` and show the user a short summary:
- how many proposals you created;
- that they can review them with `/anchor:review`;
- that from the next session on, ANCHOR's briefing will load automatically.
