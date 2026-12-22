---
name: start
description: Set up ANCHOR in the current project. Creates the .anchor/ folder and proposes the decisions already documented in the repository, for the user to review. Use only when the user asks to start or enable ANCHOR.
disable-model-invocation: true
---

# Start ANCHOR in this project

Follow these steps in order. Keep the user informed in short sentences.

## 1. Check that the CLI is installed

Run `anchor --version`.

If the command is not found, stop. Tell the user that ANCHOR's command-line tool must be installed once with:

```
uv tool install git+https://github.com/ivnovomi/anchor-aitoolz
```

Explain that it requires [uv](https://docs.astral.sh/uv/) and that they need to restart the session afterwards. Do not install it yourself.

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
anchor propose memory.decision "<short title>" --body "<what was decided and why, in 2-4 sentences>" --source "<file or commit where you found it>" --importance <1-5>
```

Rules:
- Only propose what the repository actually states. Never invent or infer decisions that are not written down.
- At most 10 proposals. Prefer the most important ones.
- **Never run `anchor accept`.** Proposals wait for the user.

## 4. Report

Run `anchor recover` and show the user a short summary:
- how many proposals you created;
- that they can review them with `/anchor:review`;
- that from the next session on, ANCHOR's briefing will load automatically.
