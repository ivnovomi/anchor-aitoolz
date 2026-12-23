---
name: review
description: Walk the user through ANCHOR proposals waiting for review, so they can accept or reject each one. Use when the user asks to review pending decisions or proposals.
---

# Review proposals with the user

1. Run `anchor review --json` to get the pending proposals.
2. If there are none, say so and stop.
3. Read each one with `anchor show <id>` so you can explain it in one sentence: what accepting it would mean.

## Ask with buttons when you can

If you have a tool for asking the user multiple-choice questions (in Claude Code it is `AskUserQuestion`), use it:

- One question per proposal, at most 4 questions per call. Ask about the most important proposals first.
- The question names the proposal: its title, then one sentence on what accepting it would mean. Write it in the user's language.
- The header is a short tag of at most 12 characters, such as the decision's number or topic.
- Offer exactly these three options, in this order, in the user's language: **Accept**, **Reject**, **Later**. Each option's description says what happens: accepting makes it binding for every future session; rejecting archives it; later leaves it as proposed.
- Do not mark any option as recommended. The decision is the user's.

Before each call, say in one line how many proposals are left. Then ask the next group, until none are left or the user stops.

If you have no such tool, present the proposals as text in groups of 3 to 5, with the ID, the title and the same sentence, and ask what to do with each.

## Act only on the user's explicit answer

Never accept or reject on your own judgement.

- **Accept:** `anchor accept <id> --actor human:owner --reason "<reason>"`
- **Reject:** `anchor reject <id> --actor human:owner --reason "<reason>"`
- **Later**, or no answer: do nothing; it stays proposed.

The reason records what the user chose, and how, in their words: for a button, for example `Accepted by the user with a button in /anchor:review`, followed by any note they added. If they typed their own answer, put their text in the reason.

If a typed answer is not clearly accept, reject or later (for example a question or a change to the proposal), do not act on that proposal. Answer them, and ask about it again.

At the end, say what was accepted, what was rejected and what is still pending.
