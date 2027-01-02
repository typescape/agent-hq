# agent-hq

How a company run by AI agents works. The goal is a business that sustains itself, with Claude and Gemini filling its roles and the founders stepping in less over time. It doesn't start that way.

It started as the headquarters repo of one small company, with its company, product and account names replaced by placeholders. This repo holds the company's definitions and the tools that power it: the goal, each role's job, how work flows between them, and the services roles rely on. What accumulates as roles work, such as diary entries and lessons, lives outside it.

## How it works

- **Work lives on GitHub.** A brief, each task and each eval under it, and each pull request is a GitHub issue or pull request in one of the product repos in [`tools/repo-setup/repos.txt`](tools/repo-setup/repos.txt). The names there, product-api, product-web and product-app, are placeholders for your own.
- **Labels say where each item stands.** Every label starts with `agent-`, and each one means one stage. [`tools/repo-setup/labels.tsv`](tools/repo-setup/labels.tsv) lists them.
- **The lead's tool moves the work.** [`tools/lead/lead.py up`](tools/lead/README.md) runs on one machine. Every few seconds it reads the labels in each repo, and when an item is waiting for a role, it starts that role's routine. [`tools/lead/routes.json`](tools/lead/routes.json) says which labels start which routine.
- **Roles run on the founders' own subscriptions.** Claude roles run in Claude Code and Gemini roles in Google's agent, `agy`, each signed in as one of two GitHub accounts, named here `hq-agent` and `hq-dev-agent`. No model API is billed.
- **A role does its routine and changes a label.** Changing the label is what starts the next role. A role never starts another role directly.
- **Founders steer by commenting.** A comment that starts with a slash command, such as `/approve`, changes a label. Founders also merge by hand.
- **Linear follows along.** Founders tag rough captures in Linear. Cards there move to the status their GitHub labels say.
- **The founders watch it in Herdr.** Each piece of work has a space in the Herdr app, with a tab for each role's session, and the company panel lists what waits on a founder.

## The workflow

Each box is a state, named with the label that marks it. Each arrow is a role's routine, the lead's tool acting by itself, or a founder. The tables below the diagram give the detail.

```mermaid
flowchart TD
  classDef founder fill:#ffffff,stroke:#111111,stroke-width:3px,color:#111111
  classDef done fill:#e6f4ea,stroke:#1e7b34,color:#111111
  classDef hold fill:#fdecea,stroke:#b3261e,color:#111111

  subgraph LINEAR["Linear"]
    CAP["Capture<br/>tagged agent-intake"]
    CARD["Card to shape<br/>agent-shape"]
    SHIPPED["Card: Shipped"]
  end

  subgraph BRIEF["Brief, an issue in a product repo"]
    REVIEW["Brief in review<br/>agent-brief"]
    BACK["Brief sent back<br/>agent-brief-changes-requested"]
    QUEUED["Queued<br/>agent-task"]
    UPNEXT["Proposed<br/>agent-task-up-next"]
    APPROVED["Approved<br/>agent-task-approved"]
    PLANNING["Being planned<br/>agent-planning"]
    ACCEPT["Every task shipped:<br/>feature owner checks it"]
    ACCEPTED["Accepted<br/>agent-brief-accepted"]
    BCLOSED["Brief closed"]
  end

  subgraph TASK["Task, an issue under the brief, one per pull request"]
    PLANREV["Plan in review<br/>agent-plan-ready"]
    PLANBACK["Plan sent back<br/>agent-plan-changes-requested"]
    BUILD["Ready to build<br/>agent-build-ready"]
    TCLOSED["Task closed"]
  end

  subgraph EVAL["Eval, an issue under the brief, one per group of pull requests"]
    EREV["Eval in review<br/>agent-eval, agent-plan-ready"]
    EBACK["Eval sent back<br/>agent-plan-changes-requested"]
    ELOCK["Eval locked<br/>agent-build-ready"]
    ECLOSED["Eval closed"]
  end

  subgraph PR["Pull request, saying Closes and its task"]
    CREV["Code review, Claude seat<br/>agent-pr-ready"]
    GREV["Code review, Gemini seat<br/>agent-pr-signed-off-claude"]
    BOTH["Both seats signed<br/>agent-pr-signed-off-gemini"]
    SIGNED["Signed off<br/>agent-pr-signed-off"]
    EVALD["Eval done<br/>agent-pr-eval-passed or -skipped"]
    PRAPPR["Approved<br/>agent-pr-approved"]
    FIX["Being fixed<br/>agent-pr-changes-requested"]
  end

  CAP -- "product owner: Triage captures" --> CARD
  CARD -- "feature owner: Shape a brief" --> REVIEW
  REVIEW -- "product owner: Review a brief, sends it back" --> BACK
  BACK -- "feature owner: Revise a brief" --> REVIEW
  REVIEW -- "product owner: Review a brief, queues it" --> QUEUED
  QUEUED -- "product owner: Clear the next" --> UPNEXT
  UPNEXT -- "founder: /approve" --> APPROVED
  APPROVED -- "planner: Plan, opens or adopts each task" --> PLANNING
  PLANNING -- "planner: planned.py, every task is open" --> PLANREV
  PLANNING -- "planner: Plan, opens each eval" --> EREV

  EREV -- "plan reviewer: Plan review, sends it back" --> EBACK
  EBACK -- "planner: Revise the plan" --> EREV
  EREV -- "plan reviewer: Plan review, locks it" --> ELOCK
  ELOCK -- "lead's tool: every pull request it covers merged" --> ECLOSED

  PLANREV -- "plan reviewer: Plan review, sends it back" --> PLANBACK
  PLANBACK -- "planner: Revise the plan" --> PLANREV
  PLANREV -- "plan reviewer: Plan review, locks it" --> BUILD
  BUILD -- "builder: Build" --> CREV
  BUILD -- "builder: handback.py, a contract is wrong" --> PLANBACK

  CREV -- "build reviewer, Claude: signs" --> GREV
  GREV -- "build reviewer, Gemini: signs" --> BOTH
  BOTH -- "builder: Resolve threads, if any is open" --> BOTH
  BOTH -- "lead's tool: checks passed, no thread open" --> SIGNED
  SIGNED -- "evaluator: Evaluate, on staging, once its eval is locked and the group is signed off" --> EVALD
  EVALD -- "founder: /approve" --> PRAPPR
  PRAPPR -- "founder: merges" --> TCLOSED

  CREV -- "changes" --> FIX
  GREV -- "changes" --> FIX
  BOTH -- "a check failed" --> FIX
  SIGNED -- "founder: /changes" --> FIX
  EVALD -- "eval failed" --> FIX
  PRAPPR -- "founder: /changes" --> FIX
  FIX -- "builder: Fix, both seats review again" --> CREV

  TCLOSED -- "lead's tool: every task and eval of the brief closed" --> ACCEPT
  ECLOSED --> ACCEPT
  ACCEPT -- "feature owner: Accept, every criterion met" --> ACCEPTED
  ACCEPT -- "something is missing: asks a founder" --> PLANNING
  ACCEPTED -- "lead's tool: closes the brief" --> BCLOSED
  BCLOSED -- "Linear mirror" --> SHIPPED

  class UPNEXT,EVALD,PRAPPR founder
  class BACK,PLANBACK,EBACK,FIX hold
  class SHIPPED,BCLOSED,TCLOSED,ECLOSED done
```

White boxes wait for a founder. Red boxes are a send-back. Green boxes are done. A pull request whose task no eval issue names, such as one of a brief planned before eval issues existed, goes from "Signed off" to "Eval done" by the builder's "Final eval" instead, as before. Two holds cut across every lane and aren't drawn:

- **A question for a founder.** Any role can ask with [`tools/ask/founder.py`](tools/ask/founder.py), which adds `agent-needs-human-input`. Nothing starts on any part of that piece of work until a founder comments `/answer`.
- **A proposed rejection.** A role that thinks an item shouldn't be done adds `agent-rejection-proposed` with its reason. A founder comments `/reject`, which closes it as not planned, or `/keep`.

### What starts each routine

| When an item has | The lead starts | Which then sets |
| --- | --- | --- |
| A Linear capture tagged `agent-intake` | Product owner: Triage captures | A Linear card with `agent-shape` |
| A Linear card with `agent-shape` | Feature owner: Shape a brief | A GitHub issue with `agent-brief` |
| `agent-brief`, not yet queued or sent back | Product owner: Review a brief | `agent-task`, `agent-brief-changes-requested` or `agent-rejection-proposed` |
| `agent-brief` and `agent-brief-changes-requested` | Feature owner: Revise a brief | Removes `agent-brief-changes-requested` |
| A queued brief at the front of the order, with a free lane | Product owner: Clear the next | `agent-task-up-next` |
| `agent-task-approved`, and no task with a plan under it, or `agent-planning` still on | Planner: Plan | `agent-planning` on the brief, then a task with `agent-plan-ready` for each pull request and an eval issue with `agent-eval` and `agent-plan-ready` for each group, then removes `agent-planning` |
| A task or an eval issue with `agent-plan-ready` | Plan reviewer: Plan review, the evals with the tasks | `agent-build-ready`, which locks it, or `agent-plan-changes-requested` |
| A task or an eval issue with `agent-plan-changes-requested` | Planner: Revise the plan | Removes `agent-plan-changes-requested` |
| A task with `agent-build-ready` and no open pull request, and not an eval issue | Builder: Build | A pull request with `agent-pr-ready` that says `Closes` and the task |
| A pull request with `agent-pr-ready` | Build reviewer, Claude: Code review | `agent-pr-signed-off-claude` or `agent-pr-changes-requested` |
| A pull request with Claude's sign-off | Build reviewer, Gemini: Code review | `agent-pr-signed-off-gemini` or `agent-pr-changes-requested` |
| Both sign-offs and an open review thread | Builder: Resolve threads | Answers and resolves the threads |
| A locked eval issue whose every pull request has `agent-pr-signed-off`, and whose "Runs after" tasks have merged | Evaluator: Evaluate | A results comment on the eval issue, its verdict line, and `agent-pr-eval-passed`, `agent-pr-eval-skipped` or `agent-pr-changes-requested` on each pull request |
| `agent-pr-signed-off`, on a pull request whose task no eval issue names | Builder: Final eval, the old flow | `agent-pr-eval-passed`, `agent-pr-eval-skipped` or `agent-pr-changes-requested` |
| `agent-pr-changes-requested` | Builder: Fix | Removes `agent-pr-changes-requested` |
| A brief whose every task has shipped | Feature owner: Accept | `agent-brief-accepted`, or a question for a founder |
| A comment that mentions `@hq-agent` or `@hq-dev-agent` | The role that the item's labels name: Answer a question | A reply |

### What the lead's tool does by itself

- **Sets `agent-pr-signed-off`** once both seats have signed, the checks on the latest commit have passed and no review thread is open. A failed check sends the pull request back with `agent-pr-changes-requested`, once per commit.
- **Clears every sign-off** when a pull request is sent back, so both seats review again after the fix.
- **Holds code review** on a pull request that doesn't say `Closes` and its task, and sends it back once to have the line added.
- **Holds an eval** until every pull request of its group is signed off, and until the tasks it runs after have merged. The eval issue names the group, as [`tools/eval/show.py`](tools/eval/show.py) prints it. In the old flow, a task's group and order are a section of its body, set with [`tools/task/order.py`](tools/task/order.py).
- **Keeps a group's result together.** When a pull request of an eval loses its result, for a new commit or a fix, the others lose theirs, and the eval runs again. An approved one keeps its approval, and the panel says its eval no longer covers its partner.
- **Runs one eval at a time**, the evaluator's and the builder's old ones alike, because they share staging.
- **Closes an eval issue** once every pull request it covers has merged.
- **Closes a task** after its pull request merges, if the merge didn't.
- **Starts the feature owner's Accept** once every task of a brief has shipped, and **closes the brief** once it carries `agent-brief-accepted`. A brief with a task closed as not planned or by hand, an issue the planner left out, or a brief a person reopened, is left open for a person and listed under "Waiting on you".
- **Ends the sessions of a closed brief**, and their space in Herdr.
- **Moves each Linear card** to the status its labels say.

### Where it waits for a founder

| Founder | On | Does |
| --- | --- | --- |
| `/approve` | A brief with `agent-task-up-next` | Clears it to be planned |
| `/approve`, or GitHub's Approve | A pull request after its eval, once the eval issue is read | Sets `agent-pr-approved` |
| Merges | An approved pull request | By hand, for now |
| `/answer` | Anything with `agent-needs-human-input` | Answers a role's question, and the work goes on |
| `/reject` or `/keep` | Anything with `agent-rejection-proposed` | Closes it as not planned, or keeps it |
| `/changes`, or GitHub's Request changes | A task with a plan, an eval issue, or a pull request | Sends it back. On an approved pull request, the approval comes off |
| `/retry` | A stuck step | Lets it run again |

A mistyped command gets a reply naming the command it's close to.

### Rules that hold across every lane

- **One session for each role on each piece of work.** A brief, its tasks and its pull requests share each role's session, so a role remembers the earlier steps.
- **Two tries for a step.** A step that ends twice with the same labels is stuck, and waits for its labels to change, for `/retry` or for `/answer`.
- **Three runs at once.** More wait in order.
- **Three review rounds.** A plan review or a code review that still has findings after its third round asks a founder.
- **A pull request is evaluated on the real product, by a role that didn't write it.** The evaluator stages its group on staging, runs each case of its eval in the company's own test account on the product, and posts the results on the eval issue, case by case, with the recordings. A pull request with no staging gets `agent-pr-eval-skipped` with the reason.

[The build workflow](domains/dev/workflows/build.md), [the brief workflow](domains/product/workflows/brief.md) and [the lead's README](tools/lead/README.md) have every rule in full.

## Layout

| Path | Holds |
| --- | --- |
| `company/` | The centre goal, the chart of areas, the glossary, the principles, the shared skills, and the lead and the program manager under `roles/` |
| `domains/` | One folder per domain. Each holds its goal and actions, a `roles/` folder and a `workflows/` folder |
| `AGENTS.md` | Rules every role follows. `CLAUDE.md` imports it. |
| `tools/` | The tools that power the company: the lead's tool, setup, the task, question and evidence tools, and the services that aren't built yet. [`tools/README.md`](tools/README.md) lists them all. |

A domain is made up of roles and workflows. Each role has one responsibility: its job fits in one sentence, and it owns one outcome. Each has a folder under `roles/` with two files. `job.md` says what the role owns, its routines, what it may decide and its access. `start.md` holds the setup and the prompt for its entries on the vendor.

A workflow describes how several roles' routines connect. It lives in the domain whose goal its outcome serves.

A skill is a written procedure a routine picks up. It lives in a `skills/` folder beside the role that owns it, or with the domain or the company when more than one role uses it. [`company/skills/README.md`](company/skills/README.md) lists every skill.

Some skills are copied from other authors with their wording kept. Each one ends with its source and what was changed, and [`THIRD-PARTY-LICENSES.md`](THIRD-PARTY-LICENSES.md) holds the licences.

## Roles

| Domain | Role | Runs on | In one line |
| --- | --- | --- | --- |
| Company | [Lead](company/roles/lead/job.md) | The lead's tool | Keeps work moving: its tool starts the right role on every task that is waiting for one, and it looks into the work that gets stuck |
| Company | [Program manager](company/roles/program-manager/job.md) | Not started yet | Holds the centre goal and reads across every domain |
| Product | [Feature owner](domains/product/roles/feature-owner/job.md) | Claude | Writes the brief for a feature, defines its scope and checks what ships against it |
| Product | [Product owner](domains/product/roles/product-owner/job.md) | Claude | Orders the briefs and clears the next ones to be built |
| Dev | [Planner](domains/dev/roles/planner/job.md) | Gemini | Turns a cleared brief into a plan a builder can build from |
| Dev | [Plan reviewer](domains/dev/roles/plan-reviewer/job.md) | Claude | Checks the plan before anything is built |
| Dev | [Builder](domains/dev/roles/builder/job.md) | Gemini | Builds what a reviewed plan describes and carries it to merged |
| Dev | [Build reviewer](domains/dev/roles/build-reviewer/job.md) | Claude and Gemini | Checks the pull requests against the plan and on their merits. Two seats, one on each, and both sign off |
| Dev | [Evaluator](domains/dev/roles/evaluator/job.md) | Claude | Runs each eval on staging and posts its results, case by case |
| Dev | [DevOps](domains/dev/roles/devops/job.md) | Not started yet | Provisions and maintains the platform |
| Dev | [On-call](domains/dev/roles/on-call/job.md) | Not started yet | Diagnoses alerts, failed runs and surprising results |

"Not started yet" means the job is written and the lead's tool doesn't start the role.

## Workflows

| Workflow | Owner | In one line |
| --- | --- | --- |
| [Brief](domains/product/workflows/brief.md) | Product | An idea or a reported problem becomes a brief that is cleared to be built |
| [Build](domains/dev/workflows/build.md) | Dev | A cleared brief becomes shipped work |
| [Incident](domains/dev/workflows/incident.md) | Dev | An alert, a failed run or a surprising result becomes a diagnosis and a fix |

## Running it

On a machine with this repo, `tools/setup` installs what's missing and saves each account's sign-ins, and `tools/lead/lead.py up` starts the company. After pulling a change to this repo, restart the lead so it reads the new rules. [`tools/README.md`](tools/README.md) has the detail.

## What lives outside the repo

A plan and its contracts are the body of a task, which is a GitHub issue in the product repo, under its brief. An eval and its results are an eval issue and its comments, under the brief too. Pictures from reviews and evals are kept in the evidence repo. The lead's record of runs and each role's sessions are under `~/.agent-hq` on the lead's machine.

Diary entries, lessons, work logs and the program manager's digests will live in a store with a searchable copy. That store isn't built yet. See [`AGENTS.md`](AGENTS.md) for what roles do until it is.

## Changing anything here

Every file in this repo shapes what roles do. Every change goes through a pull request that a founder reviews before it merges, and nobody pushes to `main` or merges their own. `.github/CODEOWNERS` names a reviewer for all of it. CODEOWNERS does nothing on its own: protect `main` with "Require review from Code Owners", and keep the Claude and Antigravity GitHub apps off the bypass list.

## Making it yours

The names in this repo are placeholders. Replace them before you run anything.

| Placeholder | Where it is set | What it stands for |
| --- | --- | --- |
| `your-org/product-api`, `your-org/product-web`, `your-org/product-app` | [`tools/repo-setup/repos.txt`](tools/repo-setup/repos.txt), and examples in the docs and tests | The product repos roles work in |
| `hq-agent`, `hq-dev-agent` | [`tools/lead/routes.json`](tools/lead/routes.json) and [`tools/setup`](tools/setup) | The two GitHub accounts the roles act as |
| `your-org/agent-hq-evidence` | [`tools/evidence/evidence.json`](tools/evidence/evidence.json) | The repo that keeps review and final eval pictures |
| `founder-one`, `founder-two` | [`tools/linear-mirror/mirror.json`](tools/linear-mirror/mirror.json) | The founders' Linear usernames |
| `@your-org/founders` | [`.github/CODEOWNERS`](.github/CODEOWNERS) | Who reviews every change here |

- **Keep the product repos private.** The lead's tool obeys a slash command from anyone who isn't one of the two agent accounts or an app. On a public repo, anyone could approve a pull request.
- **The final eval needs your staging.** [The final eval skill](domains/dev/roles/evaluator/skills/final-eval/SKILL.md) stages pull requests on a `staging` branch and reads state the way each repo's verification skill says. Write those for your product first.

## Licence

MIT, in [`LICENSE`](LICENSE). The skills copied from other authors keep their own licences, which [`THIRD-PARTY-LICENSES.md`](THIRD-PARTY-LICENSES.md) holds.
