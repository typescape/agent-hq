#!/usr/bin/env python3
"""Hands a task's plan back to the planner, when the builder finds that a locked contract is wrong.

  handback.py --task TASK_URL --finding FILE [--pull PULL_REQUEST_URL]

It comments on the task with what the builder found, read from the file, and
sets the task's labels as a founder's /changes on a task does: it adds
agent-plan-changes-requested and removes agent-build-ready. The lead then
starts the planner's "Revise the plan", and the revised plan goes back to the
plan reviewer before anyone builds again. The labels come from the /changes
rules in tools/lead/routes.json, so the two never drift apart.

With --pull, the pull request that closes the task goes back too: it gets
agent-pr-changes-requested and a comment that says why. The lead takes its
sign-offs off, and holds the builder's "Fix" on it until the task is ready to
build again, so nobody reviews code built against the old contract.

It refuses an issue that isn't a task ready to build, a closed one, and a pull
request that isn't open, isn't in review, or doesn't say it closes the task.
The pull request is sent back first, and taking agent-build-ready off the task
is the last step. So if GitHub refuses a step, the task is still locked, and
running the same command again finishes what is left, without a second comment.
Exit: 0 done, 1 refused, 2 GitHub refused a read or a change.
"""
import argparse
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lib"))
from github import act, closing_references, issue_facts  # noqa: E402
from eval_order import ISSUE  # noqa: E402

ROUTES = json.loads((HERE.parent / "lead" / "routes.json").read_text())
CHANGES = {rule["on"]: rule for rule in ROUTES["slash_commands"] if rule["command"] == "changes"}
LOCKED = "agent-build-ready"
PULL = r"https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)"
TASK_SAYS = ("The builder hands this plan back to the planner, because a locked contract is wrong.\n\n{finding}\n\n"
             "The task loses `agent-build-ready`. The planner revises the plan in the body and answers this, "
             "and the plan reviewer reviews it again before anyone builds.")
PULL_SAYS = ("This pull request was built against a contract that turned out to be wrong, so it goes back with its task: {task}. "
             "Its sign-offs come off, and the builder's fix round waits until the revised plan is ready to build again.")


def refused(why):
    print(f"refused: {why}", file=sys.stderr)
    return 1


def changes(kind, labels):
    """Return the labels /changes adds and removes on this kind of item, or None when it doesn't apply as the labels stand."""
    rule = CHANGES[kind]
    applies = all(label in labels for label in rule["has"]) and not any(label in labels for label in rule["lacks"])
    return (rule["add"], [label for label in rule["remove"] if label in labels]) if applies else None


def pending(name, path, labels, change, says):
    """List the writes that send one item back, leaving out what an earlier try already did.

    The comment goes first and only while none of the labels is added yet,
    so a try that stopped after it doesn't comment twice. Each label is added
    or removed only where it still has to be.
    """
    add, remove = [label for label in change[0] if label not in labels], [label for label in change[1] if label in labels]
    steps = [(f"comment on {name}", f"{path}/comments", "POST", [("body", says)])] if add == list(change[0]) else []
    steps += [(f"label {name}", f"{path}/labels", "POST", [("labels[]", label) for label in add])] if add else []
    return steps + [(f"remove {label} from {name}", f"{path}/labels/{label}", "DELETE", []) for label in remove]


def main():
    parser = argparse.ArgumentParser(description="Hand a task's plan back to the planner, because a locked contract is wrong.")
    parser.add_argument("--task", required=True, help="the task's address, https://github.com/OWNER/REPO/issues/NUMBER")
    parser.add_argument("--finding", required=True, help="a file that says what is wrong with the contract, and what you saw that shows it")
    parser.add_argument("--pull", help="the address of the open pull request that closes the task, when there is one")
    asked = parser.parse_args()
    task = re.fullmatch(ISSUE, asked.task.strip())
    pull = re.fullmatch(PULL, asked.pull.strip()) if asked.pull else None
    if not task or (asked.pull and not pull):
        return refused("give the task's address, such as https://github.com/OWNER/REPO/issues/12, "
                       "and for --pull a pull request's, such as https://github.com/OWNER/REPO/pull/14")
    try:
        finding = pathlib.Path(asked.finding).read_text().strip()
    except OSError as error:
        return refused(f"the finding can't be read: {error}")
    if not finding:
        return refused("the finding is empty. Say what is wrong with the contract, and what you saw that shows it")
    repo, number = task.groups()
    name = f"{repo}#{number}"
    facts, said = issue_facts(repo, number)
    if facts is None:
        print(f"could not read {name}: {said}", file=sys.stderr)
        return 2
    rule = CHANGES["issue"]
    if facts["is_pull_request"] or facts["state"] != "open" or LOCKED not in facts["labels"] or not all(label in facts["labels"] for label in rule["has"]):
        return refused(f"{name} isn't an open task with {LOCKED}, so there is no locked plan to hand back. "
                       "Write what you found on the task, where the planner reads it")
    steps = []
    if pull:
        pull_repo, pull_number = pull.groups()
        pull_name = f"{pull_repo}#{pull_number}"
        found, said = issue_facts(pull_repo, pull_number)
        if found is None:
            print(f"could not read {pull_name}: {said}", file=sys.stderr)
            return 2
        closes = {f"{where}#{which}" for where, which in closing_references(found.get("body"), pull_repo)}
        sent = changes("pull request", found["labels"]) if found["is_pull_request"] and found["state"] == "open" else None
        if not sent or name not in closes:
            return refused(f"{pull_name} isn't an open pull request in review that says it closes {name}. Nothing was changed")
        steps += pending(pull_name, f"repos/{pull_repo}/issues/{pull_number}", found["labels"], sent, PULL_SAYS.format(task=name))
    steps += pending(name, f"repos/{repo}/issues/{number}", facts["labels"], (rule["add"], rule["remove"]), TASK_SAYS.format(finding=finding))
    for doing, path, method, fields in steps:
        worked, problem = act(doing, path, method=method, fields=fields)
        if not worked:
            print(f"{problem}. Run this again once GitHub takes it: it finishes what is left.", file=sys.stderr)
            return 2
    print(f"handed {name} back to the planner" + (f", with {pull_name}" if pull else "") + ". Stop building it, and end your run.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
