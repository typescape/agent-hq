# Build

How a cleared brief becomes shipped work. It picks up where [the brief workflow](../../product/workflows/brief.md) ends.

There are three stages. Each is a maker followed by a gate.

| Stage | Maker | Gate | What passes between them |
| --- | --- | --- | --- |
| Plan | Planner | Plan reviewer | Tasks, each an issue whose body is the plan, and evals, each an issue that says how a group of pull requests is evaluated |
| Build | Builder | Build reviewer | Pull requests |
| Eval | Evaluator | Founder | The eval issue's results, case by case, and a label on each pull request |

## Steps

| Step | Who | What happens |
| --- | --- | --- |
| 1 | Planner | Starts from the brief, gathers context, builds the plan, and settles open questions with prototypes. Gives each pull request the work needs a task, with that part of the plan as its body: a new issue, or an issue a founder already put under the brief. The task is a sub-issue of the brief and carries `agent-plan-ready`. Then writes an eval issue for each group of pull requests evaluated together, with its cases and regression checks. It is a sub-issue of the brief too, and carries `agent-eval` and `agent-plan-ready`. |
| 2 | Plan reviewer | Attacks the plan by running its prototypes and contracts, and reviews each eval with the plans it covers. Posts findings on the task or the eval issue and sets `agent-plan-changes-requested`, or sets `agent-build-ready`, which locks it. |
| 3 | Planner | Revises the plan in the task's body, or the eval with `tools/eval/open.py --revise`, answers each finding, and removes `agent-plan-changes-requested`. Steps 2 and 3 repeat until no findings are left. |
| 4 | Builder | Builds each build-ready task on a feature branch, using workers, and reads its eval's cases as the target. Opens a pull request that closes the task and shows evidence that the change works, labelled `agent-pr-ready`. |
| 5 | Build reviewers | Two review, one after the other: the one on Claude, then the one on Gemini. Each reviews the code against the contracts and on its own merits, runs the app, exercises the UI and takes its own pictures. A failed check on the commit under review is a blocking finding. Each sets `agent-pr-changes-requested`, or posts its sign-off and sets its own sign-off label. An acceptance criterion that needs live models or real data doesn't hold a sign-off: the reviewer lists it under "For the final eval". |
| 6 | Builder | Fixes what a review named. Replies in each review thread and resolves the ones it fixed. Steps 5 and 6 repeat until both build reviewers have signed off the same commit, its checks have passed and no review thread is left open. The lead's tool reads the checks: it waits while they run, and sends the pull request back to the builder, naming the failed checks, when one failed. |
| 7 | Evaluator | Once every pull request of an eval is signed off and the tasks it runs after have merged, runs the eval: puts the group on staging, runs each case and regression check on the real product, and records each. Posts one results comment on the eval issue, case by case, and moves the eval's verdict line to it. Sets `agent-pr-eval-passed` on each pull request, or `agent-pr-eval-skipped` when something wasn't proven. A failed eval sets `agent-pr-changes-requested` on the pull request at fault and takes any result off the others of its group, and steps 5 to 7 repeat. The group is then evaluated together again. |
| 8 | Founder | Reads the eval issue, then approves each pull request, with GitHub's own Approve or by commenting `/approve`. Either sets `agent-pr-approved`. Requesting changes in GitHub, or `/changes`, sends it back to the builder, an approved one too: the approval comes off with the sign-offs. |
| 9 | Founder | Merges the approved pull request. For now a founder does this by hand. The lead's tool then closes the task if the merge didn't. |
| 10 | Feature owner, then the lead's tool | Once every task under the brief has shipped, the lead starts the feature owner's "Accept". It checks what shipped against the brief's acceptance criteria, from the pull requests and their evals, and sets `agent-brief-accepted` or asks a founder. The lead closes an accepted brief, with a comment that names the merged pull requests. [Its README](../../../tools/lead/README.md#when-every-task-has-shipped) has the conditions. |

## Labels

A label change is what starts the next run. [The lead's tool](../../../tools/lead/README.md) sees it within seconds and starts the role. No other role waits or watches.

| Label | On | Set by | Starts |
| --- | --- | --- | --- |
| `agent-brief` | A brief | Feature owner | The product owner's review |
| `agent-brief-changes-requested` | A brief | Product owner | The feature owner's revision |
| `agent-task` | A brief | Product owner | Nothing. The brief is accepted and takes its place in the queue |
| `agent-task-up-next` | A brief | Product owner | Nothing. It tells a founder the brief is ready to approve |
| `agent-task-approved` | A brief | A founder | The planner's plan |
| `agent-planning` | A brief | `tools/task/open.py`, before it opens a task. `tools/task/planned.py` takes it off | The planner's plan again, while it is on. The brief isn't closed while it is on |
| `agent-plan-ready` | A task, or an eval issue | Planner, when it opens or adopts the task, or opens the eval issue | The plan reviewer's plan review |
| `agent-plan-changes-requested` | A task, or an eval issue | Plan reviewer, a founder with `/changes`, or the builder with `tools/task/handback.py` | The planner's revision |
| `agent-build-ready` | A task, or an eval issue | Plan reviewer | On a task, the builder's build. On an eval issue, nothing by itself: it locks the eval, and the evaluator waits for its pull requests |
| `agent-eval` | An eval issue | `tools/eval/open.py` | Nothing. It says the issue is an eval, so the builder never builds it |
| `agent-pr-ready` | A pull request | Builder | The build reviewer's code review |
| `agent-pr-changes-requested` | A pull request | Build reviewer, a founder with `/changes`, the builder when it hands its task back, or the lead's tool when both seats signed and a check failed, or when the description names no task | The builder's fix round |
| `agent-pr-signed-off-claude`, `agent-pr-signed-off-gemini` | A pull request | The build reviewer in that seat | The first starts the second seat's review |
| `agent-pr-signed-off` | A pull request | The lead's tool, once both seats have signed, every check on the latest commit has passed and no review thread is open | The evaluator's eval, once every pull request of the eval has it. The builder's final eval for a pull request no eval issue covers |
| `agent-pr-eval-passed`, `agent-pr-eval-skipped` | A pull request | Evaluator, with `tools/eval/verdict.py`. The builder, in the old flow | Nothing. Either tells a founder the pull request is ready to approve |
| `agent-pr-approved` | A pull request | A founder | Nothing. A founder merges it |
| `agent-brief-accepted` | A brief | Feature owner, after its check of what shipped | The lead's tool closes the brief |
| `agent-needs-human-input` | A brief, a task or a pull request | Any role, with `tools/ask/founder.py` | Nothing. It holds the whole piece of work until a founder comments `/answer` |

Labels add up. A brief that is up next still carries `agent-brief` and `agent-task`, and the latest one says where it stands. A task starts at `agent-plan-ready` and never carries the brief's labels.

The lead reads the labels as they stand, so a label that no longer holds has to come off. The feature owner removes `agent-brief-changes-requested` when it posts the revised brief. The planner removes `agent-plan-changes-requested` when it posts the revised plan. The builder removes `agent-pr-changes-requested` and every sign-off label when it pushes a fix. The lead's tool also takes every sign-off label off a pull request that is sent back, so both build reviewers look again after the fix.

The labels are defined once, in [`tools/repo-setup/labels.tsv`](../../../tools/repo-setup/labels.tsv), and applied to each repo by the setup script beside it.

## The brief and its tasks

A brief and its plan are separate issues. The brief says what is wanted and why. A task says how one pull request's worth of it will be built: its body is the plan.

- **The planner opens the tasks.** One for each pull request the work needs, in the repo that pull request will be in. A small change gets one task. Work that spans repos or phases gets several.
- **A task is a sub-issue of its brief.** That link is how anyone gets from the plan back to the brief. A task's body opens with a link to its brief.
- **The planner opens a task with a tool**, which sets all of that: `python3 agent-hq/tools/task/open.py --brief BRIEF_URL --repo OWNER/REPO --title TITLE --plan FILE`.
- **The evals say how the pull requests are evaluated.** Each eval issue names its group, the tasks whose pull requests go on staging together, and the tasks that have to merge first. [The eval issue](#the-eval-issue) below has the rest.
- **Briefs planned before eval issues existed** say it in each task instead: a section of the task's body headed "Final eval order", which `tools/task/open.py --evaluated-with` and `--merges-after` write and `tools/task/order.py` changes. The lead's tool holds each of their final evals by it, as [its README](../../../tools/lead/README.md#the-final-eval-order) says, and the builder runs them.
- **A brief may already have issues under it.** A founder often writes a brief with one issue for each repo. That holds nothing back, and nobody unlinks them. The planner adopts each one that is one pull request's worth of the work, with `--adopt ISSUE_URL` in place of `--repo` and `--title`. The issue becomes the task. Its own text is kept in a comment on it, and the plan becomes its body.
- **A plan label is what makes a sub-issue a task.** The lead's tool counts a brief as planned once an issue under it carries `agent-plan-ready`, `agent-plan-changes-requested` or `agent-build-ready`, open or closed, and the brief doesn't carry `agent-planning`. Until then the planner is started on it.
- **The planner says when every task is open.** `open.py` labels the brief `agent-planning` before it writes a task, and the planner's last step, `tools/task/planned.py`, takes it off. A planner that stops half way leaves the label on, so the lead starts it again to open the rest.
- **An issue the planner leaves out stays as it is**, under the brief, open and without a label. The planner names it in one comment on the brief. Nobody builds it, and the brief stays open for a person while it is there. The company panel lists that brief under the founders' decisions.
- **The plan is the task's body, not a comment.** A revision edits the body, so the body is always the current plan. Findings, answers and questions about the plan are comments on the task.
- **Questions go where the document is.** A question about the brief goes on the brief, and the feature owner answers. A question about the plan goes on the task, and the planner answers. On a pull request, a mention of `@hq-dev-agent` reaches the builder and a mention of `@hq-agent` reaches the build reviewer.

## The lock

`agent-build-ready` means the plan has been reviewed and its contracts are locked. On an eval issue it means its cases are locked.

Editing a task after that removes the label, and the task goes back to the plan reviewer. So does revising a locked eval issue: `tools/eval/open.py --revise` takes the label off itself. That happens when a plan is reopened mid-build, by the builder's hand-back or a founder's `/changes`, and the revised plan changes what its eval must show. The evaluator's `verdict.py` writes only the eval's verdict line and run history, and leaves the lock on. A sign-off on a pull request works the same way: it covers one commit, and new commits need a new one. The builder removes every sign-off label when it pushes. The label is the signal, and the verdict on the pull request is the proof, because it names the commit.

Passing checks are a condition of the sign-off. A sign-off never stands on a commit whose checks failed or haven't finished.

- **A reviewer reads the checks** with `python3 agent-hq/tools/checks/read.py PULL_REQUEST_URL`. A failed check is a blocking finding, named in the review. A reviewer who can't read them says so in the review.
- **A reviewer doesn't wait for checks that are still running.** It signs off on what it checked. The lead's tool holds `agent-pr-signed-off` until they finish.
- **The lead's tool is the gate.** It sets `agent-pr-signed-off` only when both seats have signed and every check on the latest commit has passed. [Its README](../../../tools/lead/README.md) says what counts as passed and what happens otherwise.
- **A check that failed for a reason outside the change still holds the sign-off.** The builder re-runs it until it passes and says so on the pull request, or fixes it.

## Review threads

A review thread is one inline comment on the code and the replies under it. A reviewer's finding is posted as one. A sign-off means no review thread is left open, so each is resolved as the work goes, and never in bulk at the end.

`python3 agent-hq/tools/threads/threads.py` lists a pull request's threads, and replies in, resolves or reopens one. Its first lines say how.

| Who | What they do with a thread |
| --- | --- |
| Builder, in a fix round | Replies in every open thread. Where it fixed the finding, the reply says what changed and names the commit, and it resolves the thread. Where it didn't, the reply says why, and the thread stays open |
| Build reviewer, each round | Looks at every thread from earlier rounds before it signs off. A thread that was resolved and isn't fixed is reopened with a reply, and is a finding. A thread that is open and fixed, or whose answer it accepts, it resolves with a reply naming the commit it checked. An open thread it doesn't accept is a finding |
| A founder | Resolves their own thread, or replies in it |

- **A reviewer doesn't sign off while a reviewer's thread is open.** Both seats post as one account, so this covers the other seat's threads too.
- **A thread a person opened is answered before anyone resolves it.** The builder resolves it only when it made the change the thread asks for, after a reply that names the commit. When the builder answers a question or leaves the change out, it replies and leaves the thread open, and that person resolves it. A reviewer never resolves a person's thread.
- **A thread GitHub marks outdated still counts.** The code under it changed, which doesn't say the finding was fixed. It is resolved on purpose like any other.
- **The lead's tool is the gate.** When both seats have signed and a thread is still open, it holds `agent-pr-signed-off`. It starts the builder's "Resolve threads" routine with both sign-offs left on, so open threads alone don't cost a review round. A thread a person opened that already has an agent's answer waits for that person, and the panel lists it under their decisions. [Its README](../../../tools/lead/README.md) has the detail.

## Evidence

A pull request shows that its change works, so a founder can approve it by looking at it.

| | Builder | Build reviewer |
| --- | --- | --- |
| Why | To back its claim that the change works | To check that claim without trusting it |
| What | Pictures of each state the task names. For a change nobody can see, the output that proves it | Its own pictures, from a clean checkout at the commit it reviews |
| Where | The pull request's description, under "Evidence" | Its review, under "What I saw" |

- **The eval comes after both sign-offs.** The evaluator puts the group on staging, exercises the change on the real product, in the company's own test account, and posts each case's result with its pictures on the eval issue: the feature in use, or the failure and then the fix. The pull requests of a group are staged and evaluated together, so a change in one repo is exercised with the change in another repo it depends on. It covers what a person can see or do, and it checks the whole experience: the outcome, the steps around it, that everything the product tells the person matches what it did, and that nothing there got worse. A repo with no staging is skipped, with the reason. A founder can't approve until the eval has passed or been skipped with a reason.
- **A live test never waits on a founder.** A criterion that needs live models or real data is written by the planner as a case, so it can be run on staging, handed over by the reviewers, and run by the evaluator. If it can't be proven, the eval says so and a founder reads that when approving.
- **Staging is one place, used one eval at a time.** Each repo's staging branch deploys its staging. An eval builds that branch from the mainline and the pull requests, and puts it back to the mainline when it ends.
- **The reviewer looks at the builder's evidence last**, after it has its own. A difference between the two is a finding.
- **A picture shows the page a user sees, in the product that serves it.** A demo page is never evidence and is never used to check a change, by the builder or a reviewer.
- **A page that lives in another repo is seen in the final eval.** When the page that shows a change isn't in the repo under review, as with a change in product-app shown in product-web, the builder and the reviewers don't set that other repo up to look. They post no picture, say what they didn't see, and list it under "For the final eval", which exercises it on staging with both repos' changes together.
- **Pictures are kept in the evidence repo**, not in the pull request's branch, so no picture enters the code's history. [The evidence tools](../../../tools/evidence/README.md) store them and print the lines that show them inline.

## The eval issue

An eval issue holds the final eval of a group of pull requests: what is evaluated, its cases and its results. It is a sub-issue of the brief, like a task, in the repo of its first task, titled "Eval: " and the outcome. `tools/eval/open.py` writes it, so every eval has these sections in this order:

| Section | What it holds |
| --- | --- |
| Verdict | One line: the latest verdict, its date, and a link to that run's comment. "No run yet." until the first run |
| What is evaluated | The outcome in one sentence, in a person's words, and where it runs. A block the tool writes names the tasks and what the eval runs after |
| Cases | One each, C1 and on: a one-line name, the situation and why it matters, the steps, the pass criteria, the evidence needed, and whether it needs a before-and-after comparison |
| Regression checks | The experience around the change that must still work, R1 and on, each written like a case |
| Out of scope and risks | What the eval won't prove, and why |
| Run history | One line per run, newest first: its date, the commits, the verdict and a link to its comment |

- **The body holds the plan, never the results.** Each run posts one comment on the eval issue with every case under its id, in the eval's order: its result, its pictures, the mainline under "Before" and the staged change under "After" when the case asks for a comparison, and what the product told the person, word for word and marked right or wrong. GitHub's issue comments are one flat list with no replies, so a run is one comment and not one per case.
- **A run too long for one comment** is posted in numbered parts, each case whole in one part, and the verdict line links the first.
- **The verdict follows from the cases.**

| Cases and checks | Verdict | Each pull request gets |
| --- | --- | --- |
| Every one passed | Passed | `agent-pr-eval-passed`, or `agent-pr-eval-skipped` on one with no staging |
| Any one failed | Failed | `agent-pr-changes-requested` on the one at fault, and no result on the others |
| None failed, and at least one not proven | Not proven | `agent-pr-eval-skipped` |

- **Each pull request gets one short comment per run:** the verdict and a link to the run's comment.
- **A re-run posts a new comment.** The verdict line moves to it and the run history gains a line.
- **The group moves together.** A pull request of the group that loses its result, because a new commit took its sign-offs off, takes the result off the others too, and the eval runs again once every one is signed off. One a founder has approved keeps its labels, and the lead tells the founders once that its eval no longer covers its partner's current commit.
- **The lead closes the eval issue** once every pull request it covers has merged. A brief counts it as shipped when it is closed as completed.
- **Every task of the brief is in one eval.** A pull request whose brief has an eval issue that doesn't name its task waits until the planner adds it.
- **A pull request with no eval issue under its brief** is evaluated as before, by the builder, with the "Final eval order" sections. That is the old flow, for the briefs planned before eval issues existed, and it goes once none is open.

## Repos that work on a branch

A repo can do its work on a branch that isn't the default one. A run there starts from that branch and opens its pull requests into it. [`tools/lead/routes.json`](../../../tools/lead/routes.json) lists these repos under `work_from`, which is empty to start with.

GitHub only closes an issue by itself when a pull request merges into the default branch. So on these repos the lead's tool closes the task once the pull request is merged. A task left open would look as if it still needed building.

## The loops

Each loop gets three rounds. A round is one review with findings and the revision or fix that answers it. Three rounds without converging says something about the brief or the plan, and more rounds won't fix it.

- **The reviewer counts the rounds.** It counts its own earlier reviews with findings on the task or the pull request, and the other seat's on a pull request.
- **After the third, a founder decides.** The reviewer posts its findings and sets the label as in any round. Then it asks a founder with `tools/ask/founder.py` on the task or the pull request, as [the rules](../../../AGENTS.md) say under "A question for a founder". The question says what kept coming back and what each option leads to, such as another round with these findings, a change to the brief's scope, or taking the plan or the code as it stands.
- **The question holds the work.** It sets `agent-needs-human-input`, so the lead starts nobody on the brief, its tasks or their pull requests, and the company panel lists it for the founders.
- **The count starts again after the answer.** A founder answers with a comment that starts `/answer`, and the work goes on from its labels with that answer to read.

## Going back a stage

| What was found | Where it goes |
| --- | --- |
| The brief is unclear or its scope is wrong | The feature owner, as a question on the brief's issue |
| A locked contract is wrong | The planner. The builder runs `tools/task/handback.py`, and the task loses `agent-build-ready`. An open pull request for it goes back too and waits for the revised plan. |
| The build showed the plan was wrong | The task, where the planner and the plan reviewer read it |
| Only a founder can decide it, such as the scope of a brief a founder approved | A founder, asked with `tools/ask/founder.py` as [the rules](../../../AGENTS.md) say under "A question for a founder" |

## After a question

A founder answers a question with a comment that starts `/answer` on the issue or pull request that carries it. The label comes off, and the roles go on from the labels as they stand, reading the answer first. A founder who wants a different change makes it as well: a comment on the issue, an edit to the brief, or a label.

A founder's comment on the brief, a task or a pull request also lets a stuck step anywhere in that piece of work try again. A founder doesn't have to find the stuck item and comment `/retry` there. An edit to the brief with no comment doesn't do this.

## How much design a change gets

Most changes need little of step 1.

| The change | What it gets |
| --- | --- |
| A bug fix or a small, obvious change | A short plan in one task |
| It crosses a function boundary or moves ownership | The architect skill |
| An open question that running something could answer | A prototype, not a debate |
| A contested design that is expensive to reverse | The arena skill, then plan review |
| Work that spans several pull requests | One task per pull request, each with its part of the plan |

## Parallel work

Several features move through these steps at once. Each has its own brief, tasks, branch and pull requests.

- The product owner limits how many are in flight.
- The planner marks a task as blocked when its plan touches the same code as work already under way.
- Features that were built apart still merge into one `main`. Each sign-off has to cover the code as it stands after the others have landed.

## Other ways in

- **A bug.** On-call files it, the feature owner writes a short brief, and it moves in the bug lane.
- **A prototype pull request.** A founder builds a quick prototype to try an idea. The planner can pull from it at step 1.
