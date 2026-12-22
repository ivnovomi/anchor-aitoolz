---
name: review
description: Walk the user through ANCHOR proposals waiting for review, so they can accept or reject each one. Use when the user asks to review pending decisions or proposals.
---

# Review proposals with the user

1. Run `anchor review --json` to get the pending proposals.
2. If there are none, say so and stop.
3. Present them in small groups of 3 to 5. For each, show the ID, the title and one sentence on what accepting it would mean. Read the full record with `anchor show <file>` if you need to.
4. Ask the user what to do with each one.

**Only act on the user's explicit answer for each proposal.** Never accept or reject on your own judgement.
- Accept: `anchor accept <id> --actor human:owner --reason "<the user's words>"`
- Reject: `anchor reject <id> --actor human:owner --reason "<the user's words>"`

The decision is the user's, so it is recorded as `human:owner`, with their reason.

Skip anything the user does not answer, and leave it as proposed. At the end, say what was accepted, what was rejected and what is still pending.
