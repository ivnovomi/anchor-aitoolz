# ANCHOR plugin for Claude Code

Every session starts with your project's decisions, open tasks and recent changes, and they come back after every compaction.

## Install

1. Install the ANCHOR command-line tool once. It needs [uv](https://docs.astral.sh/uv/):

   ```
   uv tool install git+https://github.com/ivnovomi/anchor-aitoolz
   ```

2. In Claude Code, add the marketplace and install the plugin:

   ```
   /plugin marketplace add ivnovomi/anchor-aitoolz
   /plugin install anchor@anchor-aitoolz
   ```

3. Open a project and run `/anchor:start`.

## What it adds

| | |
|---|---|
| **SessionStart hook** | Injects `anchor recover` at startup, on resume, after `/clear` and after compaction. In a project without `.anchor/` it only suggests `/anchor:start`, and creates nothing. |
| `/anchor:start` | Creates `.anchor/` and proposes the decisions your repository already documents. |
| `/anchor:recover` | Where things stand. |
| `/anchor:review` | Accept or reject proposals from the chat. |
| `/anchor:checkpoint` | Save the session's state for the next one. |

## What it does not do yet

- There is no MCP server yet: the agent uses the `anchor` command.
- There is no file protection yet: Guardian is on the roadmap.
- ANCHOR's hooks are cooperative. They give the agent the right context, but they cannot force it to follow that context.

The hook runs `anchor` with the permissions of your user, like any other plugin. Review [`hooks/hooks.json`](hooks/hooks.json) before installing.
