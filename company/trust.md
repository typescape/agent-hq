# Trust

When a routine may run with nobody watching, and when a role may decide more for itself. Both are earned from evidence.

A founder approves every step up. Each one is a change to a job file.

## Before a routine runs unattended

pstack's guide sets four conditions. All four have to hold.

> - You've done the task once by hand, or watched an agent do it, so you know what good looks like.
> - The agent has the tools and signals you'd use yourself: the verification skill, the profiler, the logs.
> - Every stage proves its work and can stop the line when the work misses the bar.
> - You've read a few transcripts and turned the repeated failures into tools, skills, or checks.

"Make the loop autonomous only after all four hold. Until then, run it while you watch."

## Start slow

Matt Pocock's software factory skill adds how to open up.

> Every trigger is an accelerator. Accelerators without brakes make a slop cannon. There are three brakes:
>
> - **Automated checks**: deterministic gates (types, lint, tests) that every run must pass.
> - **Automated review**: a separate run that reads the diff cold against the codebase's standards and the ticket, when there is one.
> - **Human review**: a human reads the PR before it merges; what it catches becomes new automated checks and sharper automated review.
>
> Add one automated trigger at a time, throttled at first (one bug report in ten, a clock once a day), with human review on every PR. Open the throttle as the brakes earn trust, and cap every loop of runs at a few tries before a human.

## Before a decision moves up a level

Every decision in a job file sits at proposes, decides within limits, or decides. To move one up:

1. The role has proposed it enough times to judge. The program manager counts the proposals and what a founder did with each: accepted, changed or rejected.
2. The founders have accepted the proposals as they stood for a stretch they are comfortable with.
3. The step goes to the lowest-stakes class first. Small bugs before features.
4. A wrong call at the new level can be undone.

The program manager proposes the change with that evidence. A founder approves it.

## Sources

- `cursor/plugins`, `pstack/docs/guide/07-overnight.md`, commit `21fd23b`.
- `mattpocock/skills`, `skills/in-progress/software-factory/SKILL.md`, commit `0cf239c`.

Both MIT. See [`THIRD-PARTY-LICENSES.md`](../THIRD-PARTY-LICENSES.md).
