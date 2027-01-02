# Agent HQ

The words this company uses for its own workings. Product terms belong in the product repos.

## Language

### Who does the work

**Agent**:
Any AI doing work here. A **Role** and a **Worker** are both agents.

**Role**:
A job defined in this repo, with a job file, **Routines**, **Lessons** and **Entries**.
_Avoid_: employee, bot, persona

**Domain**:
A part of the company with its own goal, **Roles** and workflows: Product and Dev. Roles that serve every domain belong to the company.
_Avoid_: department, team

**Worker**:
A temporary helper a **Role** starts during a **Run**. It has no job file and writes no **Entry**.
_Avoid_: helper, subagent as a name for the job. Copied skills say "subagent" and mean a worker.

**Founder**:
One of the people the company works for. A founder decides what gets built, ships, and talks to customers.
_Avoid_: human, user. Copied skills say "operator" and mean a founder.

**Lead**:
The **Role** that keeps work moving. Its tool starts the right role on every task that is waiting for one, and the lead looks into the work that gets stuck. It does none of the work itself.
_Avoid_: dispatcher, orchestrator, supervisor

**Program manager**:
The **Role** that holds the centre goal and reads across every domain: it measures progress, writes the digest and looks after lessons.
_Avoid_: coach, manager

### How work happens

**Routine**:
One named thing a **Role** does on one trigger.
_Avoid_: task, job

**Run**:
One **Role** working on one piece of work, from the moment it starts until it stops and hands off. A run never waits for a person. It ends, and a later change starts a new one.
_Avoid_: session, as a name for the work. A session is where a run happens.

**Skill**:
A written procedure a **Routine** picks up to do its work.
_Avoid_: playbook. Copied skills say "playbook" and mean a skill.

**Kickoff**:
The task a **Role** gives a **Worker**. Its first line tells the worker to read `company/worker.md`.

**Workflow**:
How several **Roles'** **Routines** connect to carry one kind of work from start to finish.

### What gets written

**Final eval**:
The last step on a group of signed-off pull requests: the change exercised on the real product and recorded working, before a founder approves. The evaluator runs it from an **Eval issue**. For a brief planned before eval issues existed, the builder runs it on each pull request.

**Eval issue**:
The GitHub issue under a brief that holds the **Final eval** of a group of pull requests: what is evaluated, each case with its pass criteria, the regression checks, and a results comment for each run. It carries `agent-eval`.

**Capture**:
Something rough a founder wrote down in Linear: a bug, an idea, a note. A founder tags it `agent-intake` when the company should look at it.
_Avoid_: ticket, request

**Card**:
A Linear issue in the Agents team that stands for one piece of work the product owner put together from **Captures**, until its **Agent brief** exists.

**Agent brief**:
The contract for a piece of work, written by the feature owner: current behaviour, desired behaviour, acceptance criteria and what is out of scope.
_Avoid_: ticket, spec, as names for the contract

**Task**:
The GitHub issue that holds the plan for one pull request's worth of a brief. The planner opens it, or adopts an issue a founder already put under the brief. Its body is the **Plan**, it is a sub-issue of the brief, and it carries `agent-plan-ready`. A sub-issue with no plan label is not a task.
_Avoid_: task, for a brief in the queue. That is a queued brief.

**Clear**:
What happens to a queued brief that is at the front of the order with nothing blocking it: the product owner proposes it and a founder approves it. A cleared brief carries `agent-task-approved` and goes to planning.

**Plan**:
The planner's design for a piece of work, with the contracts it will be built against. It is the body of a **Task**.

**Work log**:
The trail of decisions made on one piece of work, one row per decision.
_Avoid_: decision log, audit trail

**Entry**:
What a **Role** writes at the end of a **Run**: what started it, what it did, how it ended.
_Avoid_: diary, journal, report

**Lesson**:
A one-line note a **Role** leaves for later **Runs** of the same job. A lesson may only add care.
_Avoid_: rule, memory

**Verdict**:
A checker's judgement on work it did not write, tied to one commit: `PASS`, `PASS+NOTES`, `FAIL` or `INCONCLUSIVE`.
_Avoid_: approval. Approval is a **Founder's**.

### Decisions

**Proposes**, **Decides within limits**, **Decides**:
The three levels a decision can sit at in a job file.

## Format

This file follows the glossary format from Matt Pocock's domain-modeling skill: one or two sentences per term, other terms in bold, and the words to avoid listed under each.
