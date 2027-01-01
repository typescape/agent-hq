# Runbooks

How each ops job is done, written so DevOps can follow it.

| Runbook | What it does |
| --- | --- |
| [Set up a repo](set-up-a-repo.md) | Adds the agent labels to a repo |
| [Set up Linear](set-up-linear.md) | Creates the Agents team in Linear with its statuses and views |

Write one for every job the local setup does today. A job with no runbook isn't done unattended.

## Shape of a runbook

```markdown
# Name of the job

One sentence on what it does and when it's needed.

## Scope
The smallest scope that works: read, dev or prod-ops.

## Before
Read-only checks that confirm the job is needed and safe to run.

## Steps
Numbered commands, each run through `agentctl run`.

## Check
How to confirm it worked.

## Undo
How to reverse it, or a plain statement that it can't be reversed.
```
