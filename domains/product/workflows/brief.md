# Brief

How an idea, a request or a reported problem becomes a brief that is cleared to be built.

| Step | Who | What happens |
| --- | --- | --- |
| 1 | A founder | Captures something rough in Linear, in any team, and tags it `agent-intake` when it should be looked at. |
| 1a | Product owner | Reads the tagged captures, finds related ones, and groups them into pieces of work. Opens one card for each in Linear's Agents team. Proposes rejecting a capture that shouldn't be taken on. |
| 2 | Feature owner | Shapes one card into a brief and posts it as a GitHub issue labelled `agent-brief`. This is the first thing written to GitHub. |
| 3 | Product owner | Reviews the brief: sent back with `agent-brief-changes-requested`, proposed for rejection, or queued with `agent-task`. |
| 4 | Feature owner | Revises a brief that was sent back, and removes `agent-brief-changes-requested`. Steps 3 and 4 repeat. |
| 5 | Product owner | Orders the queue. When the brief at the front has no open issue blocking it and a lane has room, proposes it with `agent-task-up-next`. |
| 6 | Founder | Confirms the clearing by commenting `/approve` on the issue, which sets `agent-task-approved`. |

From there the work follows [the build workflow](../../dev/workflows/build.md). When every task under the brief has shipped, the feature owner checks what shipped against the brief. The lead's tool closes the brief once it accepts, and a founder decides when something is missing.

## Where things live

- **A founder decides every rejection.** A role that finds a capture, a card, a brief or a task shouldn't be taken on proposes rejecting it, with what it checked. Nothing starts on it until a founder rejects it or keeps it: `/reject` or `/keep` on GitHub, or the buttons in the company panel.
- **A question for a founder holds the work.** A role that can't go on without a founder's decision asks with `tools/ask/founder.py`. Nothing starts on that brief, its tasks or their pull requests until a founder comments `/answer`.
- **Rough things stay in Linear.** A capture and the card that groups it never reach GitHub. The brief does, once it is whole.
- **Briefs and tasks are GitHub issues.** Those are for agents. A brief stays one issue from the idea to shipped. Its tasks are separate issues under it, and [the build workflow](../../dev/workflows/build.md) says how the planner opens them.
- **A brief may have issues under it when it is written.** A founder often opens one for each repo. Nobody sends a brief back for that, and nobody unlinks them. The planner makes each one a task or leaves it out, and says which on the brief.
- **A brief's title says its kind.** It starts with `[Feature]` or `[Bug]`, such as "[Bug] Export takes 20 minutes for a 2 MB file". A bug moves in the bug lane.
- **Linear is for people.** The founders follow the work in Linear's Agents team, where each status is a stage of this workflow and the build workflow. [The Linear setup](../../../tools/linear-setup/README.md) defines it. The feature owner reads Linear tasks from other teams as input and doesn't manage them.
- **The order lives in Linear.** The order of the issues in the Queued status is the priority order. The product owner will propose it and a founder corrects it by dragging.

## The loop

Steps 3 and 4 get three rounds. If the brief still isn't right after the third, the product owner stops and asks a founder on the brief with `tools/ask/founder.py`, as [the rules](../../../AGENTS.md) say under "A question for a founder". Nothing starts on the brief until a founder answers with `/answer`, and the count of rounds starts again after the answer.

## Questions and comments

A founder who has a question about a brief, or wants it changed, comments on its GitHub issue and mentions `@hq-agent`. The feature owner is started within seconds and replies on the issue. Its job file says what it does at each stage.

- **Comment in GitHub, not Linear.** Linear's copy is one-way, so a comment made there never reaches a role.
- **No label is needed.** `agent-brief-changes-requested` stays the product owner's way of sending a brief back.

## The pace

Three features are in flight at most, with a separate lane for small bugs. The product owner's job file has the rules.

## Still to work out

- **Running the mirror.** Every status has a label behind it, and [the Linear mirror](../../../tools/linear-mirror/README.md) sets each issue's status from its GitHub labels. It is built, and nothing runs it on a timer yet. Until something does, a founder sets labels in GitHub.
- **A Linear key for the product owner.** It acts in Linear as Product Agent, and needs that account's key before it can write the order.
- **How a founder's input reaches the feature owner** without a founder starting the run by hand.
- **Changing a brief that is already being planned or built.** The feature owner says what the change would affect and stops. How the planner and the builder learn of an agreed change isn't worked out.
- **The acceptance check.** Once every task under a brief has shipped, the lead's tool starts the feature owner's "Accept". It reads the brief, the plans, the merged pull requests and their final evals, and runs nothing. When every criterion is met it sets `agent-brief-accepted`, and the tool closes the brief with a comment naming the merged pull requests. Otherwise it asks a founder on the brief, who can close it as it is or have the missing part planned. [The lead's README](../../../tools/lead/README.md#when-every-task-has-shipped) has the conditions. The brief's card in Linear stays at "Plan" while its tasks are built, and moves to "Shipped" when the brief closes. A founder who finds something missing after the close reopens the brief, and the tool then leaves it for a person to close.
- **Ordering the queue.** The lead starts "Clear the next" when the queue changes, and the product owner picks the next brief by its own judgement. Writing the order to Linear waits for a Linear key for the product owner's account.
