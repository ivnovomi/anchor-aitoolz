---
name: checkpoint
description: Save an ANCHOR checkpoint at the end of a work session, so the next session (with any agent) knows what was done and what comes next. Use when the user wraps up, says goodbye or asks to save progress.
---

# Save a checkpoint

Write a short, honest summary of this session in 2 to 4 lines:
- what was done;
- what is unfinished;
- the next step.

Do not claim work was verified unless you saw it pass, for example tests that actually ran.

Then run:

```
anchor checkpoint --summary "<summary>"
```

ANCHOR derives the checkpoint itself from Git and its event log. Your summary is stored apart and marked as unverified.

Tell the user the checkpoint ID, and that the next session will start from it.
