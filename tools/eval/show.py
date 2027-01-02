#!/usr/bin/env python3
"""Prints an eval issue as the lead reads it: its group, its cases and how it stands.

  show.py EVAL_URL

It reads the eval issue, each task it names, and the open pull requests in
those tasks' repos, and prints the verdict line, each task with the pull
request that closes it and that pull request's labels, the tasks it runs
after and how each was closed, and the id and name of each case and
regression check. It changes nothing.
Exit: 0 done, 1 refused, 2 GitHub refused a read.
"""
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lib"))
import eval_issue  # noqa: E402
import eval_order  # noqa: E402
from github import gh, issue_facts, issue_ref  # noqa: E402

STATES = [("agent-plan-changes-requested", "sent back to the planner"),
          ("agent-build-ready", "locked. The evaluator runs it once every pull request it covers is signed off"),
          ("agent-plan-ready", "in plan review")]


def refused(why):
    print(f"refused: {why}", file=sys.stderr)
    return 1


def how_closed(ref):
    """Say in a few words whether a task is open, or how it was closed."""
    repo, number = ref.split("#")
    facts, said = issue_facts(repo, number)
    if facts is None:
        return f"can't be read. GitHub said: {said}"
    return "open" if facts["state"] == "open" else f"closed as {(facts['state_reason'] or 'nothing').replace('_', ' ')}"


def main():
    found = eval_order.ISSUE.fullmatch(sys.argv[1].strip()) if len(sys.argv) == 2 else None
    if not found:
        return refused("give the eval issue's address, such as https://github.com/OWNER/REPO/issues/12")
    repo, number = found.groups()
    issue = gh(f"read {repo}#{number}", f"repos/{repo}/issues/{number}")
    labels = {label["name"] for label in issue["labels"]}
    if eval_issue.LABEL not in labels:
        return refused(f"{repo}#{number} isn't an eval issue: it doesn't carry {eval_issue.LABEL}")
    read = eval_issue.read(issue.get("body"))
    state = "closed" if issue["state"] != "open" else next((words for label, words in STATES if label in labels), "not yet in plan review")
    print(f"{issue['title']}\n{issue['html_url']}\nUnder: {issue_ref(issue.get('parent_issue_url')) or 'no brief'}\nState: {state}")
    group = read["group"]
    if not group or "unreadable" in group:
        print(f"Its group can't be read, so nothing is evaluated: {(group or {}).get('unreadable', 'the body has no group block')}")
        return 0
    if "unreadable" in read:
        print(f"Its body can't be read, so the evaluator can't run it: {read['unreadable']}")
    else:
        print(f"Verdict: {read['verdict']}")
    pulls = eval_issue.pulls_closing({ref.split("#")[0] for ref in group["tasks"]})
    print("Tasks:")
    for ref in group["tasks"]:
        mine = pulls.get(ref, [])
        said = "; ".join(f"pull request {pull['ref']}: {', '.join(pull['labels']) or 'no labels'}" for pull in mine) or "no pull request yet"
        print(f"  {ref}, {how_closed(ref)}. {said}")
    print("Runs after:" + ("" if group["after"] else " nothing"))
    for ref in group["after"]:
        print(f"  {ref}, {how_closed(ref)}")
    for title, key in (("Cases", "cases"), ("Regression checks", "checks")):
        listed = read.get(key) or []
        print(f"{title}:" + ("" if listed else " none"))
        for case in listed:
            print(f"  {case['id']}. {case['name']}" + (", before and after" if case["compare"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
