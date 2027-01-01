#!/usr/bin/env python3
"""Sets how a task's final eval runs: which tasks it is evaluated with, and which have to merge first.

  order.py TASK_URL --evaluated-with TASK [--evaluated-with TASK ...] [--merges-after TASK ...]
  order.py TASK_URL --merges-after TASK [--merges-after TASK ...]
  order.py TASK_URL --alone
  order.py TASK_URL --remove
  order.py TASK_URL --show

A TASK is an issue's address or owner/repo#number. Each one named has to be a
task under the same brief: a sub-issue that carries a plan label. The first
two forms set the task's section to exactly what they name, and a list left
out is "none". --alone writes a section that names nothing, so the task is
evaluated by itself. --remove takes the section out, and the task is then
evaluated as tasks were before sections existed. The lead notices a section
that disappears and holds the brief's final evals until a founder comments
/retry on the task, so use --alone to have a task evaluated by itself.
--show reads every task under the brief and prints the task's group and what it merges after as the
lead works them out, including tasks that name it from their own side. It
changes nothing.

Tasks evaluated together form one group, whoever names whom, so naming a
task on one side is enough. Before it writes, the tool reads every task under
the brief and refuses an order that can't be met: a task that is both in a
group and has to merge after a task of that group, or merges that wait for
each other in a loop.

It edits the marked section of the task's body and nothing else, and it
leaves the labels as they are. tools/task/open.py takes the same two options
when it opens or adopts a task. The lead's tool reads the section.
Exit: 0 done, 1 refused, 2 GitHub refused a read.
"""
import argparse
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lib"))
import eval_order  # noqa: E402
from github import act, gh, gh_pages, issue_ref  # noqa: E402



def refused(why):
    print(f"refused: {why}", file=sys.stderr)
    return 1


def show(task, brief):
    """Print the order of a task's final eval as the lead reads it, from every task under its brief. Return the exit code."""
    repo, number = brief.split("#")
    under = {}
    for issue in gh_pages(f"read the issues under {brief}", f"repos/{repo}/issues/{number}/sub_issues"):
        ref = issue_ref(issue.get("url"))
        if ref:
            under[ref] = issue
    known = {ref: eval_order.read(issue.get("body")) for ref, issue in under.items() if issue["state"] == "open"}
    known = {ref: order for ref, order in known.items() if order is not None}
    if not known:
        print(f"No open task under {brief} has a section, so the final eval of {task} waits only for the other pull requests of the work "
              "that are open and not yet signed off, as before sections existed")
        return 0
    broken = sorted(ref for ref, order in known.items() if "unreadable" in order)
    if broken:
        print(f"The section on {broken[0]} can't be read, so the lead holds every final eval of {brief}: {known[broken[0]]['unreadable']}")
        return 0

    def look(ref):
        issue = under.get(ref)
        return (True, eval_order.read(issue.get("body"))) if issue else (False, None)

    orders, group, after, missing = eval_order.walk(task, known, look)
    problem = eval_order.conflict({ref: order for ref, order in orders.items() if "unreadable" not in order})
    print(f"{eval_order.WITH}: {', '.join(group[1:]) or 'none'}\n{eval_order.AFTER}: {', '.join(after) or 'none'}")
    if missing:
        print(f"{missing[0]} isn't under {brief}, so the lead holds the final eval")
    if problem:
        print(f"The order can't be met, so the lead holds the final eval: {problem}")
    return 0


def main():
    parser = argparse.ArgumentParser(description="Set how a task's final eval runs: which tasks it is evaluated with, and which merge first.")
    parser.add_argument("task", help="the task's address, https://github.com/OWNER/REPO/issues/NUMBER")
    parser.add_argument("--evaluated-with", action="append", default=[], metavar="TASK", help="a task to evaluate together with this one")
    parser.add_argument("--merges-after", action="append", default=[], metavar="TASK", help="a task whose pull request has to merge first")
    parser.add_argument("--alone", action="store_true", help="evaluate this task by itself, after nothing")
    parser.add_argument("--remove", action="store_true", help="take the section out")
    parser.add_argument("--show", action="store_true", help="print the section as the lead reads it")
    asked = parser.parse_args()
    found = eval_order.ISSUE.fullmatch(asked.task.strip())
    if not found:
        return refused("the task must be an issue's address, such as https://github.com/OWNER/REPO/issues/12")
    task = f"{found.group(1)}#{found.group(2)}"
    named = bool(asked.evaluated_with or asked.merges_after)
    if sum([named, asked.alone, asked.remove, asked.show]) != 1:
        return refused("give --evaluated-with or --merges-after, or one of --alone, --remove and --show")
    path = f"repos/{found.group(1)}/issues/{found.group(2)}"
    issue = gh(f"read {task}", path)
    brief = issue_ref(issue.get("parent_issue_url"))
    labels = {label["name"] for label in issue["labels"]}
    if "pull_request" in issue:
        return refused(f"{task} is a pull request. The section goes on the task the pull request closes")
    if not brief:
        return refused(f"{task} isn't under a brief")
    if asked.show:
        return show(task, brief)
    if not eval_order.planned_labels() & labels:
        return refused(f"{task} isn't a task yet. Open or adopt it with tools/task/open.py, which takes the same options")
    try:
        body = eval_order.take_out(issue.get("body")) if asked.remove else None
    except ValueError as error:
        return refused(f"{task}: {error}")
    together, after = [], []
    if named:
        problem, together, after = eval_order.checked(brief, task, asked.evaluated_with, asked.merges_after)
        if problem:
            return refused(problem)
    if not asked.remove:
        try:
            body = eval_order.put(issue.get("body"), together, after)
        except ValueError as error:
            return refused(f"{task}: {error}")
    worked, problem = act(f"write the section into the body of {task}", path, method="PATCH", fields=[("body", body)])
    if not worked:
        print(f"Nothing on {task} was changed: it {problem}. Run this again.", file=sys.stderr)
        return 1
    print(issue["html_url"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
