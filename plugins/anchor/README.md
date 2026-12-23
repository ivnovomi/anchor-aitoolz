# ANCHOR plugin for Claude Code

Every session starts with your project's decisions, open tasks and recent changes, and they come back after every compaction.

## Install

The only requirement is [uv](https://docs.astral.sh/uv/).

1. In Claude Code, add the marketplace and install the plugin:

   ```
   /plugin marketplace add ivnovomi/anchor-aitoolz
   /plugin install anchor@anchor-aitoolz
   ```

2. Open a project and run `/anchor:start`.

That's it. The plugin brings its own `anchor` command (`bin/`): it uses ANCHOR if you already installed it (`uv tool install git+https://github.com/ivnovomi/anchor-aitoolz`), and otherwise runs the exact version pinned in [`cli-version`](cli-version) with `uvx`. The first run downloads it, in about 5 seconds; after that it works offline. Nothing is installed system-wide and your repository is not touched.

## What it adds

| | |
|---|---|
| **SessionStart hook** | Injects `anchor recover` at startup, on resume, after `/clear` and after compaction. In a project without `.anchor/` it only suggests `/anchor:start`, and creates nothing. |
| `/anchor:start` | Creates `.anchor/` and proposes the decisions your repository already documents. |
| `/anchor:recover` | Where things stand. |
| `/anchor:review` | Accept or reject proposals, and confirm finished tasks, with buttons in the chat. The agent offers it by itself when something is waiting. |
| `/anchor:checkpoint` | Save the session's state for the next one. |
| **MCP server** `anchor` | Tools for the agent: `anchor_recover`, `anchor_context` (the decisions and constraints that apply to the files it is about to change), `anchor_query`, `anchor_show`, `anchor_propose`, `anchor_task`, `anchor_checkpoint`. There is deliberately no tool to accept, reject or close a task: the agent can say a task is done, and you confirm it. |

## What it does not do yet

- There is no file protection yet: Guardian is on the roadmap.
- On Windows the hook runs through Git Bash, which Claude Code normally uses already.
- ANCHOR's hooks are cooperative. They give the agent the right context, but they cannot force it to follow that context.

The hook runs `anchor` with the permissions of your user, like any other plugin. Review [`hooks/hooks.json`](hooks/hooks.json) before installing.
