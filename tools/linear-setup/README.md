# Linear setup

Sets up the Linear team the founders use to follow and steer the roles' work. Agents work in GitHub issues and pull requests. People look at Linear.

| File | What it is |
| --- | --- |
| `team.json` | The team, its statuses and its views. This is the one place they are defined. |
| `setup-linear.py` | Applies `team.json` to Linear |

The repos it lists at the end come from [`../repo-setup/repos.txt`](../repo-setup/repos.txt).

## Running it

```bash
tools/linear-setup/setup-linear.py --dry-run
```

```bash
tools/linear-setup/setup-linear.py
```

It needs Python 3 and a Linear API key that can create teams. In a cloud session the key is a network secret for `api.linear.app`, saved with no prefix, and the script sends no key itself. Anywhere else, set `LINEAR_API_KEY`.

## What it does

- Creates the team if the workspace lacks it.
- Creates each status and view the team lacks.
- Makes `Inbox` the default status, so an issue that arrives from GitHub lands there.
- Archives the stock statuses Linear gives a new team (Backlog, Todo, In Progress, In Review, Done, Canceled), but only the ones that hold no issues.
- Puts the statuses in the order `team.json` lists them.
- Leaves the name, colour and description of an existing status alone, and leaves an existing view alone.

It prints one line per item. It is safe to run again. If Linear refuses a read or a write, it stops with exit code 2 and says why.

## The team

**Agents**, key `AGT`. Both are set in `team.json`.

| Status | Linear type | What it means | Label it matches |
| --- | --- | --- | --- |
| Inbox | Backlog | Arrived from GitHub, not placed yet | |
| Brief | Backlog | A brief waiting for the product owner | `agent-brief` |
| Queued | Unstarted | Accepted and ranked. The order here is the priority order | `agent-task` |
| Ready to clear | Unstarted | The product owner proposes it. **Waits for a founder** | `agent-task-up-next` |
| Plan | Started | Cleared. Being planned and reviewed | `agent-task-approved`, `agent-plan-ready` |
| Build | Started | The plan is locked. The builder is working | `agent-build-ready` |
| In Review | Started | A pull request is with the build reviewer | `agent-pr-ready`, `agent-pr-changes-requested` |
| Agent Approved | Started | Both build reviewers signed off the pull request. **Waits for a founder** | `agent-pr-signed-off` |
| Human Approved | Started | A founder approved. The builder merges | `agent-pr-approved` |
| Shipped | Completed | Merged | |
| Rejected | Canceled | Turned down | |

Linear's own Duplicate status stays.

| View | Shows |
| --- | --- |
| Needs a founder | Ready to clear and Agent Approved: every decision waiting on a founder |
| Queue | Queued and Ready to clear, for the priority order |
| In flight | Plan through Human Approved |
| Briefs | Inbox and Brief |

## What the script can't do

- **Connect the repos.** Linear's GitHub Issues Sync is set in Settings > Integrations > GitHub, and has no API. A founder points each repo in `repos.txt` at the Agents team by hand.
- **Set a view's layout.** Open the Queue view once and set its ordering to Manual, so dragging sets the order.
- **Add members.** The team is open to the workspace. Each person joins it from the team's page.

## Moving issues between statuses

[The Linear mirror](../linear-mirror/README.md) does it: it sets each issue's status from its GitHub labels and carries a founder's two decisions back to GitHub. It is built and tested, and nothing runs it on a timer yet. Until something does, a synced issue sits in Inbox and a founder sets labels in GitHub.

The sync carries labels too: an `agent-brief` label on a GitHub issue arrived on the Linear issue, and Linear created the label in the team. The mirror reads labels from GitHub and doesn't rely on that.

## Changing it

Add a status or a view to `team.json` and run the script. To rename or remove one, do it in Linear and then edit `team.json` to match, because the script only adds.
