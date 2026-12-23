---
name: review
description: Walk the user through what ANCHOR has waiting for review - proposals to accept or reject, and tasks to confirm as done. Use when the user asks to review pending decisions, proposals or tasks.
---

# Review proposals with the user

1. Run `anchor review --json` to get what is waiting. It has two kinds of items:
   - **proposals** (`status` is `proposed`): accept or reject;
   - **tasks that say they are done** (`state` is `done_claimed` or `done_verified`): close, or keep open. Ask about these as tasks, even if they are still proposed.
2. If there is nothing, say so and stop.
3. Read each one with `anchor show <id>` so you can explain it in one sentence: what accepting it would mean, or what was done.

## Ask with buttons when you can

If you have a tool for asking the user multiple-choice questions (in Claude Code it is `AskUserQuestion`), use it:

- One question per proposal, at most 4 questions per call. Ask about the most important proposals first.
- The question names the proposal: its title, then one sentence on what accepting it would mean. Write it in the user's language.
- The header is a short tag of at most 12 characters, such as the decision's number or topic.
- For a proposal, offer exactly these three options, in this order, in the user's language: **Accept**, **Reject**, **Later**. Each option's description says what happens: accepting makes it binding for every future session; rejecting archives it; later leaves it as proposed.
- For a task that says it is done, offer exactly: **Close**, **Still open**, **Later**. Closing archives it as done; still open puts it back in progress; later leaves it as it is. Say in the question whether it is verified or only claimed.
- Do not mark any option as recommended. The decision is the user's.

Before each call, say in one line how many proposals are left. Then ask the next group, until none are left or the user stops.

If you have no such tool, present the proposals as text in groups of 3 to 5, with the ID, the title and the same sentence, and ask what to do with each.

## Act only on the user's explicit answer

Never accept or reject on your own judgement.

- **Accept:** `anchor accept <id> --actor human:owner --reason "<reason>"`
- **Reject:** `anchor reject <id> --actor human:owner --reason "<reason>"`
- **Close** a task: `anchor task <id> close --actor human:owner --reason "<reason>"`
- **Still open**: `anchor task <id> reopen --actor human:owner --reason "<reason>"`
- **Later**, or no answer: do nothing; it stays as it is.

The reason records what the user chose, and how, in their words: for a button, for example `Accepted by the user with a button in /anchor:review`, followed by any note they added. If they typed their own answer, put their text in the reason.

If a typed answer is not clearly one of the options (for example a question or a change to the proposal), do not act on that proposal. Answer them, and ask about it again.

At the end, say what was accepted, rejected or closed, and what is still pending.
