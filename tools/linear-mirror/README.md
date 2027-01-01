# Linear mirror

Keeps Linear's Agents team in step with GitHub. GitHub is the record: every status has a label behind it, and this moves each Linear issue to the status its GitHub issue has earned.

It is built, and it has been run end to end on one test issue. Nothing runs it on a timer.

| File | What it is |
| --- | --- |
| `mirror.json` | The mapping from labels to statuses, the founders, and the two commands. This is the one place they are defined. |
| `mirror.py` | Reads both sides and makes Linear match |
| `test_mirror.py` | Checks every row of the mapping and every rule for a command, with no network |

## Running it

```bash
tools/linear-mirror/mirror.py --dry-run
```

```bash
tools/linear-mirror/mirror.py
```

```bash
python3 -m unittest tools/linear-mirror/test_mirror.py
```

It needs Python 3, a Linear key and `gh` with read access to the repos. It is safe to run again: an issue already in the right status is left alone. If Linear or GitHub refuses a call, it stops with exit code 2 and says why.

## The mapping

The first row that matches wins.

| What GitHub shows | Linear status |
| --- | --- |
| Issue closed as not planned | Rejected |
| Issue closed as done | Shipped |
| A pull request that closes it carries `agent-pr-approved` | Human Approved |
| A pull request that closes it carries `agent-pr-signed-off`, added after its latest commit | Agent Approved |
| A pull request that closes it carries `agent-pr-ready` or `agent-pr-changes-requested` | In Review |
| `agent-build-ready` | Build |
| `agent-task-approved` or `agent-plan-ready` | Plan |
| `agent-task-up-next` | Ready to clear |
| `agent-task` | Queued |
| `agent-brief` | Brief |
| None of these | Inbox |

- **Which issues it reads.** Every issue in the team that carries a link to a GitHub issue, whether Linear's sync made the link or someone attached it.
- **A pull request counts for the issue it closes.** The mirror reads the closing words in the pull request's description: `Closes #12`, `Fixes owner/repo#12` or the issue's link.
- **Several pull requests.** The issue takes the earliest stage among them, so it isn't Human Approved until every one is.
- **A stale sign-off.** `agent-pr-signed-off` on a pull request with a newer commit counts as In Review. The commit's own date stands in for the time of the push.
- **A pull request with none of the labels** is ignored, and the issue stays in Build.
- **An issue closed as a duplicate** is left where Linear put it.

## The way back

With `--commands`, two moves in Linear become labels in GitHub.

| A founder moves an issue | The mirror adds |
| --- | --- |
| Ready to clear to Plan | `agent-task-approved` to the issue |
| Agent Approved to Human Approved | `agent-pr-approved` to each signed-off pull request that closes it |

A move is a command only when all of these hold:

- the last person to change the status is listed under `founders` in `mirror.json`;
- they did it themselves, not an app acting for them;
- the move went from exactly the one status to the other.

Any other move that disagrees with GitHub is put back. Without `--commands`, a founder's move is left alone and the mirror prints `waiting`.

Linear records no history for the first few minutes after an issue is created. A move made in that window has no author on record, so the mirror puts it back. A move made seven minutes after creation was recorded; the exact length of the window isn't known.

## Who acts as whom

| | Linear | GitHub |
| --- | --- | --- |
| Lead, feature owner, product owner, plan reviewer, build reviewer | Product Agent (`agent`) | `hq-agent` |
| Planner, builder, and the mirror | Dev Agent (`dev-agent`) | `hq-dev-agent` |
| Founders | Their Linear usernames, listed under `founders` in `mirror.json`. `founder-one` and `founder-two` there are placeholders | Their own logins |

The mirror must not run on a founder's Linear key. Linear records a move made with a personal key as made by that person, with nothing to mark it as automated, so a later run could read one of the mirror's own moves as a command.

## Not done yet

- **A timer.** Nothing runs it. It is meant to run every few minutes as a scheduled job in the company's cloud, which isn't set up yet.
- **Keys of its own.** It needs a Linear key for Dev Agent, limited to the Agents team.
- **Who the way back writes as in GitHub.** If it adds `agent-pr-approved` as `hq-dev-agent`, the builder can't tell the mirror's label from one an agent set. It needs an identity no role holds. Until that is settled, run it without `--commands`.
- **Sub-issues.** A task split into sub-issues doesn't follow its slowest one yet. Each issue is placed by its own labels.
- **Pull requests on real work.** The pull request rows, the freshness check and the approval command are covered by the tests only. No real pull request has been through them.

## What has been run

One test issue, linked to a Linear issue by hand, went through these, each against the real GitHub and Linear:

- every issue stage from Inbox to Build, and back to Plan when `agent-build-ready` was removed;
- a move that isn't a command, which was put back;
- the clearing command, which added `agent-task-approved` in GitHub;
- closing as not planned, which moved it to Rejected.

Linear's own sync was checked at the same time, with these results:

- A new issue in product-web reached the team within 15 seconds, whether a person created it or the Claude GitHub App did. It landed in Inbox.
- Its GitHub labels came with it. `agent-brief` did not exist in Linear, and the sync created it as a label of the Agents team.
- Closing the GitHub issue as done moved the Linear issue to Shipped with no help from the mirror.
- Two new issues in another repo never arrived, so that repo's connection was not working. The test issue was linked by hand for that reason.
