# The lead's tool

What [the lead](../../company/roles/lead/job.md) uses to keep work moving, and the page a founder watches. It runs on a machine the founders control and starts each vendor's own command-line agent, each in its own terminal in [the Herdr app](https://herdr.dev), where a founder can watch it work.

It has started real roles on a founder's Mac through herdr-core: the product owner and the feature owner, both on Claude. Google's agent has started there and has not done real work yet. Starting runs with no agent in between, answering a mention and waking the lead for trouble are tested against stand-ins only.

| File | What it is |
| --- | --- |
| `routes.json` | Which labels start which role, what waits on a founder, the command that starts each vendor's agent, and the limits. This is the one place they are defined. |
| `lead.py` | The tool |
| `test_lead.py` | Checks every route, every decision, and a run from start to finish with a stand-in program |

## Starting it

One command starts everything. It serves the status page, starts each role when its work is due, and wakes the lead when a run needs looking into.

```bash
tools/lead/lead.py up
```

Then open `http://localhost:4000`. Each run has an "output" link that shows what the agent is doing, step by step, while it works. It works for both Claude and `agy` runs. The page redraws every five seconds and has a "Check now" button. To set work going, add `agent-brief` to an issue in one of the repos in [`../repo-setup/repos.txt`](../repo-setup/repos.txt).

The same facts show inside Herdr, in [the company layout](../herdr-panel/README.md), where a founder can also approve with a button. The tool keeps a file, `state.json`, up to date for it. To run without the web page:

```bash
tools/lead/lead.py up --no-page
```

To see the page without starting anyone:

```bash
tools/lead/lead.py up --no-lead
```

## Watching a run

Each role's session is a terminal in herdr-core, the server the Herdr app is a window onto. In the app each piece of work has a space of its own, named for the issue's title and then its number, such as "Settings page loads twice - product-web#295". A long title is cut short so the number always shows. Each role working on it has a tab there, named for the role, such as "Builder". A task's runs, and its pull request's, appear in the space of their brief. Routines with no task, such as "Clear the next", share a space named "Queue". A space shows the most urgent state of its tabs, so a blocked space is an issue that waits on a founder. The tool asks the app for these names for up to 40 seconds after a terminal opens, because the app takes a moment to pick up a terminal it didn't start. The run's output says whether the names took, and what the app answered when they didn't. Until they take, Herdr shows the session's folder name. The app shows a terminal there because it carries the labels `herdr.space` and `herdr.tab`, which is how Herdr places terminals it didn't start itself. The agent runs as an ordinary interactive session:

- You see everything it does as it does it.
- Claude and Google's agent both report their own state to the terminal. When one needs to ask something, such as permission to run a command, Herdr shows it as blocked and the status page lists it under "Waiting on you". Answer in Herdr, from the computer or the phone, and the run goes on.
- When it finishes, the last of its terminal is saved to the run's output, and the terminal is ended and removed 30 minutes later.

The lead's own check doesn't open a terminal. Its output is one click from the page.

Before the first run, this shows how herdr-core answers on the machine without giving any agent a task:

```bash
tools/lead/lead.py try-herdr claude
```

Setting `"runner"` to `"background"` in `routes.json` goes back to runs out of sight, with no Herdr needed. Those can't ask a question, so an agent that needs permission is turned down.

## What the machine needs

- Python 3 and this repo.
- The Herdr app, with herdr-core running. `tools/setup` installs the app, or herdr-core alone on a machine with no desktop, and starts the core. `up` starts the core again if it finds it stopped. The command line is `hc`. The Herdr TUI is a different program and runs don't appear in it.
- `gh`, signed in to an account that can read the repos in `repos.txt`.
- `claude`, signed in with a Claude plan.
- `agy`, signed in with a Google plan, for the planner and the builder.

[`tools/setup`](../README.md#setting-up-a-machine) checks all of it, asks for each account's token and saves it. Run that first on any new machine.

This command checks the same things without asking for anything:

```bash
tools/lead/lead.py ready
```

## Who each run acts as

There are two agent accounts, and every role acts as one of them. Each account has one file under `~/.agent-hq/accounts/`, holding its sign-ins as `KEY=VALUE` lines. `tools/setup` creates the files.

| File | Who acts as it | What is in it |
| --- | --- | --- |
| `hq-agent.env` | Lead, feature owner, product owner, plan reviewer, build reviewer, evaluator | `GH_TOKEN` for `hq-agent` |
| `hq-dev-agent.env` | Planner, builder, and the Linear mirror | `GH_TOKEN` for `hq-dev-agent`, which can push code, and `LINEAR_API_KEY` for Dev Agent |

The split follows who makes and who judges. The planner and the builder make the plan and the code as `hq-dev-agent`. Everyone who reviews or evaluates their work acts as `hq-agent`, so a reviewer is never the account that wrote what it reviews.

Each account has one token. A token's permissions cover every repo in it, and `hq-agent` needs to write files in the evidence repo to store pictures. So its token can write files in the product repos too. What keeps a reviewer from changing code today is its job file, which tells it not to. The stronger limit is the account's own role: with a triage role on the product repos and write on the evidence repo, GitHub itself would refuse the push. That isn't set up, and `setup`'s check of what a token may do would need to recognise that role first.

A run is given the GitHub token of its own account and nothing else. The Linear key goes only to [the Linear mirror](../linear-mirror/README.md), which `up` runs before each check so the cards in Linear keep up. Without that key, Linear isn't updated, and the status page says so.

A run whose account has no file uses the machine's own sign-ins. Keep the files readable by their owner only (`chmod 600`). They never go in this repo.

## On a founder's computer first

The plan is to start on a founder's work computer and move to a machine of its own within days. Until the move, limit what can go wrong:

- Create the two account files first, so no run acts as the founder on GitHub.
- Start with a few roles switched on and add the rest as each one proves itself:

```bash
tools/lead/lead.py up --only product-owner,feature-owner
```

Anything else the founder is signed in to on that computer is still within an agent's reach. That is the reason to move.

## Moving to a machine of its own

Nothing about the machine is kept in this repo, so the move is short:

1. Clone this repo and install `gh`, `claude` and `agy`. `tools/setup` installs Herdr.
2. Sign `claude` and `agy` in with the plans.
3. Run `tools/setup`. It asks for each account's token, or copy the files from the old machine into `~/.agent-hq/accounts/` first and it will only check them.
4. Run `tools/lead/lead.py up`.

Stop the lead on the old machine first, because two leads would each start the same work. One machine refuses a second lead, but two machines can't see each other. The record of runs doesn't need to move. Work in flight is found again from its labels.

## One session for each piece of work

A role keeps one session for one piece of work: a brief, the tasks under it, and the pull requests that close them. Every step that role takes on it happens in the same conversation, so it reads its job and the code once.

| When a step is due and | The tool |
| --- | --- |
| The session's terminal is still open | Sends the task to it |
| The terminal is gone | Starts a new terminal that resumes the same conversation |
| The conversation can't be resumed | Starts a new session with the full prompt, in the same folder |

- **The folder is kept too.** Each session works in `sessions/<role>--<repo>-<number>` under the state folder, with its own copy of the repo. The copy is fetched once and left as the role had it.
- **A session is told when its job has changed.** If the rules, the role's job file, its skills or its workflow have changed since its last turn, the prompt adds a line telling it to read them again.
- **A later step gets a three-line prompt.** It names the routine, tells the role to read what is new, and links the task. The role already knows who it is, its rules and its branch. The full prompt is for a fresh start.
- **A role keeps its terminal while it is in the loop.** `loops` in `routes.json` says which roles have a part in each phase: the product owner and the feature owner until the brief is approved for planning, the planner and the plan reviewer until every task's plan is passed, the builder, the build reviewers and the evaluator while a task is being built or a pull request is open. Its tab stays in Herdr for that whole phase, however long it sits quiet.
- **Once out of the loop, a Claude role leaves.** Its terminal is closed after 10 quiet minutes. If it is needed again, the same conversation is resumed in a new terminal. Claude starts under a session ID the tool chooses (`--session-id`) and comes back with `--resume`.
- **A brief shaped from a Linear card goes on in the card's session.** When a card's brief is posted with `linear.py brief`, the feature owner's session, and the card's space in Herdr, become the brief's. The product owner and everyone after join that same space.
- **Google's agent keeps its terminal open** for as long as the work is open, in the loop or not. It only tells its conversation ID when it exits, so the tool can't resume it yet. If its terminal is lost, it starts fresh from what is written on the task.
- **A session ends when its work closes.** As soon as the brief is closed, each role's terminal for it, its folder and its place on the agent's trusted list are removed, and its tabs leave Herdr. The tool reads the brief by itself first, to be sure it really is closed. The tool closes a brief itself [when every task under it has shipped](#when-every-task-has-shipped). Work with no brief above it ends when its own issue closes.
- **One run at a time for each session.** A step waits while the same role is busy on the same work.
- **A role has one session for the queue.** Its routines with no task, such as the product owner's "Triage captures" and "Clear the next", all run in it, one at a time, in one tab in the Queue space. The tab stays while any of those routines has something to look at, and comes back with its memory when one does again.
- **A role finds its programs where the lead does.** herdr-core starts terminals with its own search path, which can lack the folder `gh` is in. Each terminal gets the lead's search path ahead of its own.

Two roles never share a session, so a reviewer still comes to the work without the maker's reasoning.

A long session costs more for each turn as it grows, and the agent's cache of it lasts about an hour. A step that comes hours later re-reads the conversation at full price, though it skips re-reading the code. Claude shortens a long conversation by itself when it fills up.

## Who starts a run

The tool does, by itself. Who starts on which label has one right answer, so no agent sits between a label and the run it starts. A handover takes a second or two.

The lead's agent is woken for one thing: trouble. That is a step that failed twice in a row, a run that died, or a failed run that nothing will try again. It reads the run's output and leaves a note, which the page shows under "Needs attention". It is woken once for each, and it never holds up other runs.

## The commands

```bash
tools/lead/lead.py waiting
```

Lists every task that is waiting on a role, with one of four answers: `start`, `running`, `queued` or `stuck`. It prints repo and number only, never a title.

```bash
tools/lead/lead.py start your-org/product-web#295
```

Starts by hand what `up` would start. It refuses anything `waiting` did not answer `start` for.

```bash
tools/lead/lead.py runs
```

Lists live and recent runs.

The lead's agent uses three more:

| Command | What it does |
| --- | --- |
| `lead.py trouble` | Lists the runs that need looking into, and whether each has a note |
| `lead.py output RUN` | Shows the last 150 lines of a run's output, with every sign-in hidden |
| `lead.py note RUN TEXT` | Leaves a note on that run for a founder. It writes to this machine only, never to GitHub |

## The routes

| When it has | And not | It starts |
| --- | --- | --- |
| A brief with `agent-brief` | `agent-task`, `agent-brief-changes-requested` | Product owner: Review a brief |
| A brief with `agent-brief` and `agent-brief-changes-requested` | `agent-plan-ready`, `agent-build-ready` | Feature owner: Revise a brief |
| A brief with `agent-task-approved` | A task under it, which is a sub-issue with a plan label, `agent-brief-changes-requested`. A brief with `agent-planning` counts as having none | Planner: Plan |
| A brief whose tasks have all shipped | `agent-brief-accepted` | Feature owner: Accept |
| A task with `agent-plan-ready` | `agent-plan-changes-requested`, `agent-build-ready` | Plan reviewer: Plan review |
| A task with `agent-plan-changes-requested` | `agent-build-ready` | Planner: Revise the plan |
| An eval issue with `agent-eval` and `agent-build-ready`, a pull request of one of its tasks that is signed off and has no result | `agent-plan-changes-requested` | Evaluator: Evaluate, one at a time. Held until its group and what it runs after are ready, as [the eval](#the-eval) says |
| A task with `agent-build-ready` | An open pull request that closes it, `agent-eval` | Builder: Build |
| A pull request with `agent-pr-ready` that says which task it closes | `agent-pr-changes-requested`, `agent-pr-signed-off-claude`, `agent-pr-approved` | Build reviewer (Claude): Code review |
| A pull request with `agent-pr-ready` and `agent-pr-signed-off-claude` that says which task it closes | `agent-pr-changes-requested`, `agent-pr-signed-off-gemini`, `agent-pr-approved` | Build reviewer (Gemini): Code review |
| A pull request with `agent-pr-ready` and `agent-pr-signed-off`, whose task no eval issue names | `agent-pr-changes-requested`, `agent-pr-eval-passed`, `agent-pr-eval-skipped`, `agent-pr-approved` | Builder: Final eval, the old flow, one at a time with the evaluator's evals. Held until its group and the tasks it merges after are ready, as [the final eval order](#the-final-eval-order) says |
| A pull request with `agent-pr-ready` and both seats' sign-off labels, and a review thread for the builder to answer | `agent-pr-changes-requested`, `agent-pr-signed-off`, `agent-pr-approved` | Builder: Resolve threads |
| A pull request with `agent-pr-changes-requested` | `agent-pr-approved` | Builder: Fix. Held while the task it closes is back in planning |
| A pull request with `agent-pr-approved` | | Nobody. A founder merges it by hand, for now |

**After a merge.** Once a founder has merged an approved pull request, the tool closes the task that pull request says it closes, if the merge didn't. GitHub only does that by itself for a merge into the default branch. The tool remembers the roles' open pull requests in `pulls.json` under the state folder, and looks each one up once when it is gone. A pull request closed without a merge leaves its task open, and the builder starts on it again.

**A stuck step is tried again when its piece of work moves.** A step is stuck when the same routine has run twice on the same labels. A brief, its tasks and their pull requests are one piece of work, and what unblocks one often happens on another. So the tool gives a stuck step its two tries back when one of these came after its last try:

- a person's comment on any item of the piece of work;
- a change to the labels of another item of the piece of work, such as a task gaining `agent-build-ready` while its pull request's "Fix" is stuck.

An agent's comment and an app's never count, so a role can't set itself going again. The same comment or label change lets a step go once. The tool prints why, the run is told why in its kickoff, and the panel shows it beside the item: "Plan sent back. Tried again, because a-founder commented on product-app#1142". The tool notes label changes itself, in `labels.json` under the state folder, because GitHub's list doesn't say when a label changed. An item it sees for the first time counts as unchanged.

**A pull request names its task.** The tool joins a pull request to its task, its brief and its group by the first issue its description says it closes, such as `Closes your-org/product-web#273`. Without that line its group isn't held together, its task isn't closed after the merge and the brief never closes. So code review doesn't start on a pull request in review that lacks it. The tool comments once to say what to add, and sets `agent-pr-changes-requested`, which starts the builder's "Fix". If it comes back without the line, it isn't sent back again: it waits, the tool prints why once, and the panel lists it under Problems. `unlinked.json` under the state folder remembers which were sent back. An approved pull request is left alone. `names_its_task` in `routes.json` holds the rule and the comment's words, and `with_its_task` on the two code review routes holds the review.

**A plan handed back.** When the builder finds a locked contract wrong, it runs `tools/task/handback.py`. The task ends up with the labels a founder's `/changes` gives it, so the planner's "Revise the plan" starts. A pull request named with `--pull` gets `agent-pr-changes-requested`: its sign-offs come off, and its "Fix" waits for the task's plan, as the next paragraph says.

**"Fix" waits for the task's plan.** The builder's job says not to build while its task isn't ready to build, so a "Fix" started then ends with nothing done. The tool holds "Fix" on a pull request while the task it closes carries `agent-plan-ready` and lacks `agent-build-ready`: the plan is with the plan reviewer or back with the planner. The panel shows "Waits for its task's plan" beside the pull request, and the held step uses up no try. A pull request that closes no task, or whose task was never planned here, is not held. `waits_for_its_task` on the route in `routes.json` holds the rule.

**Two build reviewers.** A pull request needs a sign-off from each seat, Claude then Gemini, and each seat sets its own label. The tool sets `agent-pr-signed-off`, the label a founder waits for, once both are on, the checks on the latest commit have passed and no review thread is open, and removes it if a seat's label goes. A pull request that is sent back loses every sign-off, so both seats review again after the fix. `sign_off` in `routes.json` holds this rule. Both seats share one job file and act as `hq-agent`.

**Checks hold the sign-off.** A sign-off stands only on a commit whose checks have all finished and passed. When both seats have signed, the tool reads the checks on the pull request's latest commit before it sets `agent-pr-signed-off`.

| The checks | What the tool does |
| --- | --- |
| All passed, or the commit has none | Sets `agent-pr-signed-off` |
| Some are still running | Waits, and reads them again every half minute. The panel says "Both reviewers signed off. Waits for its checks" |
| One failed | Comments with the names of the failed checks, sets `agent-pr-changes-requested` and takes both seats' labels off. The builder's "Fix" starts |
| They can't be read | Sets nothing. The panel lists it under Problems, with what GitHub said and which permission the token lacks |

- **What a check is.** A GitHub Actions workflow run, or a commit status. Only the latest run of each workflow counts. A failed run is named by its failed jobs, as GitHub shows them: "CI / Orchestrator (unittest 2/6)".
- **What counts as passed.** A result of `success`, `skipped` or `neutral`. Anything else that has ended counts as failed, a cancelled or timed-out run included. `sign_off.checks` in `routes.json` holds the list.
- **A commit goes back for its checks once.** If the same commit comes back signed by both seats and still fails, the tool doesn't send it back again. It waits and lists the pull request under Problems. Re-running the check on GitHub until it passes, or a new commit, moves it on. `checks.json` under the state folder remembers what was done for each commit.
- **Which sign-in reads them.** The lead's, which is `hq-agent`'s token. It needs Actions and Commit statuses set to Read-only on each product repo. `tools/setup --check` says when a token lacks them.
- **What isn't seen.** A check that another app reports only through GitHub's Checks API. That API refuses fine-grained tokens, so the tool reads workflow runs and commit statuses, and the product repos' checks are all one or the other today.
- **A reviewer reads the same thing** with `python3 agent-hq/tools/checks/read.py PULL_REQUEST_URL`.

**Open review threads hold the sign-off.** A review thread is one inline comment on the code and the replies under it. When both seats have signed, the tool reads the pull request's threads as well as its checks. It sets `agent-pr-signed-off` only when none is open.

| The open threads | What the tool does |
| --- | --- |
| None | Nothing holds the sign-off |
| A reviewer or an app opened it, or a person opened it and no agent has answered since | Starts the builder's "Resolve threads" routine. Both seats' labels stay on. The panel says "Both reviewers signed off. 3 review threads still open: the builder answers them" |
| A person opened it and an agent wrote the last reply | Starts nobody. The panel lists it under Your decisions, with the count: that person resolves it on GitHub, or replies |
| They can't be read | Sets nothing. The panel lists it under Problems, with what GitHub said and which permission the token lacks |

- **No new review round for bookkeeping.** The builder answers and resolves with the sign-offs left on. Only a thread that needs a code change goes back: the builder sets `agent-pr-changes-requested`, and the fix round and both reviews follow as usual.
- **It can't wait unseen.** If two "Resolve threads" runs in a row leave the same thread as it was, the step shows as stuck under Problems, and says so. `/retry` lets it try again. A thread a person has written in again since the last run is a new turn and doesn't count toward that.
- **Outdated threads count.** GitHub marks a thread outdated when the code under it changes. That doesn't say the finding was fixed, so it has to be resolved on purpose.
- **A check that failed comes first.** A pull request sent back for its checks goes to a fix round, and its threads are handled there.
- **How it is read.** Only GitHub's GraphQL API knows whether a thread is resolved. The lead's token needs Pull requests set to Read and write on each product repo. `tools/setup --check` says when a token can't read threads.
- **How soon it notices.** The tool looks again when a run ends, so the builder's answers are seen at once. A thread a person resolves on GitHub is seen at the next timed look, within five minutes, or at once with "Check now".
- **The roles use** `python3 agent-hq/tools/threads/threads.py` to list, answer, resolve and reopen threads. `"threads": true` under `sign_off` in `routes.json` switches the hold on.

### The eval

Once the pull requests of an eval are signed off, the evaluator runs "Evaluate" on the eval issue and sets `agent-pr-eval-passed` or `agent-pr-eval-skipped` on each, or sends the one at fault back. Only then is a founder asked to approve, and an approval given earlier waits for it. When a sign-off comes off, for a fix or a new commit, the eval's label comes off with it. `evals` in `routes.json` holds the rules below.

- **An eval issue names its group.** It is an issue under the brief that carries `agent-eval`, with a block in its body, written by [`tools/eval/open.py`](../eval/open.py), that names the tasks it covers and the tasks it runs after. A pull request is joined to its eval by the task it says it closes. [`tools/eval/show.py EVAL_URL`](../eval/show.py) prints it as this tool reads it.
- **It starts once the group is ready.** A pull request of one of its tasks has to be signed off and without a result, so nothing starts before the build or after every one has its result. It is then held, and shows as queued with the reason, until every other task it names has a signed-off pull request, or is closed, and every task it runs after has closed as completed. A task it names that the list of open issues lacks, such as one that merged, is read once a look, as for [the final eval order](#the-final-eval-order).
- **It is reviewed and locked like a task.** `agent-plan-ready` starts the plan review, `agent-plan-changes-requested` and a founder's `/changes` send it to the planner, and `agent-build-ready` locks it. The builder's "Build" never starts on it.
- **The group moves together.** When a pull request of an eval loses its result, because a new commit or a fix took its sign-offs off, the tool takes the result off the other pull requests of the eval too, and the eval runs again once every one is signed off. A pull request a founder has approved keeps its labels, because taking an approval off is a founder's call. The tool says once, and the panel lists under the founders' decisions, that its eval no longer covers the partner's current commit. `stale-evals.json` under the state folder remembers what was said. Nothing is taken off while a run is live on the eval issue, because the evaluator labels one pull request at a time.
- **It is closed with its pull requests.** Once no pull request of its tasks is open and every task it names is closed, one at least as completed, the tool closes the eval issue as completed, as it closes a task.
- **A pull request its brief's evals leave out waits.** When a brief has an eval issue and none names a pull request's task, that pull request's eval is held, with a reason that says so, until the planner adds the task to an eval. An eval issue whose block a hand broke names nobody, so its pull requests wait too, and the panel lists it under Problems.
- **A pull request with no eval issue under its brief** is evaluated as before: the builder runs "Final eval", held by [the final eval order](#the-final-eval-order). That is the old flow, for the briefs planned before eval issues existed. The tool remembers, in `old-flow.json` under the state folder, the open briefs it has seen using it, and prints once when the last of them stops, so the old route can be removed.
- **One at a time, first come first served.** The evaluator's evals and the builder's old final evals share one staging, named by `one_at_a_time` on both routes. The tool notes when each became ready, in `line.json` under the state folder, and starts the one that has waited longest. The rest show as queued. The lead agent has no say in the order.
- **Staging is held for as long as the run lasts.** The next eval starts when the run ends. The tool doesn't clean staging itself: the evaluator, or the builder in the old flow, puts it back as the last step of an eval, and checks it is clean as the first step of the next, so an eval that broke off doesn't spoil the one after it.
- **The panel shows each eval issue's stage** and the verdict line of its last run.

### The final eval order

This is the old flow, for briefs planned before eval issues existed. Each task can carry a section in its body, headed "Final eval order", that names two lists of other tasks under the same brief. `tools/task/open.py` writes it when the planner gives `--evaluated-with TASK` or `--merges-after TASK`, and `tools/task/order.py` sets, changes or removes it later. `order.py TASK_URL --show` reads every task of the brief and prints the task's group and what it merges after as this tool works them out, including tasks that name it from their own side. The form is fixed, between two marker lines, so a role doesn't write it by hand:

```
<!-- eval-order: written by tools/task/order.py. Change it with that tool, not by hand. -->
## Final eval order

- Evaluated together with: your-org/product-web#273
- Merges after: your-org/product-api#571
<!-- /eval-order -->
```

A pull request's final eval is held, and shows as queued with the reason, until all of this is true:

- **Every other task of its group has a signed-off pull request.** The group is the pull request's task and every task joined to it by "Evaluated together with", whoever names whom, so one side is enough. Each other open task needs an open pull request that carries `agent-pr-signed-off`, in whichever repo it is. A task with no pull request yet holds the eval. A task that has shipped, or was closed as not planned, holds nothing.
- **Every task the group merges after has merged.** That task has to be closed as completed, which the tool does itself once its pull request merges. Until then the reason names it and its pull request. A task the group merges after that was closed any other way, as not planned or as a duplicate, holds the eval, with a reason that says it never will merge and that the order needs changing.
- **The order can be met.** A task that is both in the group and has to merge after a task of it, and merges that wait for each other in a loop, hold the eval with a reason that names the tasks. So do a task named from another brief and a pull request named in place of a task. `order.py` refuses all of these before it writes, so they only come from editing the body by hand.
- **Every section of the brief reads.** A section a hand edit broke, on any open task of the brief, holds every final eval of the brief. A broken section can't say whom it names, so a task with no section of its own would otherwise go ahead without the tasks that named it.
- **No section has gone missing.** A planner who rewrites a task's body from its plan can drop the section, and a body without one reads the same as a body that never had one. So the tool remembers, in `orders.json` under the state folder, each open task it has seen with a section. A task that had one and has lost it holds every final eval of its brief. The tool prints that once, and the panel lists the task under Problems. The hold ends when the section is back, set with `tools/task/order.py`, or when a founder comments `/retry` on the task to go on without it. A task that closes is forgotten. The memory is on this machine, so a section lost while the lead was stopped, or before a move to another machine, isn't noticed.

What else holds:

- **One at a time.** A group's pull requests are all ready at once, and the one that has waited longest starts. The rest show as queued because they share one staging, and the builder's one run covers them.
- **A task with no staging in a group** waits with the group, and the builder posts a skip on its pull request in the same run. A task the others need live belongs under "Merges after" instead.
- **A brief whose tasks carry no section** is evaluated as before sections existed. A final eval waits only for the other pull requests of the work that are open and not yet signed off, and not for a task that has no pull request yet. When a brief with two or more tasks has a pull request waiting for its final eval, the tool prints once that the brief declares no order. Once any task of a brief carries a section, a task of that brief with none is evaluated by itself.

What it reads:

- **Nothing more for open tasks.** The sections and the pull requests come from the lists of open issues the tool already reads.
- **One read for each task named that isn't in those lists**, such as a task that merged first and is closed. It is read only while a pull request of that brief waits for its final eval, and once in each look. A task read as closed as completed, with a section that reads or none, isn't read again while the tool runs, because nothing about it can change what it holds. Anything else is read again on the next look, so a reason fixed on GitHub is seen. A task that shows up in the list of open issues again is forgotten, and read afresh if it closes.
- **A read that fails holds the eval.** The tool prints why once, the panel lists the pull request under Problems, and the next look reads it again.

A brief and its plan are separate issues. The planner gives each pull request the work needs a task, as a sub-issue of the brief, with [`tools/task/open.py`](../task/open.py). It opens a new issue, or adopts one a founder already put under the brief.

**A brief is planned once a task is under it.** A task is a sub-issue, open or closed, that carries `agent-plan-ready`, `agent-plan-changes-requested` or `agent-build-ready`. `planned_when_a_task_has` in `routes.json` names those labels. A sub-issue with none of them is not a task, so a brief a founder wrote with issues under it still starts the planner.

- **How it is read.** GitHub's list of open issues gives each brief a count of its sub-issues and nothing about them. A brief with none is unplanned. For a brief that has some, and labels that would otherwise start the planner, the tool first looks for an open task in the list it already has. Only when it finds none does it read the brief's sub-issues, with one request. That read also names closed issues and issues in other repos.
- **A read that fails starts nobody.** If GitHub refuses the read, or lists fewer issues than the brief's count, the planner is not started on that look. A read that lists more is newer than the count, and is believed. The tool prints why once, and the panel lists the brief under Problems. The usual cause is a sub-issue in a repo the lead's token can't read.
- **The planner is started once.** The sub-issues are read after the record of runs. So a "Plan" run that has ended is always seen together with the labels it set. While it is live, nothing else starts on the brief.
- **A planner that changes nothing is stuck after two tries**, like any step. A brief whose "Plan" run adopted nothing and opened nothing still looks unplanned, and the limit on tries stops the third run.
- **A half-finished plan is noticed.** `tools/task/open.py` labels the brief `agent-planning` before it writes a task, and the planner's last step, `tools/task/planned.py`, takes the label off. A brief that carries it counts as unplanned whatever is under it, with no read, so a planner that stopped half way is started again, within the usual two tries, and opens the tasks still missing. The label is on GitHub, so this holds after a restart or a move to another machine. `still_planning` in `routes.json` names it.
- **Briefs planned before the label.** A brief without it is read as before, so the briefs in flight don't start the planner again. For those the record of the "Plan" run still keeps the brief from being closed, as below.

A brief that was planned before this split, with the plan as a comment on it, carries the task labels itself. The same routes move it on.

An issue that carries `agent-rejection-proposed` starts nobody, whatever else it carries. An issue or a pull request that carries `agent-needs-human-input` starts nobody either, and neither does anything else in its piece of work: its brief, the brief's tasks and their pull requests. [A question for a founder](#a-question-for-a-founder) says more. `agent-task-up-next` without `agent-task-approved`, and a pull request whose final eval has passed or been skipped without `agent-pr-approved`, start nobody. The page lists them under "Waiting on you". A founder moves each on by commenting `/approve`.

### When every task has shipped

The tool closes a brief once all the work under it has shipped and the feature owner has accepted it, and comments on the brief to say so. Until a brief is closed, its sessions and its space in Herdr stay. `when_every_task_has_shipped` in `routes.json` holds the rule, and taking it out switches this off.

A brief is closed when all of these are true:

- **It has tasks, and each is closed as completed.** A task closed as not planned leaves the brief open for a person. An eval issue counts as one of its tasks, and ships when it is closed as completed, which the tool does once its pull requests have merged. A brief with no task under it is never closed, whatever is closed under it: an issue a founder put there and closed earlier is not its work.
- **A merged pull request says it closes each task.** A task someone closed by hand, with no merged pull request, leaves the brief open. An eval issue has no pull request of its own, so this isn't asked of it.
- **Nothing is still going.** No pull request of the work is open, and no run on it is live.
- **The planner's run didn't end badly.** The planner opens every task in one "Plan" run, and nothing on GitHub says that run finished. So the tool reads its own record of runs: if the brief's latest "Plan" run died, failed or reported trouble, a task may be missing and the brief stays open. A brief with no "Plan" run on record, such as one whose tasks a founder opened by hand, isn't held by this.
- **Nobody waits on a founder.** The brief carries neither `agent-needs-human-input` nor `agent-rejection-proposed`, and no item of the work carries a question.
- **The planner said every task is open.** The brief doesn't carry `agent-planning`.
- **The feature owner accepted it.** The brief carries `agent-brief-accepted`. While every other condition holds and that label is missing, the tool starts the feature owner's "Accept" on the brief and prints once that it did. The check reads the brief, the plans, the merged pull requests and their final evals, and runs nothing. It ends with the label, or with a question for a founder on the brief, which holds it. `accepted_by` in the rule names the label: without it, a shipped brief is closed as before.
- **It was never reopened.** A brief that a person reopened is theirs to close. The tool reads this from the brief's history on GitHub, so it holds after a restart or a move to another machine.

What the tool does and doesn't do:

- **It reads everything again first.** GitHub's list of open issues only says which briefs are worth a look. Before it writes anything, the tool reads the brief, the tasks under it and each task's history one by one. A list that came back short, or a read that fails, closes nothing.
- **Tasks in other repos count.** The tasks come from GitHub's sub-issue list, which names tasks in any repo.
- **An issue the planner left out keeps the brief open.** Every sub-issue counts here, with or without a plan. While a left-out issue is open, every task is closed and nothing of the work is still going, the tool prints once that the brief stays open because of it. A left-out issue that a person closes has no merged pull request, so the brief still stays open for a person. Taking the issue out from under the brief lets the tool close the brief.
- **The comment is written once.** It names each task and the pull requests that were merged for it, and says that reopening the brief brings it back as live work. If GitHub refuses the close, the next look tries the close again without a second comment. `briefs.json` under the state folder remembers that.
- **A brief it leaves open is named once.** The tool prints why. It reads that brief again when its tasks or labels change, and otherwise once an hour.
- **A brief left open for a person is listed for the founders.** A task closed as not planned or by hand, an issue the planner left out, a brief a person reopened and a "Plan" run that ended badly each wait for a person. The page lists the brief under "Waiting on you" and the panel under "Your decisions", with the reason, until it changes.
- **A brief that was already fully shipped** when the tool starts is closed on its first look.
- **Linear follows.** A brief closed as done moves its card to "Shipped", as [the Linear mirror](../linear-mirror/README.md) says.

## How fast it reacts

`up` doesn't wait out a fixed interval. It looks again as soon as there is a reason to:

- **A run ends.** The run tells the tool, and the next role is started within seconds.
- **Something changes on GitHub.** Every 5 seconds the tool asks GitHub one small question for each repo: has any issue or pull request changed? A label or a comment is picked up on the next pass. GitHub answers "not modified" without counting the request against the hourly limit, so asking this often costs nothing.
- **Someone presses "Check now"** on the page.
- **Five minutes pass** with none of the above, as a safety net.

The page is drawn from the tool's last look and reads nothing from GitHub itself.

## Slash commands

A founder steers the work by commenting on an issue or a pull request in GitHub. The comment starts with the command. The tool sees it within seconds and sets the labels it stands for, so nobody edits labels by hand.

| Command | On | Does |
| --- | --- | --- |
| `/approve` | A brief that carries `agent-task` and not yet `agent-task-approved` | Adds `agent-task-approved`. Planning starts |
| `/changes` | A task whose plan is written, or an eval issue | Adds `agent-plan-changes-requested` and removes `agent-build-ready`. The planner revises the plan or the eval, reading the rest of the comment as the reason |
| `/approve` | A pull request that carries `agent-pr-signed-off` and `agent-pr-eval-passed` or `agent-pr-eval-skipped` | Adds `agent-pr-approved`. A founder then merges it |
| `/changes` | A pull request in review, signed off or approved | Adds `agent-pr-changes-requested`, and takes `agent-pr-approved` off when it is there. The tool then takes every sign-off and the final eval's result off, the builder fixes it, reading the rest of the comment as the review, and both build reviewers look again |
| `/reject` | An issue a role proposed for rejection | Closes it as not planned and takes `agent-rejection-proposed` off |
| `/keep` | An issue a role proposed for rejection | Takes `agent-rejection-proposed` off. The roles go on with it, reading the rest of the comment as the reason |
| `/answer` | An issue or a pull request where a role asked a founder a question | Takes `agent-needs-human-input` off. The roles go on with the piece of work, reading the rest of the comment as the answer. Earlier runs stop counting toward a stuck step |
| `/retry` | An issue or pull request with a stuck step, or a task that lost its section on how its final eval runs | Lets the step run again. Earlier failures stop counting. A person's comment anywhere in the same piece of work does the same by itself. On a task that lost its section, the tool forgets the section, and the brief's final evals go on without it |

- **The command comes first.** `/approve` at the start of the comment counts. "please /approve", a quoted line or a command in the middle doesn't. Anything after the command is for people and roles to read.
- **The tool answers on the comment.** A thumbs-up means done. A confused face comes with a one-line reply that says why it didn't apply.
- **Only a person's comment counts.** A comment by `hq-agent`, `hq-dev-agent` or a GitHub app is never a command, so no role can approve its own work. Anyone else who can comment can use them: the repos are private.
- **Each comment is obeyed once.** The tool keeps a record in `commands.json` under the state folder, and skips a comment that already carries its reaction.
- **GitHub's own review buttons work too.** Approving a pull request in GitHub counts as `/approve`, and requesting changes counts as `/changes`. Only a person's latest review counts, and only while it covers the pull request's latest commit. An approval given before both build reviewers have signed waits, and takes effect once they have.
- **The labels still work.** Setting one by hand does the same thing.

`slash_commands` in `routes.json` defines each command: where it applies, and the labels it adds and removes. A new one is a new line there.

Setting a label is the one time the tool writes to GitHub. It does it as `hq-agent`.

## A question for a founder

A role that can't go on without a founder's decision asks with [`tools/ask/founder.py`](../ask/founder.py). The tool comments with the question and its options, and sets `agent-needs-human-input` on that issue or pull request.

- **The whole piece of work is held.** While the label is on, the tool starts nobody on that item, on its brief, on the brief's tasks or on their pull requests, whatever their labels say. A question on a brief holds a task and a pull request under it. Other pieces of work go on.
- **A founder sees it once.** The page lists it under "Waiting on you". The company panel lists it under "Your decisions", with the question's words and the items it holds, and marks the brief with `!`. The held tasks and pull requests show "Held until you answer the question on" and the item's number.
- **A founder answers with `/answer`.** The comment goes on the item that carries the question, and the rest of it is the answer. The label comes off and the roles are started from the labels as they stand. `/answer` on another item of the same work gets a reply that says where the question is.
- **A mention still works.** A founder can ask a role about held work by mentioning it, as under [Mentions](#mentions). That starts the one run that answers.
- **Linear isn't covered.** A capture or a card in Linear can't carry a question yet.

`founder_question` in `routes.json` names the label and the words the comment starts and ends with.

## Captures and cards in Linear

The tool reads Linear every 30 seconds, with Product Agent's key, for two things: captures a founder tagged `agent-intake`, which start the product owner's triage, and cards labelled `agent-shape`, each of which starts a feature owner on "Shape a brief". [The roles' Linear tool](../linear/README.md) describes the flow. A card is treated like a task from a repo named after its Linear team, so the same table and the same sessions apply, and no repo is fetched for it. Without that key on the machine, the tool leaves Linear alone.

### Rejections in Linear

A capture or card that carries `agent-rejection-proposed` in Linear starts nobody and shows under "Your decisions" in the company panel, with the reason. The panel's Reject and Keep buttons leave a file in `decisions/` under the state folder, which the tool carries out with Product Agent's key on its next look. Rejecting cancels the issue in Linear. If Linear made the card from a GitHub issue, rejecting closes that issue as not planned instead, and Linear follows. Keeping takes the label off. A card that only copies its GitHub issue's proposal isn't listed twice.

## Mentions

`mention_routes` in `routes.json` lists the comments that start a run. Today there is one.

| A comment that mentions | On an issue with | Starts |
| --- | --- | --- |
| `@hq-agent` | `agent-brief`, at any stage | Feature owner: Answer a question |
| `@hq-agent` or `@hq-dev-agent` | `agent-plan-ready`, which every task carries | Planner: Answer a question |
| `@hq-dev-agent` | A pull request with `agent-pr-ready` | Builder: Answer a question |
| `@hq-agent` | A pull request with `agent-pr-ready` | Build reviewer: Answer a question |

- The run gets a link to the task and to each comment it hasn't answered. It gets none of their text.
- A comment counts as answered once a run that was given it ends well. Until then it comes before the label's own step on that task.
- The agents' own comments and comments by GitHub apps never count, so an agent can't start itself. Anyone else who can comment can ask: the repos are private.
- Comments older than 14 days are not looked at.

## Routines that aren't tied to one task

`timed_routes` in `routes.json` lists routines the tool starts without a task's label.

| Routine | Starts when | Limits |
| --- | --- | --- |
| Product owner: Triage captures | A founder has tagged captures in Linear with `agent-intake`, and the tagged set has changed since it last ran | At most every 5 minutes |
| Product owner: Clear the next | A brief is queued, and the queue, the proposed tasks or the work in flight have changed since it last ran | At most every 10 minutes. At least once a day while anything is queued |

`waiting` lists it as `@clear-the-next`. A run of it gets no task link. Its own label changes don't start it again.

The queue is the open issues with both `agent-brief` and `agent-task`. Issues with `agent-task` alone are older than this flow and are ignored.

## Repos that work on a branch

`work_from` in `routes.json` names the branch a repo's work happens on when it isn't the default one. A run there gets a copy on that branch and is told to open its pull requests into it. No repo is set to one to start with.

## The limits

| Limit | Value | What it does |
| --- | --- | --- |
| Runs at once | 3 | More than that wait, shown as `queued` |
| Tries for a step | 2 | If the same step runs twice in a row on a task and its labels haven't changed, the step is `stuck` and goes under "Needs attention". A task that comes back for another round, such as a revised brief, starts fresh |
| A long run | 90 minutes | Marked on the page. Nothing is stopped |
| The lead's own run | 10 minutes | Stopped if it runs longer |

## What a run gets

A folder of its own under `~/.agent-hq/runs/`, holding `log.txt` with everything the agent printed. The work itself happens in the session's folder under `~/.agent-hq/sessions/`, which holds a link to this repo and the session's copy of the product repo. No sign-in is written into that folder: the token reaches the agent's program through its environment only, and the page hides any token that turns up in a run's output. The first prompt of a session is the one in the role's `start.md`, with a link to the task and none of its text. Later ones are the short prompt in `routes.json`.

The record of runs is `~/.agent-hq/runs.json`. Nothing is written to GitHub or to this repo.

## Before the first real run

- **Check Claude is on your plan, not the API.** Run `/status` inside `claude`. An OAuth token or a claude.ai account means the plan. An API key means pay-per-use. A long-lived token from `claude setup-token`, set as `CLAUDE_CODE_OAUTH_TOKEN`, is a plan sign-in made for unattended use; with it, Claude's opening screen reads "Claude API" because the token can't name the plan. An API key in the environment is taken out of every run, so a key left in a shell can't switch a run to API billing.

- **Claude trusts the runs' folder once, and `tools/setup` settles it.** Claude asks whether to trust any folder it hasn't seen, and every run gets a new one. Trust carries down from a folder to its subfolders, so one yes for `~/.agent-hq` covers every run. `tools/setup` checks whether a new run folder starts ready. If Claude asks, it offers to answer for you: it opens Claude once in `~/.agent-hq` through herdr-core, chooses "Yes, I trust this folder", and checks again. It only ever answers that one question, and if the answer doesn't take it tells you to do it by hand.
- **Google's agent is trusted folder by folder, and the tool does it.** `agy` doesn't carry trust down from a parent. It keeps its trusted folders in a list called `trustedWorkspaces` in `~/.gemini/antigravity-cli/settings.json`. Before an `agy` run starts, the tool adds that run's folder to the list, and it takes it out again when the run is cleaned up. It changes nothing else in that file, and leaves the file alone if it can't read it. `try-herdr agy` does the same with its test folder, so it shows whether this works.

- **Who the runs act as.** Without the account files above, every run uses whatever sign-ins the machine's user has. Under a founder's own login, each agent would hold that founder's full access to GitHub.
- **How much a run may do without asking.** That is set by the command lines in `routes.json`. Claude runs use `--permission-mode auto`.
- **`agy` runs without asking.** Its command line in `routes.json` carries `--dangerously-skip-permissions`, which approves every command and file change it wants to make. A founder chose this, so that the planner and the builder don't stop at each command. It means a run on `agy` can do anything the machine's user can do, so the machine should hold as little as possible beyond the agent accounts' sign-ins. That is the case for moving to a machine of its own. To go back to being asked, take the flag out of both `agy` lines.
- **No cloud access.** The access service isn't built, so a role that needs cloud access can't get a token yet.

## Not done yet

- Each role as its own user on the machine, so no run can read another account's file. That belongs with the machine of its own.
- Starting the lead when the machine starts, so a restart doesn't stop the work.
- The other routines that no label starts, such as ordering the queue.
- Commands for anything else a founder might steer, such as stopping a run.
- Buttons in the company panel for a question's options. Today the panel shows the question and opens it in GitHub.
- A question for a founder on a capture or a card in Linear.
- Stopping a run that hangs.
