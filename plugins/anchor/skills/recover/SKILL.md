---
name: recover
description: Show the project's current state from ANCHOR - decisions in force, open tasks, proposals waiting for review and what changed since the last checkpoint. Use when the user asks where things stand, what was decided, or to catch up before working.
---

# Project briefing

Run `anchor recover`.

Summarize it for the user in a few lines:
- the decisions in force that matter for the current work;
- open tasks;
- anything changed outside ANCHOR, because nobody has reviewed it;
- how many proposals are waiting for review.

Do not paste the whole report unless the user asks for it.

If the user asks about a specific topic, search first with `anchor query "<topic>"`, then read the relevant record with `anchor show <file>`.
