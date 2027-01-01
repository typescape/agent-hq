# Dev

This domain carries two goals, and they are measured differently.

- **Ship.** What product has made ready gets built well and released.
- **Keep it running.** Production stays healthy, and when something breaks the cause is found and written down.

DevOps and on-call serve the second goal. If they grow their own rhythm, they can become a domain of their own.

## Actions

A founder does any action that has no role.

| Action | Done by |
| --- | --- |
| Turn a cleared brief into a plan with contracts | Planner |
| Review the plan and mark it build-ready | Plan reviewer |
| Build the whole feature on a feature branch | Builder |
| Review the code and exercise the UI | Build reviewer |
| Loop on review and fixes until nothing is left | Each maker with its reviewer |
| Merge, once a founder approves | Builder |
| Diagnose alerts, failed runs and surprising results | On-call |
| Provision and maintain the platform | DevOps |
| Approve each pull request for merge | Founders |

## The bar

Every change clears the [definition of done](definition-of-done.md). It is the same for every change, and separate from each task's acceptance criteria.

## Skills

Skills more than one dev role uses live in [`skills/`](skills/). Each role's own skills live in its folder. [The skill index](../../company/skills/README.md) lists them all.

## Workflows

- [Build](workflows/build.md) serves the ship goal.
- [Incident](workflows/incident.md) serves the goal of keeping production healthy.

## Measures

Proposed, not yet tracked.

- Review rounds per piece of work. A long loop points at a weak plan or a repeated mistake.
- Runs in the build flow that a founder had to start.
- Time from an alert or failed run to a filed diagnosis.
