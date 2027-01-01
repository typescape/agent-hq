#!/usr/bin/env python3
"""Opens a task: the GitHub issue that holds the plan for one pull request's worth of a brief.

  open.py --brief BRIEF_URL --repo OWNER/REPO --title TITLE --plan FILE
  open.py --brief BRIEF_URL --adopt ISSUE_URL --plan FILE

Either form also takes --evaluated-with TASK and --merges-after TASK, each as
often as needed, and writes them under the plan as the section that says how
the task's final eval runs. tools/task/order.py says what they mean and sets
or changes them later. Without either, the body has no section.

The first creates the issue in the repo the work will happen in, with the plan
as its body under a link to the brief. It labels the issue agent-plan-ready,
which starts the plan review, and makes it a sub-issue of the brief. It prints
the new issue's address.

The second turns an issue that already exists into a task, for a brief a
founder wrote with issues under it. It keeps the issue's own text in a comment
on the issue, writes the plan as the body under a link to the brief, puts the
issue under the brief if it isn't there, and sets agent-plan-ready last. The
text is kept unless the body already is this plan, or a comment from an
earlier try already holds it. It
refuses a closed issue, a pull request, a brief, an issue that already carries
a plan label, an issue under another issue, and an issue in a repo the roles
don't work in. If a step fails, the same command can be run again.

Before either writes anything, it labels the brief agent-planning, which says
the planner hasn't opened every task yet. The lead starts the planner's plan
again on a brief that carries it. Once every task is open, take it off with
tools/task/planned.py.
"""
import argparse
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lib"))
from github import act, gh, gh_pages, issue_ref  # noqa: E402
import eval_order  # noqa: E402

READY = "agent-plan-ready"
PLANNING = json.loads((HERE.parent / "lead" / "routes.json").read_text())["still_planning"]
BRIEF = "agent-brief"
ISSUE = eval_order.ISSUE
KEPT = "The planner made this issue a task of {brief}, and the plan is now its body. This is the issue's text as it was before:"


def refused(why):
    print(f"refused: {why}", file=sys.stderr)
    return 1


def mark_planning(brief):
    """Label the brief as still being planned, before any task is written. Return a refusal's exit code, or None when it worked."""
    worked, problem = act(f"label {brief.group(1)}#{brief.group(2)} {PLANNING}", f"repos/{brief.group(1)}/issues/{brief.group(2)}/labels",
                          fields=[("labels[]", PLANNING)])
    return None if worked else refused(f"it {problem}. Nothing was changed")


def body_of(brief_url, plan, together, after):
    """Write a task's body: the link to its brief, the plan, and the section on its final eval when one is asked for."""
    body = f"Brief: {brief_url}\n\n{plan}\n"
    return eval_order.put(body, together, after) if together or after else body


def adopt(address, brief_url, brief, plan, together=(), after=()):
    """Turn an existing issue into a task of a brief. Return the exit code."""
    found = re.fullmatch(ISSUE, address)
    if not found:
        return refused("--adopt must be an issue's address, such as https://github.com/OWNER/REPO/issues/12")
    repo, number = found.group(1), found.group(2)
    name, parent = f"{repo}#{number}", f"{brief.group(1)}#{brief.group(2)}"
    if name == parent:
        return refused(f"{name} is the brief itself")
    repos = [line.strip() for line in (HERE.parent / "repo-setup" / "repos.txt").read_text().splitlines() if line.strip() and not line.startswith("#")]
    if repo not in repos:
        return refused(f"{name} is in {repo}, which isn't a repo the roles work in, so nobody could build it. "
                       "Leave it under the brief as it is, and say on the brief that you left it out and why.")
    planned = eval_order.planned_labels()
    issue = gh(f"read {name}", f"repos/{repo}/issues/{number}")
    labels = {label["name"] for label in issue["labels"]}
    under = issue_ref(issue.get("parent_issue_url"))
    if "pull_request" in issue:
        return refused(f"{name} is a pull request, and a task is an issue")
    if issue["state"] != "open":
        return refused(f"{name} is closed. Open a new task for that part of the work.")
    if BRIEF in labels:
        return refused(f"{name} is a brief itself, and a brief gets its own plan")
    if labels & set(planned):
        return refused(f"{name} already carries {sorted(labels & set(planned))[0]}, so it is a task already. Edit its body to change the plan.")
    if under and under != parent:
        return refused(f"{name} is under {under}, not under this brief")
    if together or after:
        problem, together, after = eval_order.checked(parent, name, together, after)
        if problem:
            return refused(problem)
    path, body = f"repos/{repo}/issues/{number}", body_of(brief_url, plan, together, after)
    if mark_planning(brief):
        return 1
    was, kept = (issue.get("body") or "").replace("\r\n", "\n").strip(), False
    if was and was != body.replace("\r\n", "\n").strip():
        opening = KEPT.format(brief=brief_url)
        kept = any((note.get("body") or "").startswith(opening) for note in gh_pages(f"read the comments on {name}", f"{path}/comments"))
        if not kept:
            worked, problem = act(f"keep the text of {name} in a comment", f"{path}/comments", fields=[("body", f"{opening}\n\n---\n\n{was}\n")])
            if not worked:
                return refused(f"it {problem}. Nothing on {name} was changed.")
            kept = True
    worked, problem = act(f"write the plan as the body of {name}", path, method="PATCH", fields=[("body", body)])
    if not worked:
        print((f"The text of {name} is kept in a comment on it, but it {problem}." if kept else f"Nothing on {name} was changed: it {problem}.")
              + " Run this again.", file=sys.stderr)
        return 1
    print(issue["html_url"])
    if under != parent:
        worked, problem = act(f"put the task under its brief, {parent}", f"repos/{parent.replace('#', '/issues/')}/sub_issues",
                              fields=[("sub_issue_id", str(issue["id"]))], typed=True)
        if not worked:
            print(f"The plan is the body of {name}, but it {problem}. It has no {READY} yet, so no review starts. Run this again, or link it by hand first.",
                  file=sys.stderr)
            return 1
    worked, problem = act(f"set {READY} on {name}", f"{path}/labels", fields=[("labels[]", READY)])
    if not worked:
        print(f"The plan is the body of {name} and it is under its brief, but it {problem}. Without that label no review starts. Run this again.",
              file=sys.stderr)
        return 1
    return 0


def main():
    parser = argparse.ArgumentParser(description="Open a task under a brief, with the plan as its body, or make an existing issue that task.")
    parser.add_argument("--brief", required=True, help="the brief's address, https://github.com/OWNER/REPO/issues/NUMBER")
    parser.add_argument("--repo", help="the repo the work will happen in, OWNER/REPO, for a new task")
    parser.add_argument("--title", help="the new task's title")
    parser.add_argument("--adopt", help="the address of an existing issue to make the task, in place of --repo and --title")
    parser.add_argument("--plan", required=True, help="a file that holds the plan")
    parser.add_argument("--evaluated-with", action="append", default=[], metavar="TASK",
                        help="a task of the same brief to evaluate together with this one, as tools/task/order.py says")
    parser.add_argument("--merges-after", action="append", default=[], metavar="TASK",
                        help="a task of the same brief whose pull request has to merge before this one's final eval")
    asked = parser.parse_args()
    brief = re.fullmatch(ISSUE, asked.brief.strip())
    if not brief:
        return refused("--brief must be an issue's address, such as https://github.com/OWNER/REPO/issues/12")
    if bool(asked.adopt) == bool(asked.repo or asked.title) or (not asked.adopt and not (asked.repo and asked.title)):
        return refused("give --repo and --title to open a new task, or --adopt to make an existing issue the task, and not both")
    plan = pathlib.Path(asked.plan).read_text().strip()
    if not plan:
        return refused(f"{asked.plan} is empty")
    if asked.adopt:
        return adopt(asked.adopt.strip(), asked.brief.strip(), brief, plan, asked.evaluated_with, asked.merges_after)
    together, after = asked.evaluated_with, asked.merges_after
    if together or after:
        problem, together, after = eval_order.checked(f"{brief.group(1)}#{brief.group(2)}", "the new task", together, after)
        if problem:
            return refused(problem)
    if mark_planning(brief):
        return 1
    made = gh(f"open a task in {asked.repo}", f"repos/{asked.repo}/issues", method="POST",
              fields=[("title", asked.title), ("body", body_of(asked.brief.strip(), plan, together, after)), ("labels[]", READY)])
    print(made["html_url"])
    worked, problem = act(f"put the task under its brief, {brief.group(1)}#{brief.group(2)}",
                          f"repos/{brief.group(1)}/issues/{brief.group(2)}/sub_issues", fields=[("sub_issue_id", str(made["id"]))],
                          typed=True)
    if not worked:
        print(f"The task is open, but it {problem}. Without that the brief still looks unplanned. Link it by hand.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
