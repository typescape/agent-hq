---
name: multi-phase-plan
description: "Write the plan for work that spans several pull requests, after the design has settled. The plan is the deliverable. Do not implement."
---

### Multi-phase or multi-PR plan

**You own the plan, not the code. The plan is a checklist an owner runs box by box and the operator audits from the evidence.** The plan is the deliverable. Do not implement.

1. When the change is one or two files with an obvious approach, skip the plan. Say so and stop.
2. Settle open questions by prototype before you write, per the **prototype** skill. Ask the operator only about a product or preference call that no run can settle.
3. Write the plan file. Open with what changes, the PR ids in landing order, and the dependency graph, which says which PRs are independent and branch from trunk, which wait for which, and the files each may touch. Then one section per PR. One PR is one change with its own evidence (the **sequence-verifiable-units** principle skill). Each section has checkboxes for what it depends on, the files it edits, the one change it builds, the result you see, and its verification.
4. Tests alone are not sufficient verification. A PR is verified only when its unit, live, and perf boxes are all checked. Each live box drives the real surface with a concrete scenario and a pass predicate. The perf box names the metric, the probe, the trunk baseline measured first, and the number that fails. A PR that changes an interaction waits for the operator's review before merge.
5. Hand back the plan path and stop. Execution starts on the operator's explicit go.

**Reply:** the plan path, the PR ids with their dependencies and the review-gated set, and what stays unproven.

## In agent-hq

- Each pull request's part of the plan is a task of its own under the brief, as the build workflow says. Opening the task sets `agent-plan-ready`.
- The plan goes to the plan reviewer, who marks it build-ready.

## Source

Copied from `cursor/plugins`, `pstack/skills/poteto-mode/playbooks/multi-phase-plan.md`, at commit `21fd23b`. MIT, © 2026 Lauren Tan. See [`THIRD-PARTY-LICENSES.md`](../../../../../../THIRD-PARTY-LICENSES.md).

Changes from the source:

- re-pointed the prototype reference from a playbook path to the skill
- added frontmatter, which the source playbook does not have
