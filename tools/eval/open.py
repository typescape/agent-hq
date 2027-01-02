#!/usr/bin/env python3
"""Opens an eval issue: the final eval of a group of pull requests, with its cases, under its brief.

  open.py --brief BRIEF_URL --title OUTCOME --task TASK [--task TASK ...] [--runs-after TASK ...] --plan FILE
  open.py --revise EVAL_URL --plan FILE [--task TASK ...] [--runs-after TASK ...]

A TASK is an issue's address or owner/repo#number. Each --task is a task of
the brief whose pull request is evaluated in this eval, on staging at the same
time as the others. Each --runs-after is a task whose pull request has to
merge before this eval can run, such as a part with no staging that the others need
live. A task belongs to one eval at most.

FILE holds the planner's four sections, as Markdown, in this order:
"## What is evaluated", "## Cases", "## Regression checks" and "## Out of
scope and risks". tools/lib/eval_issue.py shows their form. Each case and
regression check is a "### C1. Name" or "### R1. Name" block with the fields
Situation, Steps, Pass criteria, Evidence, and Before and after. The tool
refuses a file it can't read, and a case with no pass criteria.

The first form opens the issue in the repo of the first --task, titled
"Eval: OUTCOME", labelled agent-eval. It puts the issue under the brief, then
sets agent-plan-ready, which starts the plan review. Before it writes
anything, it labels the brief agent-planning, as tools/task/open.py does. It
prints the new issue's address.

The second form rewrites the planner's sections of an eval issue from FILE and
keeps its verdict line and run history. Without --task it keeps the tasks,
and without --runs-after the tasks it runs after. --runs-after none clears
those. An eval issue that carries agent-build-ready is locked: revising it
takes that label off, so it goes back to the plan reviewer.
Exit: 0 done, 1 refused, 2 GitHub refused a read.
"""
import argparse
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lib"))
import eval_issue  # noqa: E402
import eval_order  # noqa: E402
from github import act, gh, issue_ref  # noqa: E402

READY, LOCKED = "agent-plan-ready", "agent-build-ready"
PLANNING = json.loads((HERE.parent / "lead" / "routes.json").read_text())["still_planning"]


def refused(why):
    print(f"refused: {why}", file=sys.stderr)
    return 1


def plan_from(path):
    """Read the planner's file. Return (the plan, None) or (None, why not)."""
    try:
        return eval_issue.plan_of(pathlib.Path(path).read_text()), None
    except eval_issue.Unreadable as why:
        return None, f"{path}: {why}"
    except OSError as why:
        return None, f"{path} can't be read: {why.strerror or why}"


def revise(address, plan, tasks, after):
    """Rewrite an eval issue's planner sections. Return the exit code."""
    found = eval_order.ISSUE.fullmatch(address)
    if not found:
        return refused("--revise must be an eval issue's address, such as https://github.com/OWNER/REPO/issues/12")
    repo, number = found.groups()
    name, path = f"{repo}#{number}", f"repos/{repo}/issues/{number}"
    issue = gh(f"read {name}", path)
    labels = {label["name"] for label in issue["labels"]}
    brief = issue_ref(issue.get("parent_issue_url"))
    if eval_issue.LABEL not in labels or "pull_request" in issue:
        return refused(f"{name} isn't an eval issue: it doesn't carry {eval_issue.LABEL}")
    if issue["state"] != "open":
        return refused(f"{name} is closed")
    if not brief:
        return refused(f"{name} isn't under a brief")
    body = (issue.get("body") or "").replace("\r\n", "\n")
    was = eval_issue.read(body)
    verdict, history = eval_issue.marked(body, eval_issue.VERDICT), eval_issue.marked(body, eval_issue.HISTORY)
    if not tasks or not after:
        group = was["group"]
        if not group or "unreadable" in group:
            return refused(f"{name} has no group block that reads, so name its tasks with --task and what it runs after with --runs-after, or none")
        tasks, after = tasks or group["tasks"], after or group["after"]
    after = [] if after == ["none"] else after
    problem, tasks, after = eval_issue.checked(brief, tasks, after, own=name)
    if problem:
        return refused(problem)
    written = eval_issue.write(f"https://github.com/{brief.replace('#', '/issues/')}", plan, tasks, after,
                               verdict or eval_issue.NOT_RUN, history or eval_issue.NOT_RUN)
    worked, problem = act(f"write the eval into the body of {name}", path, method="PATCH", fields=[("body", written)])
    if not worked:
        print(f"Nothing on {name} was changed: it {problem}. Run this again.", file=sys.stderr)
        return 1
    print(issue["html_url"])
    if LOCKED in labels:
        worked, problem = act(f"remove {LOCKED} from {name}", f"{path}/labels/{LOCKED}", method="DELETE")
        if not worked:
            print(f"The eval is revised, but it {problem}. Take {LOCKED} off {name} by hand, so the plan reviewer looks again.", file=sys.stderr)
            return 1
        print(f"{name} was locked, so {LOCKED} is off and the plan reviewer looks at it again.", file=sys.stderr)
    return 0


def main():
    parser = argparse.ArgumentParser(description="Open an eval issue under a brief, or revise one.")
    parser.add_argument("--brief", help="the brief's address, https://github.com/OWNER/REPO/issues/NUMBER")
    parser.add_argument("--title", help="the outcome, in a person's words. The title is \"Eval: \" and this")
    parser.add_argument("--revise", metavar="EVAL_URL", help="an eval issue to rewrite from FILE, in place of --brief and --title")
    parser.add_argument("--plan", required=True, metavar="FILE", help="a file that holds the planner's four sections")
    parser.add_argument("--task", action="append", default=[], help="a task whose pull request this eval covers")
    parser.add_argument("--runs-after", action="append", default=[], metavar="TASK", help="a task whose pull request merges before this eval runs, or none")
    asked = parser.parse_args()
    if bool(asked.revise) == bool(asked.brief or asked.title) or (not asked.revise and not (asked.brief and asked.title)):
        return refused("give --brief and --title to open an eval issue, or --revise to rewrite one, and not both")
    plan, why = plan_from(asked.plan)
    if why:
        return refused(why)
    if asked.revise:
        return revise(asked.revise.strip(), plan, asked.task, asked.runs_after)
    brief = eval_order.ISSUE.fullmatch(asked.brief.strip())
    if not brief:
        return refused("--brief must be an issue's address, such as https://github.com/OWNER/REPO/issues/12")
    parent = f"{brief.group(1)}#{brief.group(2)}"
    problem, tasks, after = eval_issue.checked(parent, asked.task, [] if asked.runs_after == ["none"] else asked.runs_after)
    if problem:
        return refused(problem)
    title = re.sub(r"^eval:\s*", "", asked.title.strip(), flags=re.IGNORECASE)
    if not title:
        return refused("--title is empty")
    worked, problem = act(f"label {parent} {PLANNING}", f"repos/{brief.group(1)}/issues/{brief.group(2)}/labels", fields=[("labels[]", PLANNING)])
    if not worked:
        return refused(f"it {problem}. Nothing was changed")
    repo = tasks[0].split("#")[0]
    made = gh(f"open an eval issue in {repo}", f"repos/{repo}/issues", method="POST",
              fields=[("title", f"Eval: {title}"), ("body", eval_issue.write(asked.brief.strip(), plan, tasks, after)), ("labels[]", eval_issue.LABEL)])
    print(made["html_url"])
    worked, problem = act(f"put the eval issue under its brief, {parent}", f"repos/{brief.group(1)}/issues/{brief.group(2)}/sub_issues",
                          fields=[("sub_issue_id", str(made["id"]))], typed=True)
    if not worked:
        print(f"The eval issue is open, but it {problem}. It has no {READY} yet, so no review starts. Link it under the brief by hand, "
              f"then add {READY}.", file=sys.stderr)
        return 1
    worked, problem = act(f"set {READY} on the eval issue", f"repos/{repo}/issues/{made['number']}/labels", fields=[("labels[]", READY)])
    if not worked:
        print(f"The eval issue is open and under its brief, but it {problem}. Without that label no review starts. Add it by hand.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
