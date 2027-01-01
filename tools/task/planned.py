#!/usr/bin/env python3
"""Says that the planner has opened every task of a brief, by taking agent-planning off the brief.

  planned.py BRIEF_URL

tools/task/open.py labels the brief agent-planning before it opens or adopts a
task. While the label is on, the lead counts the brief as not yet planned: it
starts the planner's plan again if the run that was opening the tasks stopped,
and it never closes the brief. Run this once, as the last step of the plan,
when every task the work needs is open under the brief.

It refuses a brief that doesn't carry the label, and one with no task under it.
Exit: 0 done, 1 refused, 2 GitHub refused a read or a change.
"""
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lib"))
from eval_order import ISSUE  # noqa: E402
from github import act, issue_facts, sub_issues_of  # noqa: E402

ROUTES = json.loads((HERE.parent / "lead" / "routes.json").read_text())
PLANNING, PLANNED = ROUTES["still_planning"], set(ROUTES["planned_when_a_task_has"])


def refused(why):
    print(f"refused: {why}", file=sys.stderr)
    return 1


def main():
    found = re.fullmatch(ISSUE, sys.argv[1].strip()) if len(sys.argv) == 2 else None
    if not found:
        return refused("give the brief's address, such as https://github.com/OWNER/REPO/issues/12")
    repo, number = found.groups()
    name = f"{repo}#{number}"
    brief, said = issue_facts(repo, number)
    if brief is None:
        print(f"could not read {name}: {said}", file=sys.stderr)
        return 2
    if PLANNING not in brief["labels"]:
        return refused(f"{name} doesn't carry {PLANNING}, so there is nothing to take off")
    under, said = sub_issues_of(repo, number)
    if under is None:
        print(f"could not read the issues under {name}: {said}", file=sys.stderr)
        return 2
    tasks = [issue for issue in under if PLANNED & set(issue["labels"])]
    if not tasks:
        return refused(f"{name} has no task under it yet. Open them with tools/task/open.py first")
    worked, problem = act(f"remove {PLANNING} from {name}", f"repos/{repo}/issues/{number}/labels/{PLANNING}", method="DELETE")
    if not worked:
        print(f"{problem}. Run this again.", file=sys.stderr)
        return 2
    print(f"{name} is planned, with {len(tasks)} task{'s' if len(tasks) != 1 else ''} under it. End your run.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
