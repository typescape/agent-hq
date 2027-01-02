#!/usr/bin/env python3
"""The lead's tool: says which tasks wait on a role, starts runs, and shows what is running.

  lead.py waiting            list every waiting task and what to do about it
  lead.py start REPO#NUMBER  start the role routes.json names for that task
  lead.py runs               list live and recent runs
  lead.py trouble            list the runs that need looking into
  lead.py output RUN         show the end of a run's output
  lead.py note RUN TEXT      leave a note for a founder on the status page
  lead.py up [--port N] [--no-page] [--no-lead] [--only ROLE,ROLE]
                             serve the status page and run a lead check on a timer
  lead.py ready              check this machine has what the lead and the roles need
  lead.py try-herdr [claude|agy]
                             exercise herdr-core on this machine and print how it answers

Each role's run opens as a terminal in herdr-core, which the Herdr app shows,
so a founder can watch it and answer its questions. The lead's own check runs unseen. It reads labels from
GitHub through gh and writes nothing there. The record of
runs lives under $AGENT_HQ_STATE, by default ~/.agent-hq. A file there named
accounts/NAME.env holds the sign-ins of one agent account, as KEY=VALUE lines.
A run is given the GitHub token of the account it acts as and nothing else.
Exit: 0 done, 1 the request was refused, 2 GitHub refused a read.
"""
import datetime
import difflib
import hashlib
import html
import http.server
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid

HERE = pathlib.Path(__file__).resolve().parent
HQ = HERE.parent.parent
sys.path.insert(0, str(HERE.parent / "lib"))
from github import (act, changed_since, checks_of, closing_references, command_in, comments_since, history_of, issue_facts,  # noqa: E402
                    issue_state, mentions_account, pull_head, pull_heads, pull_state, reach, read_repo, reviews_of, sub_issues_of, threads_of)
import eval_issue  # noqa: E402
import eval_order  # noqa: E402
import herdr as herdr_core  # noqa: E402
import linear  # noqa: E402

STATE = pathlib.Path(os.environ.get("AGENT_HQ_STATE", pathlib.Path.home() / ".agent-hq"))
INTAKE = json.loads((HERE.parent / "linear" / "intake.json").read_text())
LINEAR_WORK = "linear/"
QUEUE = "@queue"
PAUSE = float(os.environ.get("AGENT_HQ_PAUSE", "5"))
API_BILLING = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")
LIVE, DONE, DIED = "live", "finished", "died"


def now():
    return datetime.datetime.now(datetime.timezone.utc)


def stamp(moment=None):
    return (moment or now()).strftime("%Y-%m-%dT%H:%M:%SZ")


def minutes_since(text):
    then = datetime.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
    return int((now() - then).total_seconds() // 60)


def ago(text):
    """Say how long ago a time was, in words a person reads at a glance."""
    minutes = minutes_since(text)
    if minutes < 90:
        return f"{minutes} min ago"
    return f"{minutes // 60} h ago" if minutes < 48 * 60 else f"{minutes // 1440} days ago"


ROLE_LABELS = {name: role["label"] for name, role in json.loads((HERE / "routes.json").read_text())["roles"].items() if role.get("label")}


def label_of(role):
    """Name a role for people. A role with a seat, such as one of two build reviewers, carries its own label in routes.json."""
    return ROLE_LABELS.get(role) or role.replace("-", " ").capitalize()


MOVED = {"from": None, "marks": {}}


def origin_of(work):
    """Return the Linear card a brief was shaped from, or the work itself. A brief keeps its card's sessions and its space in Herdr."""
    path = STATE / "moved.json"
    at = (str(path), path.stat().st_mtime_ns) if path.exists() else (str(path), None)
    if MOVED["from"] != at:
        MOVED.update({"from": at, "marks": load_marks("moved.json") if at[1] else {}})
    return MOVED["marks"].get(work, work)


def space_for(ref, work, title):
    """Name the Herdr space a run belongs in: one for each piece of work, and one for routines that have no task."""
    if ref.startswith("@"):
        return {"id": "hq-queue", "name": "Queue"}
    issue = work.split("/")[-1]
    return {"id": "hq-" + re.sub(r"[^A-Za-z0-9]+", "-", origin_of(work)).strip("-").lower(),
            "name": f"{brief(title, 48)} - {issue}" if title.strip() else issue}


def matches(labels, rule):
    """Say whether a set of labels has every label a rule needs and none it rules out."""
    return all(label in labels for label in rule["has"]) and not any(label in labels for label in rule["lacks"])


def on_hold(item):
    """Say whether a role proposed rejecting this. Nothing starts on it until a founder rejects it or keeps it."""
    return INTAKE["rejection"] in item["labels"]


def ref_of(item):
    return f"{item['repo']}#{item['number']}"


def note_questions(items, config, comments=None):
    """Mark every item of a piece of work in which a role has asked a founder a question.

    A role asks with tools/ask/founder.py, which labels the issue or pull
    request it asks on. The brief, its tasks and their pull requests are one
    piece of work, so each of them gets `asked`, naming where the question is.
    Nothing starts on any of them until a founder answers. `comments` gives the
    question its words, for the panel.
    """
    rule = config.get("founder_question")
    if not rule:
        return
    where = {}
    for item in items:
        if rule["label"] in item["labels"]:
            where.setdefault(item.get("work", ref_of(item)), ref_of(item))
    by_ref = {ref_of(item): item for item in items}
    for item in items:
        if where.get(item.get("work", ref_of(item))):
            item["asked"] = ref_of(item) if rule["label"] in item["labels"] else where[item.get("work", ref_of(item))]
        else:
            item.pop("asked", None)
    for repo, listed in (comments or {}).items():
        for comment in listed:
            item = by_ref.get(f"{repo}#{comment['number']}")
            if item and rule["label"] in item["labels"] and comment["body"].startswith(rule["starts"]):
                item["question"] = comment["body"][len(rule["starts"]):].split(rule["ends"])[0].strip()


def unplanned(item):
    """Say whether a brief is known to have no task under it yet, which is when the planner may start on it.

    A brief with nothing under it has none. A brief with issues under it has
    none only when note_plans read them and found no task among them. A brief
    whose sub-issues were not read, or could not be, never counts as
    unplanned, so a failed read can't start a second planner.
    """
    return not item.get("sub_issues", 0) or item.get("planned") is False


def note_plans(items, config, again=False):
    """Mark each brief the planner could start on with whether a task is under it: `planned` is True, False, or None when GitHub couldn't say.

    A founder often writes a brief with an issue for each repo already under
    it, so a sub-issue alone doesn't make a brief planned. A task does: a
    sub-issue, open or closed, that carries one of the labels in
    `planned_when_a_task_has`. Only a brief that has sub-issues, and labels
    that would otherwise start the planner, is looked at. An open task in the
    list of open issues settles it with no read. Otherwise the brief's
    sub-issues are read from the brief itself, which also names closed ones
    and ones in other repos. A read that fails, or lists fewer than the brief
    says it has, leaves `planned` as None with the reason in `plans_unread`.
    A read that lists more is newer than the list of open issues, and counts.

    `left_out` names the open sub-issues with no plan, once every task is
    closed. `again` reads only the briefs not yet known to be planned.

    A brief that carries the label `still_planning` names is unplanned
    whatever is under it, with no read. tools/task/open.py sets it on the
    brief before it opens a task, and tools/task/planned.py takes it off once
    the planner has opened every task. So a planner that stopped half way is
    started again, and a brief with no label is planned as before.
    """
    labels = set(config.get("planned_when_a_task_has") or [])
    rules = [route for route in config["issue_routes"] if route.get("without_tasks")]
    rules += [rule for loop in config.get("loops", []) for rule in loop["while_any"] if rule.get("without_tasks")]
    if not labels:
        return
    with_an_open_task = {item.get("parent") for item in items if not item["is_pull_request"] and labels & set(item["labels"])}
    for item in items:
        if (item["is_pull_request"] or item["repo"].startswith(LINEAR_WORK) or not item.get("sub_issues")
                or not any(matches(item["labels"], rule) for rule in rules) or (again and item.get("planned"))):
            continue
        item.pop("plans_unread", None)
        item.pop("left_out", None)
        if config.get("still_planning") in item["labels"]:
            item["planned"] = False
            continue
        if ref_of(item) in with_an_open_task:
            item["planned"] = True
            continue
        under, said = sub_issues_of(item["repo"], item["number"])
        if under is None or len(under) < item["sub_issues"]:
            item["planned"] = None
            item["plans_unread"] = said or f"it listed {len(under)} of the {item['sub_issues']} issues under it"
            continue
        tasks = [issue for issue in under if labels & set(issue["labels"])]
        item["planned"] = bool(tasks)
        if tasks and all(task["state"] == "closed" for task in tasks):
            item["left_out"] = sorted(ref_of(issue) for issue in under if issue["state"] == "open" and not labels & set(issue["labels"]))


def route_for(item, config):
    """Return the route routes.json gives an issue or pull request, or None when nobody is to start."""
    if on_hold(item) or item.get("asked"):
        return None
    routes = config["pull_request_routes"] if item["is_pull_request"] else config["issue_routes"]
    for route in routes:
        held = (route.get("without_open_pull_request") and item["has_open_pull_request"]) or (
            route.get("without_tasks") and not unplanned(item)) or (
            route.get("with_threads_to_answer") and not (item.get("threads") or {}).get("to_answer")) or (
            route.get("with_its_task") and not item.get("closes")) or (
            route.get("when_shipped") and not item.get("shipped")) or (
            route.get("when_its_pulls_are_signed_off") and not item.get("eval_due")) or (
            route.get("without_an_eval_issue") and item.get("eval"))
        if matches(item["labels"], route) and not held:
            return route
    return None


def founder_rule(item, config):
    """Return the rule that says what a founder is asked to do about an issue or pull request, or None."""
    kind = "pull request" if item["is_pull_request"] else "issue"
    return next((rule for rule in config["waits_on_a_founder"] if rule["on"] == kind and matches(item["labels"], rule)), None)


def founder_step(item, config):
    """Return what a founder is asked to do about an issue or pull request, in words, or None."""
    rule = founder_rule(item, config)
    return rule["what"] if rule else None


def account_env(name):
    """Read the sign-ins kept on this machine for one account, or nothing if it has no file."""
    path = STATE / "accounts" / f"{name}.env"
    if not path.exists():
        return {}
    pairs = (line.split("=", 1) for line in path.read_text().splitlines() if "=" in line and not line.lstrip().startswith("#"))
    return {key.strip(): value.strip() for key, value in pairs}


def run_sign_ins(account, config):
    """Return the part of an account's sign-ins that a run is given."""
    return {key: value for key, value in account_env(account).items() if key in config["a_run_gets"]}


def situation(route, items):
    """Describe what a timed routine looks at: for each thing it watches, the tasks that match now."""
    issues = [item for item in items if not item["is_pull_request"] and not on_hold(item)]
    return [sorted(f"{item['repo']}#{item['number']}" for item in issues if matches(item["labels"], watch))
            for watch in route["watches"]]


def timed_step(route, items, runs, config):
    """Decide whether a routine that isn't started by one task's label is due. Return its step, or None when it has nothing to do.

    It is due when what it watches has changed since it last ran, and never
    more often than its route allows. A day without a run also makes it due.
    """
    if not any(matches(item["labels"], route["when_any"]) for item in items if not item["is_pull_request"] and not on_hold(item)):
        return None
    ref = f"@{route['id']}"
    step = {"ref": ref, "role": route["role"], "routine": route["routine"], "labels": [], "seen": situation(route, items)}
    mine = [run for run in runs if run["ref"] == ref]
    last = mine[-1] if mine else None
    if config.get("only") and route["role"] not in config["only"]:
        step["action"], step["why"] = "off", "this role is switched off for now"
    elif last and last["status"] == LIVE:
        step["action"], step["why"] = "running", "it is running now"
    elif not last:
        step["action"], step["why"] = "start", "it has not run yet"
    elif minutes_since(last["started_at"]) >= route["at_least_every_minutes"]:
        step["action"], step["why"] = "start", "it has not run for a while"
    elif last.get("settled", step["seen"]) != step["seen"] and minutes_since(last["started_at"]) >= route["at_most_every_minutes"]:
        step["action"], step["why"] = "start", "what it watches has changed since it last ran"
    else:
        return None
    return step


def settle_timed_runs(items, runs, config):
    """Note, for each timed run that has just ended, how things stood afterwards, so its own changes don't start it again."""
    changed = False
    for route in config.get("timed_routes", []):
        mine = [run for run in runs if run["ref"] == f"@{route['id']}"]
        if mine and mine[-1]["status"] != LIVE and "settled" not in mine[-1]:
            mine[-1]["settled"], changed = situation(route, items), True
    if changed:
        save_runs(runs)


def went_well(run):
    return run["status"] == DONE and run.get("exit") == 0 and not run.get("trouble")


def ask_step(item, runs, config):
    """Return the step that answers the comments mentioning an agent on a task, or None when each has been answered.

    A comment counts as answered once a run that was given it ends well.
    """
    ref = f"{item['repo']}#{item['number']}"
    answered = {ask for run in runs if run["ref"] == ref and went_well(run) for ask in run.get("asks", [])}
    for route in config.get("mention_routes", []):
        open_asks = [ask for ask in item.get("asks", []) if ask["mention"] == route["mention"] and ask["id"] not in answered]
        if open_asks and matches(item["labels"], route):
            return {"ref": ref, "role": route["role"], "routine": route["routine"], "labels": sorted(item["labels"]),
                    "asks": [ask["id"] for ask in open_asks], "ask_urls": [ask["url"] for ask in open_asks]}
    return None


def asked_in_a_row(step, runs):
    """Count the runs in a row that were given one of these comments and did not end well."""
    tries = 0
    for run in reversed([run for run in runs if run["ref"] == step["ref"] and run["status"] != LIVE]):
        if not set(run.get("asks", [])) & set(step["asks"]):
            break
        tries += 1
    return tries


def agent_accounts(config):
    return {role["acts_as"] for role in config["roles"].values()}


def from_a_person(comment, config):
    """Say whether a comment was written by a person. An agent's own comments and an app's never start or change anything."""
    return comment["by"] not in agent_accounts(config) and not comment["by"].endswith("[bot]")


def read_comments(repos, config):
    """Read the recent comments of each repo once, for the mentions and the slash commands in them."""
    since = stamp(now() - datetime.timedelta(days=config.get("mention_days", 14)))
    wanted = config.get("mention_routes") or config.get("slash_commands")
    return {repo: comments_since(repo, since) for repo in repos} if wanted else {}


def asks_in(comments, config):
    """Find the comments in which a person mentions an agent account, by task."""
    asks = {}
    for repo, listed in comments.items():
        for name in sorted({route["mention"] for route in config.get("mention_routes", [])}):
            for comment in listed:
                if from_a_person(comment, config) and mentions_account(comment["body"], name):
                    ask = {key: comment[key] for key in ("id", "number", "by", "url", "at")}
                    asks.setdefault(f"{repo}#{comment['number']}", []).append(dict(ask, mention=name))
    return asks


def load_marks(name):
    path = STATE / name
    return json.loads(path.read_text()) if path.exists() else {}


def save_marks(name, marks):
    STATE.mkdir(parents=True, exist_ok=True)
    scratch = STATE / f"{name}.new"
    scratch.write_text(json.dumps(marks, indent=1))
    scratch.replace(STATE / name)


CHECKS_WAIT = {}


def reviewers_signed(rule):
    return ("Both reviewers" if len(rule["seats"]) == 2 else "Every reviewer") + " signed off"


def checks_fix(repo, config):
    """Say how a founder lets the lead read a repo's checks."""
    return (f"The lead reads GitHub as {config['roles']['lead']['acts_as']}. Edit that account's token on GitHub: under Repository "
            f"permissions, set Actions and Commit statuses to Read-only for {repo}. Then run tools/setup --check.")


def read_checks(item, rule):
    """Read the latest commit of a pull request and how its checks stand. Return (commit, what checks_of says)."""
    commit, said = pull_head(item["repo"], item["number"])
    if not commit:
        return None, {"unreadable": f"reading the pull request: {said}", "fix": ""}
    return commit, checks_of(item["repo"], commit, rule["checks"]["passed"])


def hold_for_checks(item, rule, mark, config):
    """Decide what the checks on a fully signed pull request allow. Return (go on, labels to remove, a line to print or None).

    Every check passed, or the commit has none: the sign-off goes on. Some
    still run: it waits, and `item["checks"]` says so for the panel. One
    failed: the pull request goes back to the builder once, with a comment that
    names the failed checks. A commit already sent back for its checks is not
    sent back again. It waits, and shows as a problem, until the check is
    re-run and passes or a new commit arrives. Checks that can't be read hold
    it too, and the problem says how to fix the token. `mark` remembers, for
    one commit, what was said and done, so each is said and done once. It is
    kept through a moment when the commit can't be read.
    """
    ref = ref_of(item)
    commit, found = read_checks(item, rule)
    if commit and mark.get("commit") != commit:
        mark.clear()
        mark["commit"] = commit
    signed = reviewers_signed(rule)

    def once(state, line):
        told, mark["told"] = mark.get("told"), state
        return None if told == state else line

    if "unreadable" in found:
        fix = found.get("fix", checks_fix(item["repo"], config))
        item["checks"] = {"state": "unreadable", "said": found["unreadable"], "fix": fix}
        return False, [], once("unreadable", f"{ref}: {signed.lower()}, and its checks can't be read, so it isn't marked as signed off. "
                                             f"GitHub said: {found['unreadable']}. {fix}".rstrip())
    if found["failed"] and mark.get("sent_back"):
        item["checks"] = {"state": "failed again", "names": found["failed"]}
        return False, [], once("failed again", f"{ref}: {signed.lower()} again, and the commit that was sent back for its checks still fails "
                                               f"them: {', '.join(found['failed'])}. It waits until they pass or a new commit arrives")
    if found["failed"]:
        path = f"repos/{item['repo']}/issues/{item['number']}"
        if not mark.get("commented"):
            names = "\n".join(f"- {name}" for name in found["failed"])
            worked, problem = act(f"comment on {ref}", f"{path}/comments", fields=[("body", (
                f"{signed}, and this pull request still can't count as signed off, because checks failed on commit {commit[:7]}:\n\n"
                f"{names}\n\nA sign-off stands only on a commit whose checks have all passed. This goes back to the builder to fix them. "
                "A check that failed for a reason outside this change is re-run until it passes, and the builder says so here."))])
            if not worked:
                return False, [], problem
            mark["commented"] = True
        worked, problem = act(f"set labels on {ref}", f"{path}/labels", fields=[("labels[]", rule["cleared_by"])])
        if not worked:
            return False, [], problem
        mark["sent_back"] = True
        item["labels"] = set(item["labels"]) | {rule["cleared_by"]}
        gone = [label for label in rule["seats"] + rule.get("follows", []) if label in item["labels"]]
        return False, gone, f"{ref}: {signed.lower()}, and its checks failed ({', '.join(found['failed'])}), so it went back to the builder"
    if found["running"]:
        item["checks"] = {"state": "running", "names": found["running"]}
        CHECKS_WAIT[ref] = (item["repo"], commit)
        return False, [], once("running", f"{ref}: {signed.lower()}, and it waits for its checks: {len(found['running'])} still running")
    return True, [], None


def threads_fix(repo, config):
    """Say how a founder lets the lead read a repo's review threads."""
    return (f"The lead reads GitHub as {config['roles']['lead']['acts_as']}. Edit that account's token on GitHub: under Repository "
            f"permissions, set Pull requests to Read and write for {repo}. Then run tools/setup --check.")


def count_of(number, word="review thread"):
    return f"{number} {word}{'' if number == 1 else 's'}"


def hold_for_threads(item, rule, mark, config):
    """Say whether a fully signed pull request has no review thread left open. Return (go on, a line to print or None).

    A review thread is an inline comment on the code and the replies under it.
    Every thread has to be resolved on purpose, one GitHub marks outdated
    included, before the sign-off stands. While some are open, `item["threads"]`
    counts them for the panel and for the route that starts the builder to
    answer and resolve them, with the sign-offs left on. `waiting` names each
    thread the builder is to answer with the last comment in it, so a thread
    that has moved on since a run reads as new work. A thread a person
    opened that an agent has answered waits for that person and starts
    nobody. Threads that can't be read hold the sign-off too.
    """
    ref, signed = ref_of(item), reviewers_signed(rule)
    found = threads_of(item["repo"], item["number"])

    def once(state, line):
        told, mark["threads"] = mark.get("threads"), state
        return None if told == state else line

    if "unreadable" in found:
        item["threads"] = {"state": "unreadable", "said": found["unreadable"]}
        return False, once("unreadable", f"{ref}: {signed.lower()}, and its review threads can't be read, so it isn't marked as signed off. "
                                         f"GitHub said: {found['unreadable']}. {threads_fix(item['repo'], config)}")
    still = [thread for thread in found["threads"] if not thread["resolved"]]
    if not still:
        mark.pop("threads", None)
        return True, None
    yours = [thread for thread in still if from_a_person({"by": thread["by"]}, config) and not from_a_person({"by": thread["last_by"]}, config)]
    item["threads"] = {"state": "open", "open": len(still), "yours": len(yours), "to_answer": len(still) - len(yours),
                       "waiting": sorted(f"{thread['id']}:{thread.get('last_id', '')}" for thread in still if thread not in yours)}
    waits = " and ".join(part for part in (f"{len(still) - len(yours)} for the builder to answer and resolve" if len(still) > len(yours) else "",
                                           f"{len(yours)} for the person who opened {'it' if len(yours) == 1 else 'them'}" if yours else "") if part)
    return False, once(f"{len(still)}/{len(yours)}", f"{ref}: {signed.lower()}, and {count_of(len(still))} "
                                                   f"{'is' if len(still) == 1 else 'are'} still open, so it isn't marked as signed off. It waits: {waits}")


def settle_sign_offs(items, config):
    """Keep the label that says every reviewer has signed off true to the reviewers' own labels. Return a line for each change.

    Each build reviewer sets the label of its own seat. The label a founder
    waits for is set here once every seat has signed, every check on the
    pull request's latest commit has finished and passed, as hold_for_checks
    says, and no review thread is left open, as hold_for_threads says. It is
    taken off when a seat is missing. A pull request sent back for
    changes loses every sign-off, so each reviewer looks again after the fix.
    What follows the sign-offs, such as the result of the final eval, comes
    off with them. One a founder has approved is left as it is.
    """
    rule, said = config.get("sign_off"), []
    checked = bool(rule and (rule.get("checks") or rule.get("threads")))
    open_refs = {ref_of(item) for item in items}
    before = load_marks("checks.json") if checked else {}
    marks = {ref: dict(mark) for ref, mark in before.items() if ref in open_refs}
    CHECKS_WAIT.clear()
    for item in items if rule else []:
        item.pop("checks", None)
        item.pop("threads", None)
        kind = "pull request" if item["is_pull_request"] else "issue"
        if kind != rule["on"] or rule["of"] not in item["labels"] or rule["settled_by"] in item["labels"]:
            continue
        ref, labels = f"{item['repo']}#{item['number']}", set(item["labels"])
        follows = [label for label in rule.get("follows", []) if label in labels]
        line = None
        if rule["cleared_by"] in labels:
            add, remove = [], [label for label in rule["seats"] + [rule["all"]] if label in labels] + follows
            line = "sent back, so every sign-off came off"
        elif all(seat in labels for seat in rule["seats"]):
            add, remove = ([] if rule["all"] in labels else [rule["all"]]), []
            line = "every reviewer has signed off"
            if add and checked:
                go_on, mark = True, marks.setdefault(ref, {})
                if rule.get("checks"):
                    go_on, remove, told = hold_for_checks(item, rule, mark, config)
                    labels = set(item["labels"])
                    if told:
                        said.append(told)
                if rule.get("threads") and rule["cleared_by"] not in labels:
                    resolved, told = hold_for_threads(item, rule, mark, config)
                    go_on = go_on and resolved
                    if told:
                        said.append(told)
                if not go_on:
                    add, line = [], None
        else:
            add, remove = [], ([rule["all"]] if rule["all"] in labels else []) + follows
            line = "a sign-off is missing, so it no longer counts as signed off"
        if add:
            worked, problem = act(f"set labels on {ref}", f"repos/{item['repo']}/issues/{item['number']}/labels",
                                  fields=[("labels[]", label) for label in add])
            if not worked:
                said.append(problem)
                continue
        for label in remove:
            act(f"remove {label} from {ref}", f"repos/{item['repo']}/issues/{item['number']}/labels/{label}", method="DELETE")
        if add or remove:
            item["labels"] = (labels | set(add)) - set(remove)
            if line:
                said.append(f"{ref}: {line}")
    if checked and marks != before:
        save_marks("checks.json", marks)
    return said


def send_back_without_a_task(items, config):
    """Send a pull request in review back to the builder once when its description doesn't say which task it closes. Return a line for each.

    The tool joins a pull request to its task, its brief and its group by the
    first issue its description says it closes. Without that line the pull
    request isn't held with its group, its task isn't closed after the merge,
    and the brief never closes. So code review doesn't start on it, and it
    goes back with a comment that says what to add, which starts the
    builder's "Fix". A pull request that comes back without the line is not
    sent back a second time: it waits, and shows under Problems.
    `unlinked.json` remembers which were sent back, until the line is there.
    """
    rule, said = config.get("names_its_task"), []
    if not rule:
        return said
    before = load_marks("unlinked.json")
    marks = {}
    for item in items:
        item.pop("unlinked", None)
        if not item["is_pull_request"] or rule["of"] not in item["labels"] or item.get("closes"):
            continue
        ref = ref_of(item)
        mark = marks[ref] = dict(before.get(ref) or {})
        if any(label in item["labels"] for label in rule["lacks"]) or on_hold(item) or item.get("asked"):
            continue
        if mark.get("sent_back"):
            item["unlinked"] = True
            if not mark.get("told"):
                mark["told"] = True
                said.append(f"{ref}: it came back without a line that says which task it closes, so code review still waits. It isn't sent back again")
            continue
        path = f"repos/{item['repo']}/issues/{item['number']}"
        if not mark.get("commented"):
            worked, problem = act(f"comment on {ref}", f"{path}/comments", fields=[("body", rule["says"])])
            if not worked:
                said.append(problem)
                continue
            mark["commented"] = True
        worked, problem = act(f"set labels on {ref}", f"{path}/labels", fields=[("labels[]", rule["sent_back_with"])])
        if not worked:
            said.append(problem)
            continue
        mark["sent_back"] = True
        item["labels"] = set(item["labels"]) | {rule["sent_back_with"]}
        said.append(f"{ref}: its description doesn't say which task it closes, so it went back to the builder before code review")
    if marks != before:
        save_marks("unlinked.json", marks)
    return said


def check_problems(items, config):
    """List what the tool couldn't read and a person has to look at, as (item, what is wrong): a pull request's checks or review threads, and the issues under a brief."""
    found = []
    for item in items:
        checks = item.get("checks") or {}
        if checks.get("state") == "unreadable":
            found.append((item, f"Its checks can't be read, so it can't count as signed off. GitHub said: {checks['said']}. {checks['fix']}".rstrip()))
        elif checks.get("state") == "failed again":
            found.append((item, f"It was sent back for failed checks, came back signed off on the same commit, and they still fail: "
                                f"{', '.join(checks['names'])}. Re-run them on GitHub, or have the builder push a fix."))
        if (item.get("threads") or {}).get("state") == "unreadable":
            found.append((item, f"Its review threads can't be read, so it can't count as signed off. GitHub said: {item['threads']['said']}. "
                                f"{threads_fix(item['repo'], config)}"))
        if item.get("order_unread"):
            found.append((item, f"Its final eval is held, because a task it depends on can't be read: {item['order_unread']}. "
                                f"The lead reads GitHub as {config['roles']['lead']['acts_as']}, which has to be able to read every task of a brief."))
        if item.get("unlinked"):
            found.append((item, "Its description doesn't say which task it closes, so code review doesn't start. It was sent back to the builder once "
                                "and came back without the line. Add `Closes` and the task to its description on GitHub."))
        if item.get("order_lost"):
            found.append((item, "Its section on how its final eval runs was there and is gone from its body, so every final eval of its brief "
                                "is held. Have the planner set it again with tools/task/order.py, or comment /retry on it to go on without it."))
        if item.get("eval_unread"):
            found.append((item, f"Its group can't be read, so its pull requests wait and the evaluator isn't started: {item['eval_unread']}. "
                                "Have the planner revise it with tools/eval/open.py --revise."))
        if item.get("plans_unread"):
            found.append((item, f"The issues under it can't be read, so the planner isn't started on it. GitHub said: {item['plans_unread']}. "
                                f"The lead reads GitHub as {config['roles']['lead']['acts_as']}, which has to be able to read every issue under a brief."))
    return found


def tidy_after_merges(items, config):
    """Close the task of each pull request a founder has merged, where the merge did not close it. Return a line for each.

    GitHub closes an issue by itself only when the merge goes into the default
    branch. A task left open with no pull request would look as if it still
    needed building. Pull requests are remembered while they are open, and
    looked up once when they are gone. A pull request a build reviewer ran on
    counts as remembered too, so one merged while this tool was stopped is
    still found.
    """
    rule, said = config.get("after_a_merge"), []
    if not rule:
        return said
    marks = load_marks("pulls.json")
    recent = stamp(now() - datetime.timedelta(days=rule["look_back_days"]))
    known = {ref: seen for ref, seen in marks.get("open", {}).items() if seen >= recent}
    settled = {ref: seen for ref, seen in marks.get("settled", {}).items() if seen >= recent}
    open_refs = {f"{item['repo']}#{item['number']}": item for item in items}
    for ref, item in open_refs.items():
        if item["is_pull_request"] and rule["of"] in item["labels"]:
            known[ref] = stamp()
    for run in load_runs():
        if run["role"] in rule["reviewed_by"] and run["started_at"] >= recent and run["ref"] not in settled:
            known.setdefault(run["ref"], run["started_at"])
    for ref in [ref for ref in known if ref not in open_refs]:
        repo, number = ref.rsplit("#", 1)
        state = pull_state(repo, number)
        if state is None or state["open"]:
            continue
        del known[ref]
        settled[ref] = stamp()
        for closed_repo, closed_number in state["closes"] if state["merged"] else []:
            task = open_refs.get(f"{closed_repo}#{closed_number}")
            if not task or task["is_pull_request"]:
                continue
            worked, problem = act(f"close {closed_repo}#{closed_number}", f"repos/{closed_repo}/issues/{closed_number}", method="PATCH",
                                  fields=[("state", "closed"), ("state_reason", "completed")])
            if worked:
                items.remove(task)
            said.append(f"{ref} was merged, so its task {closed_repo}#{closed_number} is closed" if worked else problem)
    if {"open": known, "settled": settled} != marks:
        save_marks("pulls.json", {"open": known, "settled": settled})
    return said


AGAIN, LASTS, PERSON = "read again on the next look", "lasts until something changes", "waits for a person"


def saw_of(item):
    """What close_shipped_briefs last read a brief by: when any of it changes, the brief is read again."""
    return [item["sub_issues"], item.get("sub_issues_done", 0), sorted(item["labels"])]


def note_shipped(items, config):
    """Mark each brief whose tasks have all shipped and that waits for the feature owner's check, from what close_shipped_briefs last found.

    It reads nothing from GitHub, so the routes can see it before anything is
    started. A brief that changed since then isn't marked until it is read again.
    """
    rule = config.get("when_every_task_has_shipped") or {}
    marks = load_marks("briefs.json") if rule.get("accepted_by") else {}
    for item in items:
        mark = marks.get(ref_of(item))
        if mark and mark.get("ready") and not item["is_pull_request"] and item.get("sub_issues") and mark.get("saw") == saw_of(item):
            item["shipped"] = True
        else:
            item.pop("shipped", None)


def shipped_under(ref, rule, planned=(), evals=None):
    """Read a brief and its tasks by themselves, and say whether every task has shipped.

    `evals` is the label of an eval issue. An eval issue has no pull request
    of its own: the lead closes it as completed once its pull requests have
    merged, and that is how it ships.

    `planned` lists the labels that make an issue under a brief a task. A
    brief with no task under it has not been planned, so nothing has shipped
    and nothing is to be said: an issue a founder put under it and closed
    earlier is not its work.

    Return (tasks, None, AGAIN) when it has, where each task comes with the
    merged pull requests that say they close it. Otherwise return (None, why
    not, how long that reason holds). It holds AGAIN when the next look may
    find otherwise, LASTS until the brief or its tasks change, or PERSON when
    it waits for a person to do something, such as for a task closed by
    hand. A reason of None means the brief is no longer what the list said, and nothing is to
    be said about it. Nothing here trusts the list of open issues: the brief,
    its history, the tasks under it and each task's history are each read
    from GitHub directly, so a list that came back short closes nothing.
    """
    repo, number = ref.rsplit("#", 1)
    brief_now, said = issue_facts(repo, number)
    if not brief_now:
        return None, f"it can't be read. GitHub said: {said}", AGAIN
    if brief_now["state"] != "open" or rule["of"] not in brief_now["labels"]:
        return None, None, AGAIN
    held = [label for label in rule["held_by"] if label in brief_now["labels"]]
    if held:
        return None, f"it carries {held[0]}, so it waits for a founder", LASTS
    past, said = history_of(repo, number)
    if past is None:
        return None, f"its history can't be read. GitHub said: {said}", AGAIN
    if past["reopened"]:
        return None, "it was closed before and a person reopened it, so a person closes it", PERSON
    tasks, said = sub_issues_of(repo, number)
    if tasks is None:
        return None, f"its tasks can't be read. GitHub said: {said}", AGAIN
    if not tasks or len(tasks) != brief_now["sub_issues"]:
        return None, f"GitHub listed {len(tasks)} of its {brief_now['sub_issues']} tasks", AGAIN
    if planned and not any(set(planned) & set(task["labels"]) for task in tasks):
        return None, None, LASTS
    shipped = []
    for task in tasks:
        name = ref_of(task)
        if task["state"] != "closed":
            return None, f"its task {name} is open", AGAIN
        if task["state_reason"] != rule["shipped"]:
            return None, f"its task {name} was closed as {(task['state_reason'] or 'nothing').replace('_', ' ')}, which is not shipped", PERSON
        if evals and evals in task["labels"]:
            shipped.append((name, None))
            continue
        past, said = history_of(task["repo"], task["number"])
        if past is None:
            return None, f"the history of its task {name} can't be read. GitHub said: {said}", AGAIN
        closing = [pull for pull in past["pulls"] if name in pull["closes"]]
        still = [pull["ref"] for pull in closing if pull["open"]]
        if still:
            return None, f"{still[0]}, which closes its task {name}, is still open", AGAIN
        merged = [pull["ref"] for pull in closing if pull["merged"]]
        if not merged:
            return None, f"no merged pull request says it closes its task {name}, so that task was closed by hand", PERSON
        shipped.append((name, merged))
    return shipped, None, AGAIN


def shipped_words(shipped, rule):
    """Write the comment the tool leaves on a brief it closes: what shipped, by which pull request, and how to undo the close."""
    lines = [f"- {task}, the eval, was closed once the pull requests it covers had merged." if pulls is None else
             f"- {task} was closed by {' and '.join(pulls)}, which {'was' if len(pulls) == 1 else 'were'} merged." for task, pulls in shipped]
    return "\n\n".join([rule["says"], "\n".join(lines), rule["then"]])


def close_shipped_briefs(items, config):
    """Close each brief whose tasks have all shipped, with a comment that says so. Return a line for each, and for each brief left open.

    Nothing else closes a brief, and a role's session, its terminal and its
    space in Herdr last until the brief is closed. A brief is closed when:

    - it has at least one task, and every task is closed as completed;
    - a merged pull request says it closes each task, so none was closed by hand;
    - no pull request of the work is open, and no run on it is live;
    - the planner's run that opened the tasks did not end badly, as far as
      this machine's record of runs knows, so no task is missing;
    - no question for a founder and no proposed rejection is on it;
    - it was never reopened. A brief a person reopened is theirs to close.

    The list of open issues only says which briefs are worth a look. Before
    anything is written, shipped_under reads the brief and its tasks by
    themselves. The comment is written once: `briefs.json` remembers it if
    the close that follows is refused. A brief that is left open for a
    reason that lasts is read again only when its tasks or labels change, or
    after a while, and the reason is printed once.

    An issue under the brief that the planner left out, open and with no
    plan, keeps the brief open. Once every task is closed and nothing of the
    work is still going, note_plans names those issues in `left_out`, and
    that is said once as well. What was said is remembered through a look
    in which the issues couldn't be read.

    A brief with no task under it is left alone, whatever is closed under
    it: it has not been planned yet. Neither is a brief whose planner hasn't
    said that every task is open, by the label `still_planning` names.

    With `accepted_by` in the rule, a brief whose tasks have all shipped is
    closed only once it carries that label, which the feature owner sets when
    what shipped meets the brief. Until then `shipped` on the brief starts the
    feature owner's "Accept", and that is said once. A reason that waits for
    a person, such as a task closed as not planned, goes in `stays_open`, so
    the page and the panel list the brief for the founders.
    """
    rule, said = config.get("when_every_task_has_shipped"), []
    if not rule:
        return said
    before, marks, runs = load_marks("briefs.json"), {}, load_runs()
    for item in list(items):
        ref = ref_of(item)
        item.pop("stays_open", None)
        if item["is_pull_request"] or rule["of"] not in item["labels"] or item["repo"].startswith(LINEAR_WORK) or not item.get("sub_issues"):
            continue
        if item.get("planned") is False or config.get("still_planning") in item["labels"]:
            continue
        mark = dict(before.get(ref) or {})
        busy = item.get("asked") or any(other["is_pull_request"] and other.get("work") == ref for other in items) or any(
            run["status"] == LIVE and origin_of(run.get("work") or run["ref"]) == origin_of(ref) for run in runs)
        if item.get("sub_issues_done", 0) < item["sub_issues"]:
            left = item.get("left_out")
            if left and not busy:
                why = (f"{' and '.join(left)} under it {'is' if len(left) == 1 else 'are'} open and {'was' if len(left) == 1 else 'were'} never planned, "
                       f"so a person decides what becomes of {'it' if len(left) == 1 else 'them'}")
                if why != mark.get("why"):
                    said.append(f"{ref}: every task under it is closed, and it stays open because {why}")
                marks[ref] = dict(mark, why=why, saw=None, read_at=stamp(), person=True, ready=False)
                item["stays_open"] = why
            elif mark and (busy or item.get("plans_unread")):
                marks[ref] = mark
            continue
        marks[ref] = mark
        if busy:
            continue
        saw = saw_of(item)
        plans = [run for run in runs if run["ref"] == ref and (run["role"], run["routine"]) == (rule["planned_by"]["role"], rule["planned_by"]["routine"])]
        if plans and not went_well(plans[-1]):
            shipped, why, lasts = None, "the planner's run that opened its tasks ended badly, so a task may be missing", AGAIN
            person = True
        elif mark.get("saw") == saw and minutes_since(mark["read_at"]) < rule["look_again_minutes"]:
            if mark.get("ready"):
                item["shipped"] = True
            elif mark.get("person") and mark.get("why"):
                item["stays_open"] = mark["why"]
            continue
        else:
            shipped, why, lasts = shipped_under(ref, rule, config.get("planned_when_a_task_has") or (), (config.get("evals") or {}).get("label"))
            person = lasts == PERSON
        if not shipped:
            told = mark.get("why")
            mark.update(why=why, saw=saw if lasts != AGAIN else None, read_at=stamp(), person=person, ready=False)
            if person and why:
                item["stays_open"] = why
            if why and why != told:
                said.append(f"{ref}: every task under it is closed, and it stays open because {why}")
            continue
        if rule.get("accepted_by") and rule["accepted_by"] not in item["labels"]:
            item["shipped"] = True
            if not mark.get("ready"):
                said.append(f"{ref}: every task under it has shipped, so the feature owner checks what shipped against it before it is closed")
            mark.update(ready=True, why=None, person=False, saw=saw, read_at=stamp())
            continue
        path = f"repos/{item['repo']}/issues/{item['number']}"
        if not mark.get("commented"):
            worked, problem = act(f"comment on {ref}", f"{path}/comments", fields=[("body", shipped_words(shipped, rule))])
            if not worked:
                said.append(problem)
                continue
            mark["commented"] = True
        worked, problem = act(f"close {ref}", path, method="PATCH", fields=[("state", "closed"), ("state_reason", rule["shipped"])])
        if worked:
            items.remove(item)
            del marks[ref]
        said.append(f"every task under {ref} has shipped, so it is closed: {', '.join(task for task, _ in shipped)}" if worked else problem)
    if marks != before:
        save_marks("briefs.json", marks)
    return said


def read_reviews(items, config):
    """Read, for each open pull request the roles work on, its latest commit and each person's latest verdict on it."""
    rule = config.get("review_commands")
    wanted = [item for item in items if rule and item["is_pull_request"] and rule["of"] in item["labels"]]
    heads = {repo: pull_heads(repo) for repo in sorted({item["repo"] for item in wanted})}
    found = {}
    for item in wanted:
        latest = {}
        for review in reviews_of(item["repo"], item["number"]):
            if review["state"] in rule["states"] and from_a_person(review, config):
                latest[review["by"]] = review
        found[f"{item['repo']}#{item['number']}"] = {"head": heads[item["repo"]].get(item["number"]),
                                                    "reviews": sorted(latest.values(), key=lambda review: review["at"])}
    return found


def take_off(item, labels, ref):
    """Remove each of these labels that the item carries, on GitHub and in hand. Return what GitHub refused, or "" when nothing was."""
    for label in [label for label in labels if label in item["labels"]]:
        worked, problem = act(f"remove {label} from {ref}", f"repos/{item['repo']}/issues/{item['number']}/labels/{label}", method="DELETE")
        if not worked:
            return problem
        item["labels"] = set(item["labels"]) - {label}
    return ""


def obey_reviews(items, reviews, config):
    """Treat a person's review on a pull request as the slash command it stands for, and return a line for each one obeyed.

    Approving a pull request in GitHub counts as /approve, and requesting
    changes as /changes. Only a person's latest review counts, and only while
    it covers the pull request's latest commit. An approval given before the
    reviewers have signed off waits, and takes effect once they have.
    """
    rule, said = config.get("review_commands"), []
    done = load_marks("commands.json")
    by_ref = {f"{item['repo']}#{item['number']}": item for item in items}
    for ref, facts in reviews.items() if rule else []:
        item = by_ref.get(ref)
        for review in facts["reviews"] if item else []:
            key, command = f"review-{review['id']}", rule["states"][review["state"]]
            if key in done or review["commit"] != facts["head"]:
                continue
            found = next((r for r in config.get("slash_commands", []) if r["command"] == command and r.get("on") == "pull request"
                          and matches(item["labels"], r)), None)
            if not found:
                continue
            worked, problem = act(f"set labels on {ref}", f"repos/{item['repo']}/issues/{item['number']}/labels",
                                  fields=[("labels[]", label) for label in found["add"]])
            if not worked:
                said.append(problem)
                continue
            item["labels"] = set(item["labels"]) | set(found["add"])
            problem = take_off(item, found["remove"], ref)
            if problem:
                said.append(f"{review['by']}'s review on {ref} counts as /{command}, and it is tried again on the next look: {problem}")
                continue
            done[key] = stamp()
            said.append(f"{review['by']}'s review on {ref} counts as /{command}: done")
    if said:
        save_marks("commands.json", done)
    return said


def obey_commands(items, comments, config):
    """Carry out each new slash command a person wrote as a comment, and return a line for each one obeyed.

    A command sets or removes labels, exactly as its rule in routes.json says,
    or lets a stuck step try again. The comment gets a thumbs-up when it was
    done, and a confused face with a short reply when it does not apply. A
    word that is nearly a command, such as /approved, gets the same face and a
    reply naming the command it is close to, so a slip is never met with silence.
    Labels are changed on the items in hand too, so the next decision sees them.
    """
    rules = config.get("slash_commands", [])
    names = {rule["command"] for rule in rules}
    done, said = load_marks("commands.json"), []
    by_ref = {f"{item['repo']}#{item['number']}": item for item in items}
    for repo, listed in comments.items():
        for comment in listed:
            name, key = command_in(comment["body"]), str(comment["id"])
            if not name or key in done or not from_a_person(comment, config):
                continue
            ref = f"{repo}#{comment['number']}"
            done[key] = stamp()
            if name not in names:
                near = difflib.get_close_matches(name, sorted(names), n=1, cutoff=0.7)
                if near and not comment["reacted"] and ref in by_ref:
                    problem = f"`/{name}` isn't a command, so nothing changed. Did you mean `/{near[0]}`? Comment it to go on."
                    act(f"react to a comment on {ref}", f"repos/{repo}/issues/comments/{comment['id']}/reactions", fields=[("content", "confused")])
                    act(f"reply on {ref}", f"repos/{repo}/issues/{comment['number']}/comments", fields=[("body", problem)])
                    said.append(f"/{name} on {ref} by {comment['by']}: {problem}")
                continue
            if comment["reacted"] or ref not in by_ref:
                continue
            item = by_ref[ref]
            kind = "pull request" if item["is_pull_request"] else "issue"
            mine = [rule for rule in rules if rule["command"] == name]
            rule = next((r for r in mine if r.get("retries") or (r["on"] == kind and matches(item["labels"], r))), None)
            problem = ""
            if rule and rule.get("retries"):
                stuck = any(step["ref"] == ref and step["action"] == "stuck"
                            for step in decide(items, load_runs(), config, load_marks("retries.json")))
                lost = item.pop("order_lost", None)
                if lost:
                    save_marks("orders.json", {key: mark for key, mark in load_marks("orders.json").items() if key != ref})
                if stuck:
                    save_marks("retries.json", dict(load_marks("retries.json"), **{ref: stamp()}))
                elif not lost:
                    rule, problem = None, "Nothing here is stuck."
            elif rule:
                worked, problem = (act(f"set labels on {ref}", f"repos/{repo}/issues/{comment['number']}/labels",
                                       fields=[("labels[]", label) for label in rule["add"]]) if rule["add"] else (True, ""))
                if worked and rule.get("close"):
                    worked, problem = act(f"close {ref}", f"repos/{repo}/issues/{comment['number']}", method="PATCH",
                                          fields=[("state", "closed"), ("state_reason", rule["close"])])
                if worked:
                    item["labels"] = set(item["labels"]) | set(rule["add"])
                    problem = take_off(item, rule["remove"], ref)
                    worked = not problem
                if worked and rule.get("starts_afresh"):
                    work = item.get("work", ref)
                    save_marks("retries.json", dict(load_marks("retries.json"), **{ref_of(other): stamp() for other in items
                                                                                  if other.get("work", ref_of(other)) == work}))
                if worked:
                    if rule.get("close"):
                        items.remove(item)
                        del by_ref[ref]
                else:
                    rule = None
            else:
                problem = f"`/{name}` doesn't apply here as the labels stand. It works on " + ", or on ".join(r["where"] for r in mine) + "."
                if item.get("asked") and any(r.get("starts_afresh") for r in mine):
                    problem += f" The question that holds this is on {item['asked']}. Answer it there."
            act(f"react to a comment on {ref}", f"repos/{repo}/issues/comments/{comment['id']}/reactions",
                fields=[("content", "+1" if rule else "confused")])
            if not rule:
                act(f"reply on {ref}", f"repos/{repo}/issues/{comment['number']}/comments", fields=[("body", problem)])
            said.append(f"/{name} on {ref} by {comment['by']}: {'done' if rule else problem}")
    if said or len(done) != len(load_marks("commands.json")):
        recent = stamp(now() - datetime.timedelta(days=config.get("mention_days", 14) + 7))
        save_marks("commands.json", {key: when for key, when in done.items() if when >= recent})
    return said


def how_it_ended(run):
    if run["status"] == DIED:
        return "the run died without finishing"
    return run.get("trouble") or f"the run ended with exit {run.get('exit')}"


def trouble(decisions, runs):
    """List what needs looking into, as (run, what happened): each stuck step's last run, and each failed run nothing will retry."""
    found = {}
    coming = {step["ref"] for step in decisions if step["action"] in ("start", "running", "queued")}
    last = {}
    for run in runs:
        if run["status"] != LIVE:
            last[run["ref"]] = run
    for ref, run in last.items():
        if not went_well(run) and ref not in coming:
            found[run["id"]] = (run, how_it_ended(run))
    for step in decisions:
        if step["action"] == "stuck" and step["ref"] in last:
            found[last[step["ref"]]["id"]] = (last[step["ref"]], step["why"])
    return [found[key] for key in sorted(found)]


def note_on(run_id):
    path = STATE / "notes" / f"{run_id}.txt"
    return path.read_text().strip() if path.exists() else ""


def tries_in_a_row(step, runs):
    """Count how many times in a row this same step has just run on this task without moving it on.

    Only the task's most recent runs count, back to the last run that was a
    different step. A brief that goes to review, is revised, and comes back
    for review is on a new round, not a second failed try.
    """
    tries = 0
    for run in reversed([run for run in runs if run["ref"] == step["ref"] and run["status"] != LIVE]):
        if (run["role"], run["routine"], run["labels"]) != (step["role"], step["routine"], step["labels"]):
            break
        tries += 1
    return tries


def verdicts_in_a_row(step, runs):
    """Count the runs in a row of an eval that left its verdict line as it stands now.

    An eval issue's labels don't change when a run ends well: the run moves
    the verdict line instead, and the labels go on its pull requests. So a
    run that posted counts as progress, and only runs that left the line as
    it was count toward a stuck step.
    """
    tries = 0
    for run in reversed([run for run in runs if run["ref"] == step["ref"] and run["status"] != LIVE]):
        if (run["role"], run["routine"]) != (step["role"], step["routine"]) or run.get("verdict", "") != step["verdict"]:
            break
        tries += 1
    return tries


def threads_in_a_row(step, runs):
    """Count the runs in a row that were given one of these review threads as it stands now, and left it that way.

    A thread is named with the last comment in it. A run that answered a
    thread which a person has since written in again doesn't count, because
    that is a new turn of the conversation and not a failed try.
    """
    tries = 0
    for run in reversed([run for run in runs if run["ref"] == step["ref"] and run["status"] != LIVE]):
        if (run["role"], run["routine"]) != (step["role"], step["routine"]) or not set(run.get("threads", [])) & set(step["threads"]):
            break
        tries += 1
    return tries


ORDERS = {"read": {}, "look": {}, "unread": {}}


def short_ref(ref):
    return ref.split("/")[-1]


def eval_route(item, config):
    """Return the route's `with_its_work` rule when this pull request's next step is a final eval that waits for its work, or None."""
    route = route_for(item, config) if item["is_pull_request"] else None
    return route.get("with_its_work") if route else None


def order_facts(ref, items):
    """Return what is known of an issue named in a section, or None.

    An open task in the list of open issues comes first. Then what this look
    read, and then a task read earlier as closed and shipped.
    """
    return (next((item for item in items if ref_of(item) == ref and not item["is_pull_request"]), None)
            or ORDERS["look"].get(ref) or ORDERS["read"].get(ref))


def order_reach(pull, items):
    """Walk the tasks a pull request's final eval depends on, from what is known now. Return eval_order.walk's (orders, group, after, missing).

    Only the tasks named from the group are reached, so a brief costs nothing
    beyond the list of open issues unless a named task is missing from it.
    """
    known = {ref_of(item): item["eval_order"] for item in items
             if not item["is_pull_request"] and item.get("work") == pull.get("work") and "eval_order" in item}

    def look(ref):
        facts = order_facts(ref, items)
        return (facts is not None, (facts or {}).get("eval_order"))

    return eval_order.walk(pull.get("closes"), known, look)


def note_lost_orders(items):
    """Remember which open tasks carry a section on how their final eval runs, and mark each that carried one and has lost it.

    A planner who rewrites a task's body from its plan can drop the section,
    and a body with no section reads the same as one that never had it. So
    the tool keeps, in `orders.json`, each open task of a brief seen with a
    section. A task seen with one before and without one now gets
    `order_lost`, which holds every final eval of its brief until the section
    is back, or a founder comments /retry on the task to let it go. A task
    that is no longer open is forgotten.
    """
    before = load_marks("orders.json")
    marks = {}
    for item in items:
        item.pop("order_lost", None)
        ref = ref_of(item)
        if item["is_pull_request"] or item.get("work", ref) == ref:
            continue
        if "eval_order" in item:
            marks[ref] = {"brief": item["work"]}
        elif ref in before:
            marks[ref] = before[ref]
            item["order_lost"] = True
    if marks != before:
        save_marks("orders.json", marks)


def note_eval_orders(items, config):
    """Read the issues a waiting final eval depends on that the list of open issues doesn't hold, such as a task that merged first.

    Only a pull request whose next step is a final eval is looked at, and only
    when its brief declares how its final evals run. What a look reads is
    kept for that look. A task read as closed as completed, with a section
    that reads or none, is kept for as long as the tool runs, because nothing
    about it can change what it holds. A task in the list of open issues is
    never taken from what was kept, and is dropped from it. A read that fails
    is tried again on the next look, and `order_unread` on the pull request
    says why, for the panel.
    """
    ORDERS["look"].clear()
    for item in items:
        if not item["is_pull_request"]:
            ORDERS["read"].pop(ref_of(item), None)
    note_lost_orders(items)
    note_evals(items, config)
    for item in items:
        item.pop("order_unread", None)
        if not eval_route(item, config) or not item.get("closes") or not declared(item, items):
            continue
        tried = set()
        while True:
            missing = [ref for ref in order_reach(item, items)[3] if ref not in tried]
            if not missing:
                break
            tried.add(missing[0])
            look_up(missing[0])
        unread = sorted(ref for ref in order_reach(item, items)[3] if ref in ORDERS["unread"])
        if unread:
            item["order_unread"] = f"{short_ref(unread[0])} can't be read. GitHub said: {ORDERS['unread'][unread[0]]}"


def look_up(ref):
    """Read one issue that the list of open issues doesn't hold, for this look. A task closed as completed is kept for as long as the tool runs.

    A read that fails is kept in ORDERS["unread"] with what GitHub said, and
    tried again on the next look.
    """
    repo, number = ref.rsplit("#", 1)
    found, said = issue_facts(repo, number)
    if found is None:
        ORDERS["unread"][ref] = said
        return
    ORDERS["unread"].pop(ref, None)
    read = eval_order.read(found.pop("body", None))
    if read is not None:
        found["eval_order"] = read
    ORDERS["look"][ref] = found
    if found["state"] == "closed" and found.get("state_reason") == "completed" and "unreadable" not in (read or {}):
        ORDERS["read"][ref] = found


def is_eval(item, config):
    """Say whether an issue is an eval issue: the final eval of a group of pull requests, under its brief."""
    rule = config.get("evals")
    return bool(rule) and not item["is_pull_request"] and rule["label"] in item["labels"]


def waits_for_its_eval(pull, rule):
    """Say whether a pull request is signed off and waits for its eval: no result yet, not sent back, not approved."""
    return matches(pull["labels"], {"has": [rule["of"], rule["signed"]], "lacks": rule["results"] + [rule["sent_back"], rule["settled_by"]]})


def note_evals(items, config):
    """Join each pull request to the eval issue that names its task, and mark each eval issue whose evaluator may start.

    A pull request whose task an open eval issue names gets `eval`, and the
    builder's old final eval doesn't start on it. One whose brief has an open
    eval issue that doesn't name its task gets `eval_orphan`, which holds it.
    An eval issue gets `eval_due` once a pull request of a task it names is
    signed off and waits for its result, and `eval_hold` says what holds the
    run, as eval_issue_hold finds. `eval_unread` says why its group can't be
    read. A task it names that the list of open issues lacks is read once a
    look.
    """
    rule = config.get("evals")
    if not rule:
        return
    evals = [item for item in items if is_eval(item, config)]
    by_task, with_evals = {}, set()
    for found in evals:
        for key in ("eval_due", "eval_hold", "eval_unread"):
            found.pop(key, None)
        with_evals.add(found.get("work"))
        group = found.get("eval_group")
        if group and "unreadable" not in group:
            for ref in group["tasks"]:
                by_task.setdefault(ref, ref_of(found))
    pulls = [item for item in items if item["is_pull_request"]]
    for pull in pulls:
        pull.pop("eval", None)
        pull.pop("eval_orphan", None)
        if pull.get("closes") in by_task:
            pull["eval"] = by_task[pull["closes"]]
        elif pull.get("work") in with_evals:
            pull["eval_orphan"] = True
    for found in evals:
        group = found.get("eval_group")
        if not group or "unreadable" in group:
            found["eval_unread"] = (group or {}).get("unreadable", "its body has no group block")
            continue
        if not any(waits_for_its_eval(pull, rule) for pull in pulls if pull.get("closes") in group["tasks"]):
            continue
        found["eval_due"] = True
        for ref in group["tasks"] + group["after"]:
            if order_facts(ref, items) is None:
                look_up(ref)
        found["eval_hold"] = eval_issue_hold(found, items, config)


def eval_issue_hold(found, items, config):
    """Say what holds an eval issue's run, or None when nothing does.

    Every task it names needs an open pull request that is signed off, or has
    to be closed. Every task it runs after has to be closed as completed. A
    task that can't be read, a pull request named in place of a task, a task
    under another brief, and groups of the brief's evals that wait for each
    other in a loop each hold it too.
    """
    rule, brief, group = config["evals"], found.get("work"), found["eval_group"]
    named = group["tasks"] + group["after"]
    for ref in named:
        if order_facts(ref, items) is None:
            return f"{short_ref(ref)} can't be read, so what it holds isn't known. GitHub said: {ORDERS['unread'].get(ref, 'nothing, because it was not read')}"
    wrong = named_wrongly(named, items, brief, "tools/eval/open.py --revise")
    if wrong:
        return wrong
    orders, covered = {}, {}
    for other in sorted((item for item in items if is_eval(item, config) and item.get("work") == brief), key=ref_of):
        mine = other.get("eval_group")
        if not mine or "unreadable" in mine:
            continue
        for ref in mine["tasks"]:
            if ref in covered:
                return (f"{short_ref(ref)} is named by two evals, {short_ref(covered[ref])} and {short_ref(ref_of(other))}, and a task belongs to one. "
                        "Revise them with tools/eval/open.py --revise")
            covered[ref] = ref_of(other)
        orders[mine["tasks"][0]] = {"with": mine["tasks"][1:], "after": mine["after"]}
    loop = eval_order.conflict(orders)
    if loop:
        return f"the evals of {short_ref(brief)} can't all run, because {loop}. Revise them with tools/eval/open.py --revise"
    pulls = [item for item in items if item["is_pull_request"]]
    return (group_held(group["tasks"], items, pulls, {"of": rule["of"], "has": [rule["signed"]]}, "is in this eval")
            or after_held(group["after"], items, pulls, "Revise the eval with tools/eval/open.py --revise"))


def named_wrongly(refs, items, brief, tool):
    """Say why one of the issues an order names can't be one of its tasks, or None. `tool` is what changes the order."""
    for ref in refs:
        facts = order_facts(ref, items)
        if facts.get("is_pull_request"):
            return f"{short_ref(ref)} is named in how this work's final evals run, but it is a pull request. Name the task it closes, with {tool}"
        if facts.get("parent") != brief:
            parent = facts.get("parent")
            return f"{short_ref(ref)} is named in how this work's final evals run, but it is under {short_ref(parent) if parent else 'no brief'}, not under {short_ref(brief)}"
    return None


def group_held(refs, items, pulls, signed, how):
    """Say which task of a group holds its eval: an open one with no pull request, or whose pull request isn't signed off. None when none does."""
    for ref in refs:
        if order_facts(ref, items)["state"] != "open":
            continue
        theirs = [item for item in pulls if item.get("closes") == ref]
        if not theirs:
            return f"{short_ref(ref)} {how} and has no pull request yet"
        if not any(signed["of"] in item["labels"] and all(label in item["labels"] for label in signed["has"]) for item in theirs):
            return f"{short_ref(ref)} {how}, and its pull request {short_ref(ref_of(theirs[0]))} isn't signed off yet"
    return None


def after_held(refs, items, pulls, change):
    """Say which task that has to merge first holds the eval: one still open, or one closed without merging. None when none does."""
    for ref in refs:
        facts = order_facts(ref, items)
        if facts["state"] == "open":
            theirs = [item for item in pulls if item.get("closes") == ref]
            return (f"{short_ref(ref)} has to merge first, and its pull request {short_ref(ref_of(theirs[0]))} isn't merged yet" if theirs
                    else f"{short_ref(ref)} has to merge first, and has no pull request yet")
        if facts.get("state_reason") != "completed":
            reason = (facts.get("state_reason") or "nothing").replace("_", " ")
            return f"{short_ref(ref)} has to merge first, but it was closed as {reason}, so it never will. {change}"
    return None


def declared(pull, items):
    """Say whether the brief of a pull request says how its final evals run: one of its open tasks has a section, or had one and lost it."""
    return any("eval_order" in item or item.get("order_lost") for item in items if not item["is_pull_request"] and item.get("work") == pull.get("work"))


def eval_hold(pull, items, config):
    """Say what holds a pull request's final eval by the sections on how final evals run, or None when nothing does.

    Every other task of its group needs an open pull request that carries the
    labels `with_its_work` names, or has to be closed: shipped, or closed as
    not planned. Every task the group merges after has to be closed as
    completed. A section anywhere in the brief that can't be read, an issue
    that couldn't be read, a pull request named in place of a task, a task
    under another brief and an order that can't be met each hold it too, with
    words that say so.
    """
    rule, brief = eval_route(pull, config), pull.get("work")
    for item in items:
        if item.get("order_lost") and item.get("work") == brief:
            return (f"{short_ref(ref_of(item))} had a section on how its final eval runs and it is gone from its body. "
                    f"Set it again with tools/task/order.py, or comment /retry on {short_ref(ref_of(item))} to go on without it")
    orders, group, after, missing = order_reach(pull, items)
    for ref in group + after + sorted(orders):
        if "unreadable" in (orders.get(ref) or {}):
            return (f"the section on how the final eval of {short_ref(ref)} runs can't be read: {orders[ref]['unreadable']}. "
                    f"Set it again with tools/task/order.py")
    for ref in missing:
        return f"{short_ref(ref)} can't be read, so what it holds isn't known. GitHub said: {ORDERS['unread'].get(ref, 'nothing, because it was not read')}"
    wrong = named_wrongly(group + after, items, brief, "tools/task/order.py")
    if wrong:
        return wrong
    found = eval_order.conflict({ref: order for ref, order in orders.items() if "unreadable" not in order})
    if found:
        return f"the order can't be met, because {found}. Change it with tools/task/order.py"
    pulls = [item for item in items if item["is_pull_request"] and item is not pull]
    return (group_held(group[1:], items, pulls, rule, "is evaluated together with it")
            or after_held(after, items, pulls, "Change the order with tools/task/order.py"))


def settle_eval_results(items, config):
    """Keep one eval result for a group: when a pull request of an eval has lost its result, take the others' off too. Return a line for each.

    A new commit on a pull request takes its sign-offs off, and
    settle_sign_offs takes its eval result with them. The eval tested the
    group together, so the other pull requests' results no longer stand, and
    the eval runs again once every one is signed off. Nothing is changed while
    a run is live on the eval issue, because the evaluator labels one pull
    request at a time.

    A pull request a founder has approved keeps its labels: taking the
    approval off is the founder's call. It gets `eval_stale`, naming the
    partner whose current commit its eval no longer covers, which the panel
    lists for the founders, and that is said once. `stale-evals.json`
    remembers what was said.
    """
    rule, said = config.get("evals"), []
    if not rule:
        return said
    live = {run["ref"] for run in load_runs() if run["status"] == LIVE}
    told, stale = load_marks("stale-evals.json"), {}
    for item in items:
        item.pop("eval_stale", None)
        item.pop("eval_failed", None)
    for found in [item for item in items if is_eval(item, config)]:
        group = found.get("eval_group")
        if not group or "unreadable" in group:
            continue
        pulls = [item for item in items if item["is_pull_request"] and item.get("closes") in group["tasks"]]
        without = [pull for pull in pulls if not set(rule["results"]) & set(pull["labels"])]
        with_one = [pull for pull in pulls if set(rule["results"]) & set(pull["labels"]) and rule["settled_by"] not in pull["labels"]]
        failed = (found.get("eval_verdict") or "").startswith("Failed")
        for pull in [pull for pull in pulls if rule["settled_by"] in pull["labels"]]:
            if without and without[0] is not pull:
                pull["eval_stale"] = ref_of(without[0])
                line = (f"{ref_of(pull)}: it is approved, and its eval no longer covers the current commit of {short_ref(ref_of(without[0]))}, "
                        f"which lost its result. The approval stays: taking it off is a founder's call. {short_ref(ref_of(found))} runs again "
                        "once every pull request of it is signed off")
            elif failed:
                pull["eval_failed"] = ref_of(found)
                line = (f"{ref_of(pull)}: it is approved, and the latest run of {short_ref(ref_of(found))} failed. The approval stays: "
                        "a founder takes it off with /changes to send it back")
            else:
                continue
            stale[ref_of(pull)] = line
            if told.get(ref_of(pull)) != line:
                said.append(line)
        if not without or ref_of(found) in live:
            continue
        for pull in with_one:
            problem = take_off(pull, rule["results"], ref_of(pull))
            said.append(problem or f"{ref_of(pull)}: {short_ref(ref_of(without[0]))} of the same eval has no result now, so this result came off too, "
                                   f"and {short_ref(ref_of(found))} runs again once every pull request of it is signed off")
    if stale != told:
        save_marks("stale-evals.json", stale)
    return said


def close_finished_evals(items, config):
    """Close each eval issue once every pull request it covers has merged, as a task is closed. Return a line for each.

    It is closed as completed when no pull request of its tasks is open and
    every task it names is closed, one at least as completed. An eval whose
    tasks were all closed some other way is left for a person.
    """
    rule, said = config.get("evals"), []
    if not rule:
        return said
    for found in [item for item in items if is_eval(item, config)]:
        group = found.get("eval_group")
        if not group or "unreadable" in group:
            continue
        if any(item["is_pull_request"] and item.get("closes") in group["tasks"] for item in items):
            continue
        if any(not item["is_pull_request"] and ref_of(item) in group["tasks"] for item in items):
            continue
        for ref in group["tasks"]:
            if order_facts(ref, items) is None:
                look_up(ref)
        tasks = [order_facts(ref, items) for ref in group["tasks"]]
        if None in tasks or any(task["state"] == "open" for task in tasks) or not any(task.get("state_reason") == "completed" for task in tasks):
            continue
        worked, problem = act(f"close {ref_of(found)}", f"repos/{found['repo']}/issues/{found['number']}", method="PATCH",
                              fields=[("state", "closed"), ("state_reason", "completed")])
        if worked:
            items.remove(found)
        said.append(f"every pull request of {ref_of(found)} has merged, so the eval is closed" if worked else problem)
    return said


def old_flow_lines(items, config):
    """Say once, as a line to print, when no open brief uses the old final eval any more. Return the lines.

    A brief uses it while it has an open task and no open eval issue, and
    isn't still being planned. `old-flow.json` remembers the briefs seen using
    it, so the line is said once the last of them stops, and never on a
    machine that saw none.
    """
    rule = config.get("evals")
    if not rule or not rule.get("old_flow_gone"):
        return []
    planned = set(config.get("planned_when_a_task_has") or [])
    briefs = {ref_of(item) for item in items if BRIEF in item["labels"] and not item["is_pull_request"]
              and config.get("still_planning") not in item["labels"]}
    with_evals = {item.get("work") for item in items if is_eval(item, config)}
    using = {item.get("work") for item in items if not item["is_pull_request"] and item.get("work") in briefs and item.get("work") != ref_of(item)
             and planned & set(item["labels"]) and not is_eval(item, config)} - with_evals
    mark = load_marks("old-flow.json")
    if using:
        if mark.get("using") != sorted(using):
            save_marks("old-flow.json", {"using": sorted(using)})
        return []
    if not mark.get("using"):
        return []
    save_marks("old-flow.json", {"using": []})
    return [rule["old_flow_gone"]]


IN_LINE = {"since": {}}


def note_the_line(items, config):
    """Keep, for each task waiting on a step that runs one at a time, when it joined the line. The line survives a restart."""
    waiting = {f"{item['repo']}#{item['number']}" for item in items if (route_for(item, config) or {}).get("one_at_a_time")}
    kept = load_marks("line.json")
    since = {ref: kept.get(ref) or stamp() for ref in sorted(waiting)}
    if since != kept:
        save_marks("line.json", since)
    IN_LINE["since"] = since


def decide(items, runs, config, retries=None):
    """Decide, for each task with a route, whether to start it, and why not when the answer is no.

    `retries` gives, by task, when a person last asked for another try, or
    when something last happened in its piece of work that could unblock it.
    Runs from before that moment no longer count toward a step being stuck.
    A step whose route waits for its task is held, and not tried, while the
    task the pull request closes is back in planning.
    """
    by_ref = {ref_of(item): item for item in items}
    live = [run for run in runs if run["status"] == LIVE]
    counted = [run for run in runs if run.get("started_at", "") >= (retries or {}).get(run["ref"], "")]
    room = config["live_runs_at_once"] - len(live)
    decisions, taken = [], set()
    sharing = {}
    for found in config["issue_routes"] + config["pull_request_routes"]:
        if found.get("one_at_a_time"):
            sharing.setdefault(found["one_at_a_time"], set()).add((found["role"], found["routine"]))
    line = sorted((item for item in items if (route_for(item, config) or {}).get("one_at_a_time")),
                  key=lambda i: (IN_LINE["since"].get(f"{i['repo']}#{i['number']}", "~"), i["repo"], i["number"]))
    place = {f"{item['repo']}#{item['number']}": index for index, item in enumerate(line)}
    for route in config.get("timed_routes", []):
        step = timed_step(route, items, runs, config)
        if step and step["action"] == "start" and any(run["role"] == step["role"] and run.get("work") == QUEUE for run in live):
            step["action"], step["why"] = "running", "this role's session for the queue is busy"
        elif step and step["action"] == "start" and room <= 0:
            step["action"], step["why"] = "queued", f"{config['live_runs_at_once']} runs are live already"
        elif step and step["action"] == "start":
            room -= 1
        if step:
            decisions.append(step)
    for item in sorted(items, key=lambda i: (place.get(f"{i['repo']}#{i['number']}", -1), i["repo"], i["number"])):
        ref = f"{item['repo']}#{item['number']}"
        work = item.get("work", ref)
        step = ask_step(item, runs, config)
        route = None if step else route_for(item, config)
        if step:
            earlier, ready = asked_in_a_row(step, counted), "it is mentioned in a comment"
        elif route:
            step = {"ref": ref, "role": route["role"], "routine": route["routine"], "labels": sorted(item["labels"])}
            earlier, ready = tries_in_a_row(step, counted), "nobody is on it"
            if route.get("with_threads_to_answer"):
                step["threads"] = item["threads"]["waiting"]
                earlier = threads_in_a_row(step, counted)
            elif route.get("when_its_pulls_are_signed_off"):
                step["verdict"] = item.get("eval_verdict") or ""
                earlier = verdicts_in_a_row(step, counted)
        else:
            continue
        alone = route.get("one_at_a_time") if route else None
        together = route.get("with_its_work") if route else None
        waits = route.get("waits_for_its_task") if route else None
        task = by_ref.get(item.get("closes")) if waits else None
        ordered = bool(together and item.get("closes") and declared(item, items))
        held = eval_hold(item, items, config) if ordered else None
        if route and route.get("when_its_pulls_are_signed_off"):
            held = item.get("eval_hold")
        elif route and route.get("without_an_eval_issue") and item.get("eval_orphan"):
            held = (f"its brief has an eval issue, and none names its task {short_ref(item.get('closes') or '')}. "
                    f"The planner adds the task to an eval with tools/eval/open.py --revise")
        if config.get("only") and step["role"] not in config["only"]:
            step["action"], step["why"] = "off", "this role is switched off for now"
        elif any(run["ref"] == ref for run in live):
            step["action"], step["why"] = "running", "a run is already on it"
        elif any(run["role"] == step["role"] and origin_of(run.get("work") or "") == origin_of(work) for run in live):
            step["action"], step["why"] = "running", "this role's session for this work is busy"
        elif held and route.get("when_its_pulls_are_signed_off"):
            step["action"], step["why"], step["held"] = "queued", f"its eval waits: {held}", f"Eval waits: {held}"
        elif held:
            step["action"], step["why"], step["held"] = "queued", f"its final eval waits: {held}", f"Final eval waits: {held}"
        elif together and not ordered and not item.get("eval_orphan") and any(
                other is not item and other["is_pull_request"] and other.get("work", "") == work and together["of"] in other["labels"]
                and not all(label in other["labels"] for label in together["has"]) for other in items):
            step["action"], step["why"] = "queued", "another pull request of this work is still in review, and they are evaluated together"
        elif task and waits["of"] in task["labels"] and not all(label in task["labels"] for label in waits["has"]):
            step["action"], step["held"] = "queued", waits["why"]
            step["why"] = f"{waits['why'][0].lower()}{waits['why'][1:]}: {ref_of(task).split('/')[-1]} is not ready to build"
        elif alone and (alone in taken or any((run["role"], run["routine"]) in sharing[alone] for run in live)):
            step["action"], step["why"] = "queued", "another final eval is running, and they share one staging"
        elif earlier >= config["tries_per_step"]:
            step["action"] = "stuck"
            step["why"] = (f"{earlier} runs in a row did not answer the comment" if step.get("asks")
                           else f"{earlier} runs in a row left the same review threads open" if step.get("threads")
                           else f"{earlier} runs in a row left the eval's verdict line as it was" if "verdict" in step
                           else f"{earlier} runs in a row ended and its labels did not change")
        elif room <= 0:
            step["action"], step["why"] = "queued", f"{config['live_runs_at_once']} runs are live already"
        else:
            step["action"], step["why"] = "start", ready
            room -= 1
            taken.add(alone)
        decisions.append(step)
    return decisions


def note_label_changes(items):
    """Remember each item's labels and when this tool saw them change. Return, by item, when its labels last changed, or "" if never seen to.

    GitHub's list of issues doesn't say when a label changed, so the tool
    notes it. An item seen for the first time counts as unchanged, so starting
    the tool afresh sets nothing off.
    """
    before = load_marks("labels.json")
    seen = {}
    for item in items:
        ref, labels = ref_of(item), sorted(item["labels"])
        known = before.get(ref)
        seen[ref] = known if known and known["labels"] == labels else {"labels": labels, "at": stamp() if known else ""}
    if seen != before:
        save_marks("labels.json", seen)
    return {ref: mark["at"] for ref, mark in seen.items()}


def let_stuck_steps_go(items, comments, config):
    """Give a stuck step fresh tries when something has happened in its piece of work that could unblock it. Return a line for each.

    A step is stuck when the same routine ran on the same labels as often as
    a step may be tried. A brief, its tasks and their pull requests are one
    piece of work, and what unblocks one often happens on another. Two things
    count, when they came after the step's last try: a person's comment on any
    item of the work, and a change to the labels of another item of the work.
    An agent's comment never counts, nor do the stuck item's own labels, whose
    change ends the step by itself. So only a person, or progress elsewhere,
    sets a step going again, and each time it gets the usual number of tries.
    `let-go.json` keeps why, for the panel and for the run that is started.
    """
    changed, said = note_label_changes(items), []
    retries, let_go = load_marks("retries.json"), load_marks("let-go.json")
    runs, by_ref = load_runs(), {ref_of(item): item for item in items}
    kept = {ref: mark for ref, mark in let_go.items() if ref in by_ref and sorted(by_ref[ref]["labels"]) == mark["labels"]}

    def short(ref):
        return ref.split("/")[-1]

    news = {}
    for repo, listed in comments.items():
        for comment in listed:
            item = by_ref.get(f"{repo}#{comment['number']}")
            if item and from_a_person(comment, config):
                news.setdefault(item.get("work", ref_of(item)), []).append((comment["at"], None, f"{comment['by']} commented on {short(ref_of(item))}"))
    for item in items:
        if changed.get(ref_of(item)):
            news.setdefault(item.get("work", ref_of(item)), []).append((changed[ref_of(item)], ref_of(item), f"the labels of {short(ref_of(item))} changed"))
    for step in decide(items, runs, config, retries):
        ref = step["ref"]
        if step["action"] != "stuck" or ref not in by_ref:
            continue
        tried = max((run["started_at"] for run in runs if run["ref"] == ref and run["status"] != LIVE), default="")
        since = max(tried, retries.get(ref, ""))
        fresh = [(at, why) for at, on, why in news.get(by_ref[ref].get("work", ref), []) if at > since and on != ref]
        if not fresh:
            kept.pop(ref, None)
        else:
            at, why = max(fresh)
            retries[ref], kept[ref] = at, {"at": at, "why": why, "labels": sorted(by_ref[ref]["labels"])}
            said.append(f"{ref}: {label_of(step['role']).lower()}'s {step['routine'].lower()} was stuck and is tried again, because {why}")
    if said:
        save_marks("retries.json", retries)
    if kept != let_go:
        save_marks("let-go.json", kept)
    return said


BRIEF = "agent-brief"


def read_items(repos):
    """Read the open issues and pull requests of each repo, and mark issues an open pull request closes.

    `work` names the piece of work an item belongs to. A brief is its own. A
    task belongs to the brief it is a sub-issue of, and a pull request to the
    work of the first issue it says it closes.
    """
    items, closed_by_open, closes = [], set(), {}
    for repo in repos:
        for item in read_repo(repo).values():
            item["repo"] = repo
            item["work"] = f"{repo}#{item['number']}"
            items.append(item)
            if item["is_pull_request"]:
                found = closing_references(item["body"], repo)
                closed_by_open.update(found)
                if found:
                    closes[item["work"]] = f"{found[0][0]}#{found[0][1]}"
                    item["closes"] = closes[item["work"]]
    by_ref = {item["work"]: item for item in items}
    for item in items:
        item["has_open_pull_request"] = (item["repo"], item["number"]) in closed_by_open
        order = None if item["is_pull_request"] else eval_order.read(item["body"])
        if order is not None:
            item["eval_order"] = order
        if eval_issue.LABEL in item["labels"] and not item["is_pull_request"]:
            item["eval_group"] = eval_order.read(item["body"], eval_order.GROUP)
            item["eval_verdict"] = eval_issue.marked(item["body"], eval_issue.VERDICT)
        del item["body"]
        parent = by_ref.get(item.get("parent"))
        if parent and BRIEF in parent["labels"] and BRIEF not in item["labels"] and not item["is_pull_request"]:
            item["work"] = parent["work"]
    for ref, issue in closes.items():
        by_ref[ref]["work"] = by_ref[issue]["work"] if issue in by_ref else issue
    return items


def repos_in_scope():
    lines = (HERE.parent / "repo-setup" / "repos.txt").read_text().splitlines()
    return [line.strip() for line in lines if line.strip() and not line.startswith("#")]


def events_in(log):
    """Yield each JSON event in a run's output, and each other line as plain text."""
    for raw in log.splitlines():
        try:
            event = json.loads(raw)
        except ValueError:
            event = None
        yield (event, raw) if isinstance(event, dict) else (None, raw)


def trouble_in(log):
    """Name what went wrong in a run that still exited cleanly, or return None."""
    if "auto-denied" in log:
        return "a tool was denied permission, so the agent could not act"
    for event, _ in events_in(log):
        result = (event or {}).get("result")
        if isinstance(result, dict) and result.get("status") not in (None, "SUCCESS"):
            return f"the agent ended as {result['status']}"
        if event and event.get("type") == "result" and event.get("is_error"):
            return "the agent ended with an error"
    return None


CHILDREN = []


RENAMED_ROLES = {"system-designer": "planner", "design-reviewer": "plan-reviewer"}
OLD_ROLE_KEY = "emp" + "loyee"


def by_todays_names(record):
    """Bring a stored record that names its role the old way up to date, and say whether it changed."""
    if OLD_ROLE_KEY not in record:
        return False
    old = record.pop(OLD_ROLE_KEY)
    record["role"] = RENAMED_ROLES.get(old, old)
    return True


def load_runs():
    """Read the record of runs and bring each live run's status up to date."""
    CHILDREN[:] = [child for child in CHILDREN if child.poll() is None]
    path = STATE / "runs.json"
    runs = json.loads(path.read_text()) if path.exists() else []
    changed = any([by_todays_names(run) for run in runs])
    for run in runs:
        if run["status"] != LIVE:
            continue
        told = pathlib.Path(run["folder"]) / "state"
        if told.exists() and run.get("state") != told.read_text():
            run["state"], changed = told.read_text(), True
        ended = pathlib.Path(run["folder"]) / "exit"
        if ended.exists():
            run["exit"], run["status"], run["ended_at"] = int(ended.read_text().strip() or 1), DONE, stamp()
            log = pathlib.Path(run["folder"]) / "log.txt"
            run["trouble"] = trouble_in(log.read_text(errors="replace") if log.exists() else "")
            changed = True
        elif not process_is_alive(run["pid"]):
            run["status"], run["ended_at"] = DIED, stamp()
            changed = True
    if changed:
        save_runs(runs)
    return runs


def save_runs(runs):
    STATE.mkdir(parents=True, exist_ok=True)
    scratch = STATE / "runs.json.new"
    scratch.write_text(json.dumps(runs, indent=1))
    scratch.replace(STATE / "runs.json")


def process_is_alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def rules_mark(role, config):
    """Return a mark that changes whenever the files a role works from change: the rules, its job and skills, and its workflows."""
    home = HQ / config["roles"][role]["home"]
    files = [HQ / "AGENTS.md"] + sorted(home.rglob("*.md")) + sorted((home.parent.parent / "workflows").glob("*.md"))
    mark = hashlib.sha256()
    for path in files:
        mark.update(path.read_bytes() if path.exists() else b"")
    return mark.hexdigest()[:16]


def prompt_for(role, routine, task_url, config, branch=None, note=None, again=False, changed=False, queue=False):
    """Build a run's prompt from the role's start.md, with a link to the task and none of its text.

    `again` gives the short prompt for a session that has already read its job
    and knows its branch: the routine, a reminder to catch up, and the task.
    `changed` adds a line that tells it to read its rules and job again.
    `queue` words it for a routine that has no task of its own.
    """
    if again:
        words = config["again_prompt_queue" if queue else "again_prompt"]
        lines = words[:1] + ([config["rules_changed"]] if changed else []) + words[1:]
        prompt, branch = "\n".join(lines).replace("ROUTINE", routine), None
    else:
        start = (HQ / config["roles"][role]["home"] / "start.md").read_text()
        block = re.search(r"## Prompt.*?```\n(.*?)```", start, re.DOTALL)
        if not block:
            raise SystemExit(f"could not start {role}: its start.md has no prompt")
        prompt = block.group(1).replace("ROUTINE", routine).rstrip()
    work = f"\nBranch: {branch}. The repo's work happens on it: start from it, and open pull requests into it." if branch else ""
    told = config["roles"][role].get("told")
    return prompt + (f"\nTask: {task_url}{work}" if task_url else "") + (f"\n{told}" if told else "") + (f"\n{note}" if note else "") + "\n"


def session_slug(role, work):
    """Name the session a role keeps for one piece of work. A brief shaped from a Linear card goes on in the card's session."""
    return f"{role}--{re.sub(r'[^A-Za-z0-9.]+', '-', origin_of(work)).strip('-')}"


def load_session(slug):
    path = STATE / "sessions" / f"{slug}.json"
    try:
        record = json.loads(path.read_text()) if path.exists() else {}
    except ValueError:
        return {}
    by_todays_names(record)
    return record


def save_session(slug, record):
    (STATE / "sessions").mkdir(parents=True, exist_ok=True)
    scratch = STATE / "sessions" / f"{slug}.json.new"
    scratch.write_text(json.dumps(record, indent=1))
    scratch.replace(STATE / "sessions" / f"{slug}.json")


def launch(role, routine, ref, labels, task_url, repo, config, title="", note=None, record=None, work=None):
    """Record a run and start it as its own process, detached from this one.

    In Herdr, a run on a task joins the session its role keeps for that
    piece of work. A routine that is not tied to one task joins the one
    session its role keeps for the queue, whichever routine it is.
    `title` is the title of the piece of work, which names its space in Herdr.
    """
    run_id = f"{now().strftime('%Y%m%d-%H%M%S')}-{role}-{os.urandom(2).hex()}"
    timed = ref.startswith("@")
    work = QUEUE if timed else work or ref
    folder = STATE / "runs" / run_id
    folder.mkdir(parents=True)
    branch = config.get("work_from", {}).get(repo)
    (folder / "agent-hq").symlink_to(HQ, target_is_directory=True)
    spec = {"account": config["roles"][role]["acts_as"], "gets": config["a_run_gets"] + config["roles"][role].get("also_gets", []),
            "wake": role != "lead",
            "command": [part.replace("{prompt}", prompt_for(role, routine, task_url, config, branch, note))
                        for part in config["commands"][config["roles"][role]["runs_on"]]],
            "fetch": [part.replace("{repo}", repo).replace("{folder}", repo.split("/")[1])
                      for part in config["fetch_repo"]] + (["--branch", branch] if branch else []) if repo else None,
            "repo_folder": repo.split("/")[1] if repo else None}
    in_herdr = role != "lead" and config.get("runner") == "herdr"
    if in_herdr:
        vendor = config["herdr"][config["roles"][role]["runs_on"]]
        (STATE / "path").write_text(os.environ.get("PATH", ""))
        session = {
            "slug": session_slug(role, work), "role": role, "work": work, "new_id": str(uuid.uuid4()),
            "first": vendor.get("first", []), "resume": vendor.get("resume"), "rules": rules_mark(role, config),
            "prompt_again": prompt_for(role, routine, task_url, config, branch, note, again=True, queue=timed),
            "prompt_changed": prompt_for(role, routine, task_url, config, branch, note, again=True, changed=True, queue=timed)}
        spec.update(program=vendor["program"], arguments=vendor["arguments"], trust=vendor.get("trusted_folders"), session=session,
                    prompt=prompt_for(role, routine, task_url, config, branch, note),
                    name=f"{role[:20]}-{re.sub('[^a-z0-9]', '', ref.rsplit('#', 1)[-1])[:6] or 'timer'}-{os.urandom(2).hex()}",
                    labels={"hq": "run", "role": role, "task": ref.split("/")[-1].lstrip("@")},
                    space=space_for(ref, work, title), tab_name=label_of(role))
    (folder / "run.json").write_text(json.dumps(spec))
    process = subprocess.Popen([sys.executable, str(HERE / "lead.py"), "_herdr" if in_herdr else "_run", str(folder)], start_new_session=True,
                               env=dict(os.environ, AGENT_HQ_STATE=str(STATE)), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    CHILDREN.append(process)
    run = {"id": run_id, "role": role, "routine": routine, "ref": ref, "labels": labels, "url": task_url,
           "status": LIVE, "started_at": stamp(), "pid": process.pid, "folder": str(folder), "work": work}
    run.update(record or {})
    if role != "lead":
        save_runs(load_runs() + [run])
    return run, process


def run_in_folder(folder):
    """Fetch the repo, run the role's program with its output in log.txt, and leave the exit code behind."""
    folder = pathlib.Path(folder)
    spec = json.loads((folder / "run.json").read_text())
    code = 1
    lent = os.environ.get("AGENT_HQ_LENT", "").split(",")
    env = {key: value for key, value in os.environ.items() if key not in lent and key not in API_BILLING}
    env.update({key: value for key, value in account_env(spec["account"]).items() if key in spec["gets"]})
    with open(folder / "log.txt", "ab") as log:
        try:
            if spec["fetch"]:
                subprocess.run(spec["fetch"], cwd=folder, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log, check=True)
            code = subprocess.run(spec["command"], cwd=folder, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log).returncode
        except (OSError, subprocess.CalledProcessError) as error:
            log.write(f"\nthe run could not go on: {error}\n".encode())
    (folder / "exit").write_text(str(code))
    if spec.get("wake"):
        (STATE / "check-now").touch()


class Quiet:
    """Stands in for a log when an hc call isn't worth noting."""

    def write(self, data):
        pass

    def flush(self):
        pass


def hc(log, *arguments, timeout=60):
    """Run one hc command, note it and its answer in the run's log, and return (worked, answer).

    The answer is hc's JSON. A long prompt is shortened in the log, never in what is sent.
    """
    log.write(f"$ hc {brief(' '.join(arguments), 300)}\n".encode())
    try:
        done = subprocess.run([herdr_core.program() or "hc", *arguments], capture_output=True, text=True, timeout=timeout,
                              stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as error:
        log.write(f"  hc did not answer: {error}\n".encode())
        log.flush()
        return False, {"error": str(error)}
    try:
        answer = json.loads(done.stdout)
    except ValueError:
        answer = {"text": done.stdout.strip()}
    worked = done.returncode == 0 and isinstance(answer, dict)
    if not worked:
        answer = {"error": (done.stderr or done.stdout).strip()[:400]}
    log.write(f"  {brief(answer, 400)}\n".encode())
    log.flush()
    return worked, answer


def set_trust(setting, folder, trusted):
    """Add a run's folder to an agent's own list of trusted folders, or take it out again.

    Only that one list in the agent's settings file is changed. A settings file
    that can't be read as JSON is left alone, and the reason is returned.
    """
    path, folder = pathlib.Path(setting["file"]).expanduser(), pathlib.Path(folder).resolve()
    try:
        settings = json.loads(path.read_text()) if path.exists() else {}
        if not isinstance(settings, dict) or not isinstance(settings.get(setting["list"], []), list):
            return f"{path} is not laid out as expected"
        entries = [entry for entry in settings.get(setting["list"], []) if entry != str(folder)]
        settings[setting["list"]] = entries + [str(folder)] if trusted else entries
        path.parent.mkdir(parents=True, exist_ok=True)
        scratch = path.with_name(path.name + ".hq-new")
        scratch.write_text(json.dumps(settings, indent=2) + "\n")
        if path.exists():
            scratch.chmod(path.stat().st_mode & 0o777)
        scratch.replace(path)
    except (OSError, ValueError) as error:
        return f"{path} could not be changed: {error}"
    return None


def status_of(terminal):
    """Return the word an agent last reported about itself: idle, working, done, blocked or error. None if it never said."""
    status = terminal.get("status") if isinstance(terminal, dict) else None
    return status.get("state") if isinstance(status, dict) else status


def run_in_herdr(folder):
    """Give a run's task to its agent in a herdr-core terminal, and follow it until it is done.

    A run on a task uses the session its role keeps for that piece of work:
    the terminal it left open, or the same conversation resumed in a new one, or
    a new session when neither is there. The run's state is kept in a file a
    founder's page reads: fetching, starting, working, blocked or done.
    """
    folder = pathlib.Path(folder)
    spec = json.loads((folder / "run.json").read_text())
    lent = os.environ.get("AGENT_HQ_LENT", "").split(",")
    env = {key: value for key, value in os.environ.items() if key not in lent}
    env.update({key: value for key, value in account_env(spec["account"]).items() if key in spec["gets"]})
    session = spec.get("session")
    record = load_session(session["slug"]) if session else {}
    place = STATE / "sessions" / session["slug"] if session else folder
    terminal, code = {"name": spec["name"]}, 1

    def state(now_is):
        (folder / "state").write_text(now_is)

    def until_answered():
        state("blocked")
        while True:
            time.sleep(PAUSE)
            worked, now = hc(Quiet(), "get", "--json", terminal["name"])
            if not worked or now.get("state") == "finished":
                raise RuntimeError("the agent's terminal closed while it was waiting for an answer")
            if status_of(now) != "blocked":
                log.write(f"  answered; the agent is {status_of(now)}\n".encode())
                log.flush()
                state("working")
                return

    def until_ready():
        """Wait for the agent to say it is ready. Return False if its program has ended."""
        waited = 0.0
        while True:
            worked, now = hc(Quiet(), "get", "--json", terminal["name"])
            if not worked or now.get("state") == "finished":
                return False
            if status_of(now) == "blocked":
                until_answered()
            elif status_of(now) in ("idle", "done") or waited >= 60:
                return True
            time.sleep(min(PAUSE, 1))
            waited += 1

    def name_it(name):
        """Name the space and the tab in the Herdr app, trying for a while, and note how it went."""
        problem = herdr_core.name_in_app(spec["space"]["id"], spec["space"]["name"], name, spec["tab_name"], tries=20)
        try:
            log.write((f"the space and tab were not named in the Herdr app: {problem}\n" if problem else
                       f"named the space \"{spec['space']['name']}\" and the tab \"{spec['tab_name']}\" in the Herdr app\n").encode())
            log.flush()
        except ValueError:
            pass

    def open_terminal(name, extra):
        """Start the agent's program in a new terminal. Return False if it ended before it was ready."""
        terminal["name"] = name
        placed = dict(spec["labels"], **{"herdr.space": spec["space"]["id"], "herdr.tab": name})
        labels = [part for key, value in placed.items() for part in ("--label", f"{key}={value}")]
        worked, made = hc(log, "run", "--json", "--bg", "--keep", "--name", name, "--cwd", str(place), "--no-parent", *labels, "--",
                          sys.executable, str(HERE / "lead.py"), "_as", str(STATE), spec["account"], ",".join(spec["gets"]),
                          "--", spec["program"], *spec["arguments"], *extra)
        if not worked or not made.get("address"):
            raise RuntimeError("herdr-core did not start a terminal. Is it running?")
        if not session:
            (folder / "herdr.json").write_text(json.dumps({"name": name, "address": made["address"]}))
        threading.Thread(target=name_it, args=(name,), daemon=True).start()
        return until_ready()

    with open(folder / "log.txt", "ab") as log:
        try:
            state("fetching")
            place.mkdir(parents=True, exist_ok=True)
            if session and not (place / "agent-hq").exists():
                (place / "agent-hq").symlink_to(HQ, target_is_directory=True)
            if spec["fetch"] and not (place / spec["repo_folder"]).exists():
                subprocess.run(spec["fetch"], cwd=place, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log, check=True)
            state("starting")
            if spec.get("trust"):
                problem = set_trust(spec["trust"], place, True)
                log.write((f"this run's folder was not added to {spec['program']}'s trusted folders: {problem}\n" if problem else
                           f"added this run's folder to {spec['program']}'s trusted folders\n").encode())
            again = stale = False
            if record.get("terminal"):
                terminal["name"] = record["terminal"]
                again = until_ready()
                if again:
                    threading.Thread(target=name_it, args=(terminal["name"],), daemon=True).start()
                log.write(("the session's terminal is still open: the task goes to it\n" if again else
                           "the session's terminal is gone\n").encode())
            if not again:
                resume = session and record.get("begun") and session["resume"]
                if resume:
                    again = open_terminal(spec["name"], [part.replace("{session}", record["id"]) for part in session["resume"]])
                    log.write(("resumed the session in a new terminal\n" if again else
                               "the session could not be resumed: starting a new one\n").encode())
                if not again:
                    first = [part.replace("{session}", session["new_id"]) for part in session["first"]] if session else []
                    if not open_terminal(spec["name"] + ("-2" if resume else ""), first):
                        raise RuntimeError("the agent's program ended before it was given its task")
                    record = dict(record, id=session["new_id"]) if session else record
            if session:
                stale = again and record.get("rules") != session["rules"]
                record = dict(record, role=session["role"], work=session["work"], terminal=terminal["name"], begun=True,
                              resume=session["resume"], trust=spec.get("trust"), folder=str(place), used_at=stamp(),
                              rules=session["rules"])
                save_session(session["slug"], record)
                if stale:
                    log.write(b"the role's rules or job changed since its last turn: it is told to read them again\n")
            state("working")
            name = terminal["name"]
            prompt = spec["prompt"] if not again else session["prompt_changed"] if stale else session["prompt_again"]
            worked, sent = hc(log, "send", "--json", "--wait", "--timeout", "240", name, prompt, timeout=330)
            if not worked:
                raise RuntimeError("the agent could not be given its task")
            ended = sent.get("wait") or {}
            misses = 0
            while True:
                word, reason = ended.get("status"), ended.get("reason")
                if reason == "exit" or (reason == "status" and word in ("done", "idle", "error")):
                    break
                if word == "blocked":
                    until_answered()
                elif reason == "not_started":
                    raise RuntimeError("the agent did not start working on its task")
                elif reason not in ("timeout", "status", "message"):
                    misses += 1
                    if misses > 5:
                        raise RuntimeError("herdr-core stopped answering about this terminal")
                    time.sleep(2 * PAUSE)
                worked, ended = hc(log, "wait", "--json", "--timeout", "240", name, timeout=330)
                ended = ended if worked else {}
            state("done")
            worked, screen = hc(Quiet(), "read", "--json", "--lines", "200", name)
            log.write(f"\n--- what the agent's terminal showed at the end ---\n{screen.get('text', '') if worked else ''}\n".encode())
            if ended.get("reason") == "exit":
                raise RuntimeError(f"the agent's program ended (exit {ended.get('exit_code')}) without saying it was done")
            if ended.get("status") == "error":
                raise RuntimeError("the agent reported an error")
            code = 0
        except (OSError, subprocess.CalledProcessError, RuntimeError) as error:
            log.write(f"\nthe run could not go on: {error}\n".encode())
    if session and record.get("begun"):
        save_session(session["slug"], dict(record, used_at=stamp(), work=load_session(session["slug"]).get("work") or record["work"]))
    (folder / "exit").write_text(str(code))
    (STATE / "check-now").touch()


def with_the_lead_s_path(state, own):
    """Put the folders the lead finds its programs in ahead of a terminal's own, so a role finds gh where the lead does."""
    kept = state / "path"
    first = [part for part in kept.read_text().strip().split(os.pathsep) if part] if kept.exists() else []
    return os.pathsep.join(first + [part for part in own.split(os.pathsep) if part and part not in first])


def run_as(arguments):
    """Become a program, signed in as one account: the terminal a run lives in starts here.

    herdr-core starts terminals with its own environment, so the account's
    sign-in is added here, from its file, and never appears on a command line.
    The lead's own search path is added too, which herdr-core's may lack.
    An API key for Claude is taken out, so the agent uses the plan it is signed
    in to and never bills the API.
    """
    state, account, keys = pathlib.Path(arguments[0]), arguments[1], arguments[2].split(",")
    command = arguments[arguments.index("--") + 1:]
    os.environ["PATH"] = with_the_lead_s_path(state, os.environ.get("PATH", ""))
    for name in API_BILLING:
        os.environ.pop(name, None)
    path = state / "accounts" / f"{account}.env"
    if path.exists():
        pairs = (line.split("=", 1) for line in path.read_text().splitlines() if "=" in line and not line.lstrip().startswith("#"))
        os.environ.update({key.strip(): value.strip() for key, value in pairs if key.strip() in keys})
    os.execvp(command[0], command)


def close_finished_terminals(config):
    """End and remove the terminal of each run that finished a while ago, and stop trusting its folder."""
    runs, changed = load_runs(), False
    for run in runs:
        folder = pathlib.Path(run["folder"])
        if run["status"] == LIVE or run.get("closed") or not (folder / "run.json").exists():
            continue
        if minutes_since(run["ended_at"]) >= config["close_finished_after_minutes"]:
            spec = json.loads((folder / "run.json").read_text())
            if spec.get("session"):
                run["closed"], changed = True, True
                continue
            if spec.get("trust"):
                set_trust(spec["trust"], folder, False)
            if (folder / "herdr.json").exists():
                name = json.loads((folder / "herdr.json").read_text())["name"]
                hc(Quiet(), "kill", "--json", name)
                hc(Quiet(), "rm", "--json", name)
            run["closed"], changed = True, True
    if changed:
        save_runs(runs)


def in_the_loop(role, work, items, config):
    """Say whether a role still has a part in a piece of work as it stands: the brief, its tasks and its pull requests, by their labels."""
    if work == QUEUE:
        return any(timed_step(route, items, [], dict(config, only=None)) for route in config.get("timed_routes", []) if route["role"] == role)
    rules = [rule for loop in config.get("loops", []) if role in loop["roles"] for rule in loop["while_any"]]
    return any(matches(item["labels"], rule) and not (rule.get("without_tasks") and not unplanned(item))
               for item in items if item.get("work", f"{item['repo']}#{item['number']}") == work for rule in rules)


def follow_cards(items, config):
    """Carry each session over from a Linear card to the brief shaped from it, and return a line for each.

    A card that has left the waiting cards is looked up in Linear. If a brief
    was written from it, the role's session, and the card's space in Herdr, go
    on as that brief's. Otherwise the session is left to end.
    """
    key, root, said = account_env(config["intake"]["acts_as"]).get("LINEAR_API_KEY"), STATE / "sessions", []
    if SEEN["intake"] is None or not key or not root.exists():
        return said
    open_work = {f"{item['repo']}#{item['number']}" for item in items}
    for path in sorted(root.glob("*.json")):
        record = load_session(path.stem)
        work = record.get("work") or ""
        if not work.startswith(LINEAR_WORK) or work in open_work:
            continue
        card = work[len(LINEAR_WORK):].replace("#", "-")
        try:
            found = linear.ask("query($id: String!) { issue(id: $id) { comments(last: 20) { nodes { body createdAt } } } }", {"id": card}, key=key)
        except (linear.Unreachable, linear.Refused):
            continue
        notes = sorted(((found.get("issue") or {}).get("comments") or {}).get("nodes") or [], key=lambda note: note["createdAt"])
        briefs = [GITHUB_ISSUE.search(note["body"]) for note in notes if note["body"].startswith(INTAKE["brief_starts"])]
        if not briefs or not briefs[-1]:
            continue
        brief_ref = f"{briefs[-1].group(1)}#{briefs[-1].group(2)}"
        save_marks("moved.json", dict(load_marks("moved.json"), **{brief_ref: work}))
        save_session(path.stem, dict(record, work=brief_ref))
        said.append(f"the {label_of(record['role']).lower()}'s session on {card} goes on with {brief_ref}")
    return said


def tidy_sessions(items, config):
    """Close the terminal of each session whose role has left the loop, and end each session whose work has closed.

    A role's terminal stays open for as long as the role has a part in the
    work as it stands. For the queue, that is while any of its routines has
    something to look at. Once it has none, and has been quiet for a while, the
    terminal is closed if its agent can resume the session later. A session
    ends with its terminal, its folder and its place on the agent's trusted
    list, as soon as its work is closed. Before anything is removed, the work
    is read by itself to make sure it really is closed, so a list that came
    back short never ends a session. A session with a live run is left alone.
    """
    root = STATE / "sessions"
    open_work = {f"{item['repo']}#{item['number']}" for item in items}
    runs = load_runs()
    for path in sorted(root.glob("*.json")) if root.exists() else []:
        slug, record = path.stem, load_session(path.stem)
        if not record.get("work") or any(run["status"] == LIVE and run["role"] == record["role"]
                                         and origin_of(run.get("work") or "") == origin_of(record["work"]) for run in runs):
            continue
        idle = minutes_since(record.get("used_at") or stamp())
        if record["work"] not in open_work and record["work"] != QUEUE:
            if record["work"].startswith(LINEAR_WORK):
                if SEEN["intake"] is None:
                    continue
            elif issue_state(*record["work"].rsplit("#", 1)) != "closed":
                continue
            end_terminal(record.get("terminal"))
            if record.get("trust"):
                set_trust(record["trust"], root / slug, False)
            shutil.rmtree(root / slug, ignore_errors=True)
            path.unlink()
            moved = load_marks("moved.json")
            if record["work"] in moved and not list(root.glob(f"*--{slug.split('--', 1)[1]}.json")):
                save_marks("moved.json", {brief_ref: card for brief_ref, card in moved.items() if brief_ref != record["work"]})
        elif (record.get("terminal") and record.get("resume") and idle >= config["leave_after_minutes"]
              and not in_the_loop(record["role"], record["work"], items, config)):
            end_terminal(record["terminal"])
            save_session(slug, dict(record, terminal=None))


def start_and_look(program, folder):
    """Start an agent in a folder through herdr-core and wait until it says it is ready or asking. Return (name, word, screen)."""
    name = f"hq-test-{os.urandom(2).hex()}"
    worked, _ = hc(Quiet(), "run", "--json", "--bg", "--name", name, "--cwd", str(folder), "--no-parent", "--label", "hq=test", "--",
                   sys.executable, str(HERE / "lead.py"), "_as", str(STATE), "nobody", "", "--", program)
    if not worked:
        return None, None, ""
    word = None
    for _ in range(12):
        time.sleep(max(PAUSE / 5, 0.01))
        got, now = hc(Quiet(), "get", "--json", name)
        word = status_of(now) if got else None
        if word in ("idle", "done", "blocked", "error"):
            break
    got, screen = hc(Quiet(), "read", "--json", "--lines", "12", name)
    return name, word, screen.get("text", "") if got else ""


def end_terminal(name):
    if name:
        hc(Quiet(), "kill", "--json", name)
        hc(Quiet(), "rm", "--json", name)


def keys_for_yes(screen):
    """Work out which keys choose "Yes, I trust this folder" in a trust question, or None if the screen isn't one."""
    options = [line for line in screen.splitlines() if re.search(r"Yes, I trust|No, exit", line)]
    yes = next((i for i, line in enumerate(options) if "Yes, I trust" in line), None)
    chosen = next((i for i, line in enumerate(options) if re.match(r"\s*[❯>]", line)), None)
    if yes is None or chosen is None or len(options) != 2:
        return None
    return ["down"] * (yes - chosen) + ["up"] * (chosen - yes) + ["enter"]


def settle_claude_trust(allowed):
    """Make sure Claude starts ready in a new run folder, answering its trust question once for the folder above if allowed.

    Claude carries trust down from a folder to its subfolders, so one answer for
    the state folder covers every run. Returns (ready, what to tell the founder).
    """
    def ready_in_a_new_run_folder():
        probe = STATE / "runs" / f"hq-test-{os.urandom(2).hex()}"
        probe.mkdir(parents=True)
        name, word, screen = start_and_look("claude", probe)
        end_terminal(name)
        try:
            probe.rmdir()
        except OSError:
            pass
        return word, screen

    by_hand = f"run `claude` once inside {STATE}, choose \"Yes, I trust this folder\", and quit"
    word, screen = ready_in_a_new_run_folder()
    if word == "idle":
        return True, "Claude starts ready in a new run folder"
    if word != "blocked" or "trust" not in screen.lower():
        return False, f"Claude did not start ready in a new run folder (it reported {word})"
    if not allowed():
        return False, f"Claude asks whether to trust each new run folder. To settle it once, {by_hand}"
    name, word, screen = start_and_look("claude", STATE)
    keys = keys_for_yes(screen) if word == "blocked" else None
    if keys:
        hc(Quiet(), "keys", "--json", name, *keys)
        for _ in range(20):
            time.sleep(max(PAUSE / 5, 0.01))
            got, now = hc(Quiet(), "get", "--json", name)
            if not got or status_of(now) != "blocked":
                break
    end_terminal(name)
    word, _ = ready_in_a_new_run_folder()
    if word == "idle":
        return True, f"answered Claude's trust question for {STATE}; a new run folder now starts ready"
    return False, f"Claude's trust question could not be answered for you. By hand: {by_hand}"


def cmd_try_herdr(kind, config):
    """Exercise herdr-core on this machine without doing any work, and say whether an agent starts ready in a new run folder."""
    out = getattr(sys.stdout, "buffer", None) or Quiet()
    if not herdr_core.start_server():
        print("herdr-core is not installed or could not be started. Run tools/setup.")
        return 1
    hc(out, "server", "status", "--json")
    name = f"hq-test-{os.urandom(2).hex()}"
    folder = STATE / "runs" / name
    folder.mkdir(parents=True)
    command = [sys.executable, str(HERE / "lead.py"), "_as", str(STATE), "nobody", "", "--", kind] if kind else ["sh", "-c", "echo herdr-works; sleep 4"]
    trust = next((vendor.get("trusted_folders") for vendor in config["herdr"].values() if vendor["program"] == kind), None)
    if trust:
        problem = set_trust(trust, folder, True)
        print(f"could not add the test folder to {kind}'s trusted folders: {problem}" if problem else
              f"added the test folder to {kind}'s trusted folders, as a real run would")
    space = {"id": "hq-test", "name": "Test"}
    worked, made = hc(out, "run", "--json", "--bg", "--keep", "--name", name, "--cwd", str(folder), "--no-parent", "--label", "hq=test",
                      "--label", f"herdr.space={space['id']}", "--label", f"herdr.tab={name}", "--", *command)
    if worked:
        problem = herdr_core.name_in_app(space["id"], space["name"], name, kind or "shell", tries=10)
        print(f"could not name the space and tab in the Herdr app: {problem}" if problem else
              f"named the space \"{space['name']}\" and the tab \"{kind or 'shell'}\" in the Herdr app", flush=True)
    word = None
    if worked:
        for _ in range(12 if kind else 1):
            time.sleep(max(PAUSE / 5, 0.01) if kind else 1)
            got, now = hc(Quiet(), "get", "--json", name)
            word = status_of(now) if got else None
            if word in ("idle", "done", "blocked", "error"):
                break
        print(f"status: {json.dumps(now.get('status')) if got else 'no answer'}  reported: {now.get('reported') if got else None}")
        got, screen = hc(Quiet(), "read", "--json", "--lines", "12", name)
        text = "\n".join(line for line in (screen.get("text", "") if got else "").splitlines() if line.strip() and set(line.strip()) != {"─"})
        print(f"--- the terminal shows ---\n{text[-900:]}\n---")
        hold = 0 if PAUSE < 1 else 15
        print(f"Look in the Herdr app now: a space named \"{space['name']}\" should hold a tab for this test. It stays for {hold} seconds.", flush=True)
        time.sleep(hold)
        if "Claude API" in text:
            print("Note: Claude's header says \"Claude API\". Run /status inside claude to see how it is signed in.\n"
                  "An OAuth token or a claude.ai account is your plan, and the header reads that way because a token can't name the plan.\n"
                  "An API key is pay-per-use: use /login to switch to the plan.")
        hc(out, "kill", "--json", name)
        hc(out, "rm", "--json", name)
    if trust:
        set_trust(trust, folder, False)
    try:
        folder.rmdir()
    except OSError:
        pass
    if kind and word == "idle":
        print(f"Result: {kind} starts ready in a new run folder. Runs can begin without you.")
    elif kind and word == "blocked":
        print(f"Result: {kind} asks a question before it starts in a new run folder, shown above.\n"
              f"If it asks whether to trust the folder, run `{kind}` once inside {STATE}, answer yes, quit it, and run this check again.")
    elif kind:
        print(f"Result: {kind} did not report that it was ready. Its status was {word}.")
    print("No task was sent to any agent.")
    return 0 if worked else 1


SEEN = {"items": None, "comments": {}, "intake": None}


GITHUB_ISSUE = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/issues/(\d+)")
LINEAR_ITEMS = ("query($f: IssueFilter) { issues(first: 100, filter: $f) { nodes { id identifier title url labels(first: 10) { nodes { id name } } "
                "attachments(first: 5) { nodes { url } } comments(last: 5) { nodes { body createdAt } } } } }")


def read_intake(config):
    """Read from Linear the captures a founder tagged, the cards waiting to be shaped and what is proposed for rejection, as items the routes can match.

    Each is given the shape of a GitHub item, in a repo named after its Linear
    team, so the same table decides who starts on it. `github` is the GitHub
    issue Linear made it from, if any, and `why` the reason of a proposed
    rejection. Returns None when this machine has no Linear key for the
    account, or Linear can't be read.
    """
    key = account_env(config["intake"]["acts_as"]).get("LINEAR_API_KEY")
    if not key:
        return None
    names = [INTAKE["tag"], INTAKE["shape"], INTAKE["rejection"]]
    try:
        issues = linear.ask(LINEAR_ITEMS, {"f": {"labels": {"name": {"in": names}}, "state": {"type": {"nin": ["completed", "canceled"]}}}}, key=key)
    except (linear.Unreachable, linear.Refused) as error:
        print(f"{stamp()} Linear could not be read for captures: {error}", flush=True)
        return None
    found = []
    for issue in issues["issues"]["nodes"]:
        team, number = issue["identifier"].rsplit("-", 1)
        repo, labels = f"{LINEAR_WORK}{team}", {label["name"]: label["id"] for label in issue["labels"]["nodes"] if label["name"] in names}
        links = [GITHUB_ISSUE.fullmatch(attachment["url"]) for attachment in issue["attachments"]["nodes"]]
        reasons = [note["body"][len(INTAKE["proposal_starts"]):].strip() for note in sorted(issue["comments"]["nodes"], key=lambda note: note["createdAt"])
                   if note["body"].startswith(INTAKE["proposal_starts"])]
        found.append({"repo": repo, "number": int(number), "labels": set(labels), "is_pull_request": False, "has_open_pull_request": False,
                      "title": issue["title"], "url": issue["url"], "work": f"{repo}#{number}", "state": "open", "sub_issues": 0,
                      "linear": {"id": issue["id"], "labels": labels}, "why": reasons[-1] if reasons else "",
                      "github": next((f"{link.group(1)}#{link.group(2)}" for link in links if link), None)})
    return sorted(found, key=lambda item: (item["repo"], item["number"]))


def with_intake(items, intake, comments):
    """Add Linear's items to GitHub's, and give each proposed rejection on GitHub its reason.

    A Linear card that is proposed for rejection only because its GitHub issue
    is, and Linear copied the label, is left out: the decision is taken once,
    on GitHub.
    """
    proposed = {f"{item['repo']}#{item['number']}": item for item in items if on_hold(item)}
    for repo, listed in comments.items():
        for comment in listed:
            ref = f"{repo}#{comment['number']}"
            if ref in proposed and comment["body"].startswith(INTAKE["proposal_starts"]):
                proposed[ref]["why"] = comment["body"][len(INTAKE["proposal_starts"]):].strip()
    return items + [item for item in intake or [] if not (on_hold(item) and item["github"] in proposed)]


DECISIONS = ("reject", "keep")


def decision_slug(item):
    """Name a Linear item the way the panel names it when a founder decides on it."""
    return f"linear-{item['repo'][len(LINEAR_WORK):]}-{item['number']}"


def obey_decisions(items, config):
    """Carry out each decision a founder made in the panel on a Linear item proposed for rejection, and return a line for each.

    The panel leaves a file named after the item and the choice. Rejecting
    closes the GitHub issue the card was made from, as not planned, or cancels
    a card that lives only in Linear. Keeping takes the proposal off, so the
    roles go on with it.
    """
    folder, said = STATE / "decisions", []
    key = account_env(config["intake"]["acts_as"]).get("LINEAR_API_KEY")
    for path in sorted(folder.glob("*")) if folder.exists() else []:
        slug, _, choice = path.name.rpartition(".")
        item = next((i for i in items if i.get("linear") and decision_slug(i) == slug and on_hold(i)), None)
        path.unlink()
        if not item or choice not in DECISIONS or not key:
            continue
        name = f"{item['repo'][len(LINEAR_WORK):]}-{item['number']}"
        try:
            said.append(f"{choice} on {name} by a founder, from the panel: {decide_on_linear(item, choice, key)}")
        except (linear.Unreachable, linear.Refused) as error:
            said.append(f"could not {choice} {name}: {error}")
            continue
        if choice == "reject":
            items.remove(item)
        else:
            item["labels"].discard(INTAKE["rejection"])
    return said


def decide_on_linear(item, choice, key):
    """Reject or keep one Linear item, and return what was done in a few words."""
    issue, labels = item["linear"]["id"], item["linear"]["labels"]

    def tell(text):
        linear.ask("mutation($i: CommentCreateInput!) { commentCreate(input: $i) { success } }", {"i": {"issueId": issue, "body": text}}, key=key)

    def untag(name):
        if name in labels:
            linear.ask("mutation($id: String!, $l: String!) { issueRemoveLabel(id: $id, labelId: $l) { success } }", {"id": issue, "l": labels[name]}, key=key)

    if choice == "keep":
        tell("A founder kept this. The proposal to reject it is off, and the roles go on with it.")
        untag(INTAKE["rejection"])
        return "kept"
    done = "cancelled in Linear"
    if item["github"] and item["github"].rsplit("#", 1)[0] in repos_in_scope():
        repo, number = item["github"].rsplit("#", 1)
        act(f"comment on {item['github']}", f"repos/{repo}/issues/{number}/comments",
            fields=[("body", "Rejected by a founder, from the company panel." + (f"\n\nThe reason proposed: {item['why']}" if item["why"] else ""))])
        worked, problem = act(f"close {item['github']}", f"repos/{repo}/issues/{number}", method="PATCH",
                              fields=[("state", "closed"), ("state_reason", "not_planned")])
        if not worked:
            raise linear.Refused(problem)
        done = f"closed {item['github']} as not planned"
    else:
        states = linear.ask("query($id: String!) { issue(id: $id) { team { states { nodes { id name type } } } } }", {"id": issue}, key=key)
        ends = [state for state in states["issue"]["team"]["states"]["nodes"] if state["type"] == "canceled"]
        if not ends:
            raise linear.Refused("its team has no cancelled status")
        linear.ask("mutation($id: String!, $i: IssueUpdateInput!) { issueUpdate(id: $id, input: $i) { success } }",
                   {"id": issue, "i": {"stateId": ends[0]["id"]}}, key=key)
    tell("Rejected by a founder.")
    for name in list(labels):
        untag(name)
    return done


LEAD = {"process": None, "since": 0.0}


def waiting(config):
    items = read_items(repos_in_scope())
    SEEN["intake"] = read_intake(config)
    SEEN["comments"] = read_comments(repos_in_scope(), config)
    items = with_intake(items, SEEN["intake"], SEEN["comments"])
    note_questions(items, config, SEEN["comments"])
    asks = asks_in(SEEN["comments"], config)
    for item in items:
        item["asks"] = asks.get(f"{item['repo']}#{item['number']}", [])
    runs = load_runs()
    note_plans(items, config)
    note_shipped(items, config)
    note_eval_orders(items, config)
    settle_timed_runs(items, runs, config)
    note_the_line(items, config)
    SEEN["items"] = items
    return items, decide(items, runs, config, load_marks("retries.json"))


def start_step(step, items, config):
    """Start the run a step names, and return its record."""
    ref = step["ref"]
    if ref.startswith("@"):
        return launch(step["role"], step["routine"], ref, [], "", "", config,
                      note=f"Started by the lead's timer, because {step['why']}.", record={"seen": step["seen"]})[0]
    item = next(i for i in items if f"{i['repo']}#{i['number']}" == ref)
    if item["repo"].startswith(LINEAR_WORK):
        return launch(step["role"], step["routine"], ref, step["labels"], item["url"], "", config, item.get("title", ""), work=ref)[0]
    asked, work = step.get("asks"), item.get("work", ref)
    whole = next((i for i in items if f"{i['repo']}#{i['number']}" == work), item)
    again = load_marks("let-go.json").get(ref)
    return launch(step["role"], step["routine"], ref, step["labels"], item["url"], item["repo"], config, whole.get("title", ""),
                  note="Comments to answer: " + " ".join(step["ask_urls"]) if asked else
                  f"This step ran {config['tries_per_step']} times with nothing changed. It is tried again because {again['why']}. Read that first." if again else None,
                  record={"asks": asked} if asked else {"threads": step["threads"]} if step.get("threads") else
                  {"verdict": step["verdict"]} if "verdict" in step else None, work=work)[0]


def cmd_waiting(config):
    _, decisions = waiting(config)
    for step in decisions:
        print(f"{step['action']:<8} {step['ref']:<34} {step['role']}: {step['routine']}  ({step['why']})")
    if not decisions:
        print("nothing is waiting on a role")


def cmd_start(ref, config):
    items, decisions = waiting(config)
    step = next((s for s in decisions if s["ref"] == ref), None)
    if not step:
        print(f"refused: routes.json starts nobody on {ref} as its labels stand", file=sys.stderr)
        return 1
    if step["action"] != "start":
        print(f"refused: {ref} is {step['action']}, because {step['why']}", file=sys.stderr)
        return 1
    run = start_step(step, items, config)
    print(f"started  {ref:<34} {step['role']}: {step['routine']}  (run {run['id']})")
    return 0


def cmd_trouble(config):
    _, decisions = waiting(config)
    found = trouble(decisions, load_runs())
    for run, what in found:
        noted = "noted" if note_on(run["id"]) else "new"
        print(f"{noted:<6} {run['id']}  {run['ref']:<34} {run['role']}: {run['routine']}  ({what})")
    if not found:
        print("nothing needs looking into")
    return 0


def known_run(run_id):
    return re.fullmatch(r"[\w-]+", run_id) and any(run["id"] == run_id for run in load_runs())


def cmd_output(run_id, config):
    if not known_run(run_id):
        print(f"refused: there is no run named {run_id}", file=sys.stderr)
        return 1
    log = STATE / "runs" / run_id / "log.txt"
    text = readable(log.read_text(errors="replace")) if log.exists() else "no output"
    for secret in secrets_on_this_machine():
        text = text.replace(secret, "[hidden]")
    print("\n".join(text.splitlines()[-150:]))
    return 0


def cmd_note(run_id, text, config):
    if not known_run(run_id):
        print(f"refused: there is no run named {run_id}", file=sys.stderr)
        return 1
    (STATE / "notes").mkdir(parents=True, exist_ok=True)
    (STATE / "notes" / f"{run_id}.txt").write_text(brief(text, 500) + "\n")
    print(f"noted on {run_id}")
    return 0


def cmd_runs(config):
    runs = load_runs()
    for run in runs[-30:]:
        took = minutes_since(run["started_at"]) if run["status"] == LIVE else None
        note = f"{took} min so far" if took is not None else f"exit {run.get('exit', 'unknown')}"
        print(f"{run['status']:<9} {run['ref']:<34} {run['role']}: {run['routine']}  {run['started_at']}  {note}")
    if not runs:
        print("no runs yet")


PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta http-equiv="refresh" content="5">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Agent HQ: the lead</title><style>
:root{color-scheme:light dark;--ink:#1c1d21;--soft:#6b6f76;--line:#e4e5e8;--card:#fff;--page:#f6f6f7;--ok:#1a7f4b;--warn:#b25c00;--bad:#b3261e}
@media (prefers-color-scheme:dark){:root{--ink:#ececee;--soft:#9a9ea6;--line:#2c2e33;--card:#1b1c1f;--page:#111214;--ok:#5fd08f;--warn:#f0a94a;--bad:#ff8a80}}
body{margin:0;background:var(--page);color:var(--ink);font:15px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:960px;margin:0 auto;padding:28px 20px 60px}h1{font-size:20px;margin:0}h2{font-size:14px;margin:28px 0 8px;color:var(--soft);font-weight:600}
.top{display:flex;justify-content:space-between;align-items:baseline;gap:12px;flex-wrap:wrap}.alive{font-weight:600;text-align:right}.alive a{color:inherit}.alive .sub{font-weight:400}.ok{color:var(--ok)}.warn{color:var(--warn)}.bad{color:var(--bad)}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden}.row{display:grid;grid-template-columns:150px 1fr auto;gap:12px;padding:10px 14px;border-top:1px solid var(--line);align-items:baseline}
.row:first-child{border-top:0}.who{font-weight:600}.what a{color:inherit}.sub{color:var(--soft);font-size:13px}.end{color:var(--soft);font-size:13px;white-space:nowrap;text-align:right}
.none{padding:12px 14px;color:var(--soft)}form{display:inline}button{font:inherit;font-size:13px;color:inherit;background:var(--card);border:1px solid var(--line);border-radius:7px;padding:3px 10px;margin-left:8px;cursor:pointer}@media (max-width:640px){.row{grid-template-columns:1fr}.end{text-align:left}}
</style></head><body><main><div class="top"><h1>The lead</h1><div class="alive __ALIVE_CLASS__">__ALIVE__<form method="post" action="/check"><button>Check now</button></form><div class="sub">__MIRROR__</div></div></div>
__SECTIONS__</main></body></html>"""


def section(title, rows):
    body = "".join(rows) if rows else '<div class="none">Nothing.</div>'
    return f'<h2>{html.escape(title)}</h2><div class="card">{body}</div>'


def row(who, title, url, sub, end):
    link = f'<a href="{html.escape(url, quote=True)}">{html.escape(title)}</a>' if url else html.escape(title)
    return (f'<div class="row"><div class="who">{html.escape(who)}</div><div class="what">{link}'
            f'<div class="sub">{html.escape(sub)}</div></div><div class="end">{end}</div></div>')


def eval_stale_words(item):
    """Say to a founder why an approved pull request's eval no longer stands behind the approval."""
    if item.get("eval_stale"):
        return (f"Approved, and its eval no longer covers the current commit of {item['eval_stale'].split('/')[-1]}. The eval runs again. "
                "The approval stays until you take it off")
    return f"Approved, and the latest run of its eval, {item['eval_failed'].split('/')[-1]}, failed. Comment /changes to send it back"


def stays_open_words(item):
    """Say why a brief whose tasks are all closed stays open, and what a founder can do about it."""
    return (f"Every task under it is closed, and it stays open because {item['stays_open']}. "
            "Close it on GitHub once you are satisfied, or put right what holds it")


def render_page(items, decisions, runs, config):
    """Build the status page from what GitHub shows and the record of runs."""
    titles = {f"{i['repo']}#{i['number']}": (i["title"], i["url"]) for i in items}
    titles.update({f"@{route['id']}": ("Across the queue", "") for route in config.get("timed_routes", [])})

    def named(ref):
        return titles.get(ref, (ref, ""))

    beat = STATE / "heartbeat"
    if beat.exists():
        age = minutes_since(beat.read_text().strip())
        late = age > 2 * config["lead_check_minutes"]
        alive = "The lead has stopped looking. " if late else "Watching for changes · "
        alive += f"last full look {age} min ago" if age else "looked just now"
        alive_class = "bad" if late else "ok"
    else:
        alive, alive_class = "The lead has not checked yet", "warn"
    alive = html.escape(alive)
    checks = sorted((STATE / "runs").glob("*-lead-*"))
    if checks:
        alive += f' · <a href="/log/{checks[-1].name}">output</a>'
    mirrored = STATE / "mirror-ran"
    if "LINEAR_API_KEY" not in account_env(config["mirror_acts_as"]):
        mirror = f"Linear is not being updated: no Linear key for {config['mirror_acts_as']}"
    elif mirrored.exists():
        mirror = f'Linear updated {ago(mirrored.read_text().strip())} · <a href="/log/mirror">output</a>'
    else:
        mirror = "Linear has not been updated yet"
    live = [r for r in runs if r["status"] == LIVE]
    running = []
    for r in live:
        took = minutes_since(r["started_at"])
        slow = ' <span class="warn">running long</span>' if took > config["long_run_minutes"] else ""
        doing = f" · {html.escape(r['state'])}" if r.get("state") else ""
        running.append(row(label_of(r["role"]), named(r["ref"])[0], named(r["ref"])[1], f"{r['routine']} · {r['ref']}",
                           f'{took} min{doing}{slow} · <a href="/log/{r["id"]}">output</a>'))
    yours = [row("You", named(r["ref"])[0], named(r["ref"])[1],
                 f"The {label_of(r['role']).lower()} is asking you something. Answer it in Herdr · {r['ref']}", "")
             for r in live if r.get("state") == "blocked"]
    yours += [row("You", i["title"], i["url"], f"{founder_step(i, config)} · {i['repo']}#{i['number']}", "")
              for i in items if founder_step(i, config)]
    yours += [row("You", i["title"], i["url"], f"{stays_open_words(i)} · {i['repo']}#{i['number']}", "") for i in items if i.get("stays_open")]
    yours += [row("You", i["title"], i["url"], f"{eval_stale_words(i)} · {i['repo']}#{i['number']}", "") for i in items
              if i.get("eval_stale") or i.get("eval_failed")]
    yours += [row("You", i["title"], i["url"], f"{count_of(i['threads']['yours'])} you opened: answered and still open. Resolve on GitHub, or "
                                                 f"reply there · {i['repo']}#{i['number']}", "")
              for i in items if (i.get("threads") or {}).get("yours")]
    attention = [row(label_of(r["role"]), named(r["ref"])[0], named(r["ref"])[1],
                     f"{r['routine']} · {r['ref']}" + (f" · The lead: {note_on(r['id'])}" if note_on(r["id"]) else ""),
                     f'<span class="bad">{html.escape(what)}</span> · <a href="/log/{r["id"]}">output</a>')
                 for r, what in trouble(decisions, runs)]
    attention += [row("Lead", i["title"], i["url"], f"{i['repo']}#{i['number']}", f'<span class="bad">{html.escape(what)}</span>')
                  for i, what in check_problems(items, config)]
    queued = [row(label_of(s["role"]), named(s["ref"])[0], named(s["ref"])[1], f"{s['routine']} · {s['ref']}",
                  "starting now" if s["action"] == "start" else html.escape(s["why"]))
              for s in decisions if s["action"] in ("start", "queued", "off")]
    recent = []
    for r in [r for r in runs if r["status"] != LIVE][-12:][::-1]:
        how = f'<span class="bad">{html.escape(r["trouble"])}</span>' if r.get("trouble") else "finished" if r["status"] == DONE and r.get("exit") == 0 else (
            f'<span class="bad">ended with exit {r.get("exit")}</span>' if r["status"] == DONE else '<span class="bad">died</span>')
        recent.append(row(label_of(r["role"]), named(r["ref"])[0], named(r["ref"])[1], f"{r['routine']} · {r['ref']} · started {ago(r['started_at'])}",
                          f'{how} · <a href="/log/{r["id"]}">output</a>'))
    sections = (section("Running now", running) + section("Waiting on you", yours) + section("Needs attention", attention)
                + section("Waiting to start", queued) + section("Recent runs", recent))
    return (PAGE.replace("__ALIVE__", alive).replace("__ALIVE_CLASS__", alive_class).replace("__MIRROR__", mirror)
            .replace("__SECTIONS__", sections))


def stage_of(item, config):
    """Say in a few words where a brief, a task or a pull request stands, from its labels."""
    kind = "pull request" if item["is_pull_request"] else "brief" if BRIEF in item["labels"] else "eval" if is_eval(item, config) else "task"
    if item.get("asked") and item["asked"] != ref_of(item):
        return f"Held until you answer the question on {item['asked'].split('/')[-1]}"
    if item.get("stays_open"):
        return "Every task is closed. Stays open for you"
    if item.get("shipped"):
        return "Every task has shipped. The feature owner checks it against the brief"
    if item.get("checks"):
        signed = reviewers_signed(config["sign_off"])
        return {"running": f"{signed}. Waits for its checks", "unreadable": f"{signed}. Its checks can't be read, so it waits",
                "failed again": f"{signed}. Its checks still fail, so it waits"}[item["checks"]["state"]]
    if item.get("threads"):
        signed, threads = reviewers_signed(config["sign_off"]), item["threads"]
        if threads["state"] == "unreadable":
            return f"{signed}. Its review threads can't be read, so it waits"
        pronoun = "it" if threads["open"] == 1 else "them"
        return (f"{signed}. {count_of(threads['open'])} still open: "
                + (f"the builder answers {pronoun}" if threads["to_answer"] else f"waits for you to resolve {pronoun}"))
    words = next((words for label, words in config["stages"][kind] if label in item["labels"]), "")
    if kind == "eval" and item.get("eval_verdict") and item["eval_verdict"] != eval_issue.NOT_RUN:
        words += f". Last run: {re.sub(r'[(]https?://[^)]*[)]', '', item['eval_verdict']).replace('[', '').replace(']', '').rstrip('.')}"
    return words


def company_state(items, decisions, runs, config):
    """Describe the company for the Herdr panel: what waits on a founder, each brief with its roles, and what needs attention."""
    by_ref = {f"{item['repo']}#{item['number']}": item for item in items}
    sessions = [load_session(path.stem) for path in sorted((STATE / "sessions").glob("*.json"))] if (STATE / "sessions").exists() else []

    def short(ref):
        return ref.split("/")[-1]

    def space(work):
        return space_for(work, work, "")["id"]

    def roles_on(work):
        found = {}
        for record in sessions:
            if record.get("work") == work:
                found[record["role"]] = {"terminal": record.get("terminal")}
        for run in runs:
            if run.get("work", run["ref"]) == work and run["role"] != "lead":
                entry = found.setdefault(run["role"], {"terminal": None})
                entry.update(routine=run["routine"], live=run["status"] == LIVE, started=run["started_at"], told=run.get("state"))
        listed = []
        for role in [name for name in config["roles"] if name in found]:
            entry = found[role]
            live = bool(entry.get("live"))
            state = "blocked" if live and entry.get("told") == "blocked" else "working" if live else "idle" if entry["terminal"] else "asleep"
            listed.append({"role": label_of(role), "terminal": entry["terminal"], "live": live, "state": state,
                           "routine": entry.get("routine", ""), "minutes": minutes_since(entry["started"]) if live else None})
        return listed

    held = {step["ref"]: step["held"] for step in decisions if step.get("held")}
    let_go = load_marks("let-go.json")

    def stage(ref, item):
        """Say where an item stands, with what holds its next step or why a stuck step is being tried again."""
        if ref in held:
            return held[ref]
        return stage_of(item, config) + (f". Tried again, because {let_go[ref]['why']}" if ref in let_go else "")

    waiting = []
    for run in runs:
        if run["status"] == LIVE and run.get("state") == "blocked":
            work = run.get("work", run["ref"])
            record = next((s for s in sessions if s.get("work") == work and s.get("role") == run["role"]), {})
            whole = by_ref.get(work) or by_ref.get(run["ref"]) or {}
            waiting.append({"title": whole.get("title") or short(run["ref"]), "url": whole.get("url", ""), "space": space(work), "work": work,
                            "what": f"The {label_of(run['role']).lower()} is asking you something. Answer in its tab.",
                            "terminal": record.get("terminal"), "role": label_of(run["role"])})
    for item in items:
        yours = (item.get("threads") or {}).get("yours")
        if yours:
            waiting.append({"title": item["title"], "url": item["url"], "work": item.get("work", ref_of(item)), "command": None, "choices": [],
                            "repo": item["repo"], "number": item["number"],
                            "what": f"{count_of(yours)} you opened {'has' if yours == 1 else 'have'} an answer and {'is' if yours == 1 else 'are'} "
                                    f"still open. Resolve {'it' if yours == 1 else 'them'} on GitHub, or reply there. The sign-off waits · "
                                    f"{short(item['repo'])}#{item['number']}"})
        if item.get("eval_stale") or item.get("eval_failed"):
            waiting.append({"title": item["title"], "url": item["url"], "work": item.get("work", ref_of(item)), "command": None, "choices": [],
                            "repo": item["repo"], "number": item["number"], "what": f"{eval_stale_words(item)} · {short(item['repo'])}#{item['number']}"})
        if item.get("stays_open"):
            waiting.append({"title": item["title"], "url": item["url"], "work": item.get("work", ref_of(item)), "command": None, "choices": [],
                            "repo": item["repo"], "number": item["number"], "what": f"{stays_open_words(item)} · {short(item['repo'])}#{item['number']}"})
        rule = founder_rule(item, config)
        if not rule:
            continue
        name = f"{short(item['repo'])}-{item['number']}" if item.get("linear") else f"{short(item['repo'])}#{item['number']}"
        entry = {"title": item["title"], "url": item["url"], "work": item.get("work", f"{item['repo']}#{item['number']}"),
                 "what": f"{rule['what']} · {name}", "command": rule.get("command"),
                 "choices": rule.get("choices") or ([rule["command"]] if rule.get("command") else [])}
        if on_hold(item):
            entry["what"] = f"Proposed for rejection: {brief(item.get('why') or 'the reason is in its comments', 280)} · {name}"
        if item.get("asked") == ref_of(item):
            held = [short(ref_of(other)) for other in items if other.get("asked") == ref_of(item) and other is not item]
            entry["what"] = (f"A role asks: {brief(item.get('question') or 'the question is in its comments', 400)} · "
                             f"Answer with a comment that starts /answer · {name}" + (f" · Holds {', '.join(held)}" if held else ""))
        if item.get("linear"):
            entry["decision"] = decision_slug(item)
        else:
            entry.update(repo=item["repo"], number=item["number"])
        waiting.append(entry)
    briefs = []
    for ref, item in sorted(by_ref.items(), key=lambda pair: (pair[1]["repo"], pair[1]["number"])):
        if BRIEF not in item["labels"] or item["is_pull_request"]:
            continue
        parts = [{"short": short(other), "title": part["title"], "url": part["url"], "stage": stage(other, part),
                  "kind": "pull request" if part["is_pull_request"] else "eval" if is_eval(part, config) else "task"}
                 for other, part in sorted(by_ref.items()) if part.get("work") == ref and other != ref]
        briefs.append({"ref": ref, "short": short(ref), "title": item["title"], "url": item["url"], "stage": stage(ref, item),
                       "space": space(ref), "parts": parts, "roles": roles_on(ref),
                       "waits": sum(1 for wait in waiting if wait["work"] == ref)})
    briefs.sort(key=lambda brief: not any(role["live"] for role in brief["roles"]))
    attention = [{"role": label_of(run["role"]), "short": short(run["ref"]), "what": what, "note": note_on(run["id"]), "run": run["id"],
                  "url": (by_ref.get(run["ref"]) or {}).get("url", "")} for run, what in trouble(decisions, runs)]
    attention += [{"role": "Lead", "short": short(ref_of(item)), "what": what, "note": "", "run": None, "url": item["url"]}
                  for item, what in check_problems(items, config)]
    return {"waiting": waiting, "briefs": briefs, "attention": attention}


WROTE = {"body": None, "at": 0.0}


def write_state(config):
    """Keep state.json, which the Herdr panel reads, up to date. It is rewritten when something changed, and every half minute."""
    if SEEN["items"] is None:
        return
    runs = load_runs()
    body = company_state(SEEN["items"], decide(SEEN["items"], runs, config, load_marks("retries.json")), runs, config)
    if body == WROTE["body"] and time.time() - WROTE["at"] < 30:
        return
    WROTE.update(body=body, at=time.time())
    scratch = STATE / "state.json.new"
    scratch.write_text(json.dumps(dict(body, written_at=stamp()), indent=1))
    scratch.replace(STATE / "state.json")


def cmd_ready(config):
    """Check this machine for what the lead and the roles need, and say what is missing."""
    missing = 0

    def say(state, text):
        nonlocal missing
        missing += state == "missing"
        print(f"{state:<8} {text}")

    def version(program):
        try:
            done = subprocess.run([program, "--version"], capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return (done.stdout or done.stderr).strip().splitlines()[0] if done.returncode == 0 else None

    say("ok" if version("gh") else "missing", f"gh: {version('gh') or 'not installed'}")
    for repo in repos_in_scope():
        can = reach(repo, dict(os.environ))
        say("missing" if can == "none" else "ok", f"the lead's sign-in can{'' if can != 'none' else chr(39) + 't'} read {repo}")
    for name, command in config["commands"].items():
        users = sorted(e for e, entry in config["roles"].items() if entry["runs_on"] == name)
        found = version(command[0])
        say("ok" if found else "missing", f"{command[0]}: {found or 'not installed'}, used by {', '.join(users)}")
    billing = [name for name in API_BILLING if os.environ.get(name)]
    if billing:
        say("warning", f"{', '.join(billing)} is set in this shell. Runs have it taken out, so Claude uses your plan and never bills the API")
    if config.get("runner") == "herdr":
        found = herdr_core.program()
        say("ok" if found else "missing", f"hc: {version(found)}" if found else "herdr-core is not installed. Run tools/setup")
        if found:
            up = herdr_core.server_is_up()
            say("ok" if up else "warning", "herdr-core is running" if up else "herdr-core is not running. `up` starts it")
    for account in sorted({entry["acts_as"] for entry in config["roles"].values()}):
        path = STATE / "accounts" / f"{account}.env"
        users = sorted(e for e, entry in config["roles"].items() if entry["acts_as"] == account)
        if not path.exists():
            say("warning", f"no {path}: {', '.join(users)} will use this machine's own sign-ins")
        elif path.stat().st_mode & 0o077:
            say("warning", f"{path} can be read by other users of this machine; run chmod 600 on it")
        else:
            say("ok", f"{path}: {', '.join(sorted(account_env(account)))} for {', '.join(users)}")
    if "LINEAR_API_KEY" in account_env(config["mirror_acts_as"]):
        say("ok", f"Linear will be kept up to date as {config['mirror_acts_as']}")
    else:
        say("warning", f"no LINEAR_API_KEY in {config['mirror_acts_as']}.env: Linear won't be kept up to date")
    print("ready" if not missing else f"not ready: {missing} missing")
    return 1 if missing else 0


def serve(port, config):
    cache = {"at": 0.0, "page": ""}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            found = re.fullmatch(r"/log/([\w-]+)", self.path)
            if found:
                log = STATE / "mirror.log" if found.group(1) == "mirror" else STATE / "runs" / found.group(1) / "log.txt"
                text = readable(log.read_text(errors="replace")) if log.exists() else "no output yet"
                for secret in secrets_on_this_machine():
                    text = text.replace(secret, "[hidden]")
                body, kind = LOG_PAGE.replace("__TEXT__", html.escape(text)).encode(), "text/html; charset=utf-8"
            elif self.path == "/":
                if time.time() - cache["at"] > 2:
                    items = SEEN["items"] if SEEN["items"] is not None else waiting(config)[0]
                    runs = load_runs()
                    cache.update(at=time.time(), page=render_page(items, decide(items, runs, config, load_marks("retries.json")), runs, config))
                body, kind = cache["page"].encode(), "text/html; charset=utf-8"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            if self.path != "/check":
                self.send_error(404)
                return
            (STATE / "check-now").touch()
            cache["at"] = 0.0
            self.send_response(303)
            self.send_header("Location", "/")
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def secrets_on_this_machine():
    """List every sign-in value kept in the account files, so none is ever shown."""
    files = (STATE / "accounts").glob("*.env") if (STATE / "accounts").exists() else []
    return [value for path in files for value in account_env(path.stem).values() if len(value) >= 8]


def scrub_run_folders():
    """Take any sign-in out of the run files an earlier version of this tool wrote."""
    for path in (STATE / "runs").glob("*/run.json") if (STATE / "runs").exists() else []:
        spec = json.loads(path.read_text())
        if "sign_ins" in spec:
            del spec["sign_ins"]
            path.write_text(json.dumps(spec))


def brief(value, limit=220):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit] + " …"


def readable(log):
    """Turn a run's output into lines a person can follow, step by step as the agent works.

    Claude and Antigravity each print one JSON event per line when asked to.
    Each is shown as what the agent said, what it did, or how the run ended.
    Any other line is shown as it is.
    """
    lines, said = [], {}
    for event, raw in events_in(log):
        if event is None:
            lines.append(raw)
            continue
        blocks = (event.get("message") or {}).get("content")
        step = event.get("step_update")
        if event.get("type") == "assistant" and isinstance(blocks, list):
            for block in blocks:
                if block.get("type") == "text" and block.get("text", "").strip():
                    lines.append(block["text"].strip())
                elif block.get("type") == "tool_use":
                    lines.append(f"  > {block.get('name', 'tool')}: {brief(block.get('input', ''))}")
        elif event.get("type") == "user" and isinstance(blocks, list):
            for block in blocks:
                if block.get("type") == "tool_result":
                    content = block.get("content", "")
                    if isinstance(content, list):
                        content = " ".join(part.get("text", "") for part in content if isinstance(part, dict))
                    lines.append(f"    {'failed: ' if block.get('is_error') else ''}{brief(content, 160)}")
        elif event.get("type") == "result":
            took = f" after {round(event['duration_ms'] / 60000, 1)} min" if isinstance(event.get("duration_ms"), (int, float)) else ""
            lines.append(f"\n--- {'ended with an error' if event.get('is_error') else 'finished'}{took} ---")
        elif isinstance(step, dict):
            index = step.get("step_index")
            said[index] = said.get(index, "") + (step.get("text_delta") or "")
            if step.get("state") == "DONE" and step.get("step_type") == "agent_response" and said[index].strip():
                lines.append(said[index].strip())
            elif step.get("state") == "DONE" and step.get("step_type") == "tool":
                lines.append(f"  > {step.get('tool_name', 'tool')}: {brief(step.get('tool_info', ''))}")
        elif isinstance(event.get("result"), dict):
            result = event["result"]
            took = f" after {round(result['duration_seconds'] / 60, 1)} min" if isinstance(result.get("duration_seconds"), (int, float)) else ""
            ended = "finished" if result.get("status") == "SUCCESS" else f"ended as {result.get('status')}: {brief(result.get('error', ''))}"
            lines.append(f"\n--- {ended}{took} ---")
    return "\n".join(lines) if lines else "no output yet"


LOG_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta http-equiv="refresh" content="5">
<title>Output</title><style>:root{color-scheme:light dark}body{margin:20px;font:13px/1.5 ui-monospace,Menlo,monospace}
pre{white-space:pre-wrap;word-break:break-word}a{font-family:system-ui,sans-serif}</style></head>
<body><a href="/">Back to the lead</a><pre>__TEXT__</pre><script>scrollTo(0, document.body.scrollHeight)</script></body></html>"""


def forget_old_checks(keep=20):
    """Delete the folders of the lead's own earlier checks, keeping the latest few for their output."""
    for folder in sorted((STATE / "runs").glob("*-lead-*"))[:-keep]:
        shutil.rmtree(folder, ignore_errors=True)


def run_mirror(config):
    """Run the Linear mirror as its account, if this machine holds that account's Linear key."""
    env = account_env(config["mirror_acts_as"])
    if "LINEAR_API_KEY" not in env:
        return
    with open(STATE / "mirror.log", "wb") as log:
        done = subprocess.run([sys.executable, str(HERE.parent / "linear-mirror" / "mirror.py")], env=dict(os.environ, **env),
                              stdin=subprocess.DEVNULL, stdout=log, stderr=log)
    if done.returncode == 0:
        (STATE / "mirror-ran").write_text(stamp())


def wait_for_change(config, since):
    """Wait until there is a reason to look again: a run ended, something changed on GitHub, someone pressed Check now, or time is up.

    Each pass asks GitHub one small question for each repo, so a label a
    founder sets is noticed within seconds without a full read every time.
    A pull request that waits for its checks has them read again every half
    minute, because a check that ends changes nothing GitHub lists. The wait
    ends as soon as one has failed or none is running.
    """
    asked = STATE / "check-now"
    deadline = time.time() + config["lead_check_minutes"] * 60
    looked = time.time()
    intake_seen, intake_at, checks_at = SEEN["intake"], time.time(), time.time()
    while time.time() < deadline and not asked.exists():
        time.sleep(1)
        write_state(config)
        if intake_seen is not None and time.time() - intake_at >= config["intake"]["look_every_seconds"]:
            intake_at = time.time()
            now_there = read_intake(config)
            if now_there is not None and [(i["repo"], i["number"], sorted(i["labels"])) for i in now_there] != [
                    (i["repo"], i["number"], sorted(i["labels"])) for i in intake_seen]:
                break
        if time.time() - looked >= config["look_every_seconds"]:
            looked = time.time()
            if any(changed_since(repo, since) for repo in repos_in_scope()):
                break
        if CHECKS_WAIT and time.time() - checks_at >= config["sign_off"]["checks"]["look_every_seconds"]:
            checks_at = time.time()
            passed = config["sign_off"]["checks"]["passed"]
            if any((found := checks_of(repo, commit, passed)).get("failed") or not found.get("running") for repo, commit in CHECKS_WAIT.values()):
                break
    asked.unlink(missing_ok=True)


def wake_lead(decisions, config):
    """Start the lead's agent on trouble it has not looked into yet. One at a time, and never in the way of other runs."""
    process = LEAD["process"]
    if process and process.poll() is None:
        if time.time() - LEAD["since"] < config["lead_check_limit_minutes"] * 60:
            return
        process.kill()
        print(f"{stamp()} the lead ran past its limit and was stopped", flush=True)
    runs = load_runs()
    fresh = [run for run, _ in trouble(decisions, runs)
             if not run.get("lead_saw") and minutes_since(run.get("ended_at", run["started_at"])) <= config.get("trouble_is_news_minutes", 60)]
    if not fresh:
        return
    for run in fresh:
        run["lead_saw"] = True
    save_runs(runs)
    _, LEAD["process"] = launch("lead", "Look into trouble", "", [], "", "", config,
                                note="Runs to look into: " + " ".join(run["id"] for run in fresh))
    LEAD["since"] = time.time()
    forget_old_checks()
    print(f"{stamp()} woke the lead to look into {len(fresh)} run(s)", flush=True)


UNREAD = {}
SAID_ON_ORDER = {}


def eval_order_lines(items, decisions, config):
    """Return the lines to print about final evals and their order, each only once while it stays true.

    One says that a task a final eval depends on can't be read. The other says
    that a brief with several tasks, one of whose pull requests waits for its
    final eval, declares no order, so its final evals follow only the pull
    requests that are open. A third says that a task lost its section, which
    holds every final eval of its brief.
    """
    lines, now_true = [], {}
    by_ref = {ref_of(item): item for item in items}
    for step in decisions:
        item = by_ref.get(step["ref"])
        if not item or not eval_route(item, config):
            continue
        if item.get("order_unread"):
            now_true[step["ref"]] = f"{step['ref']}: its final eval is held, because {item['order_unread']}"
        brief = by_ref.get(item.get("work"))
        if brief and not declared(item, items) and brief.get("sub_issues", 0) >= 2 and not item.get("eval_orphan"):
            now_true[ref_of(brief)] = (f"{ref_of(brief)} has {brief['sub_issues']} tasks and says nothing about how their final evals run, so a final eval "
                                       f"waits only for the pull requests of the work that are open now. tools/task/order.py sets the order")
    for item in items:
        if item.get("order_lost"):
            now_true[ref_of(item)] = (f"{ref_of(item)} had a section on how its final eval runs and it is gone from its body, so every final eval of "
                                      f"{item['work']} is held. Set it again with tools/task/order.py, or a founder comments /retry on it")
    for key, line in now_true.items():
        if SAID_ON_ORDER.get(key) != line:
            lines.append(line)
    SAID_ON_ORDER.clear()
    SAID_ON_ORDER.update(now_true)
    return lines


def look_once(arguments, config):
    """Take one full look, obey new commands, start every run that is due, and wake the lead only for trouble.

    Return when the look began. Linear and old sessions are brought up to date
    last, so a founder's command is acted on before anything slower. Starting a
    run needs no agent: the table in routes.json has one answer.
    """
    (STATE / "decisions").mkdir(parents=True, exist_ok=True)
    looked = stamp()
    (STATE / "heartbeat").write_text(looked)
    try:
        items, decisions = waiting(config)
    except SystemExit:
        run_mirror(config)
        return looked
    if "--no-lead" not in arguments:
        moved = follow_cards(items, config)
        for line in moved:
            print(f"{stamp()} {line}", flush=True)
        obeyed = obey_commands(items, SEEN["comments"], config) + obey_decisions(items, config) + tidy_after_merges(items, config)
        obeyed += close_finished_evals(items, config)
        if obeyed:
            note_questions(items, config)
        obeyed += close_shipped_briefs(items, config)
        try:
            obeyed += obey_reviews(items, read_reviews(items, config), config)
        except SystemExit:
            pass
        obeyed += send_back_without_a_task(items, config)
        obeyed += settle_sign_offs(items, config)
        obeyed += settle_eval_results(items, config)
        obeyed += let_stuck_steps_go(items, SEEN["comments"], config)
        for line in obeyed:
            print(f"{stamp()} {line}", flush=True)
        if obeyed or any((item.get("threads") or {}).get("to_answer") for item in items):
            note_questions(items, config)
            runs = load_runs()
            note_plans(items, config, again=True)
            note_eval_orders(items, config)
            decisions = decide(items, runs, config, load_marks("retries.json"))
        for step in decisions:
            if step["action"] == "start":
                try:
                    run = start_step(step, items, config)
                    print(f"{stamp()} started {label_of(step['role']).lower()} on {step['ref']}: {step['routine']} (run {run['id']})", flush=True)
                except (SystemExit, OSError) as error:
                    print(f"{stamp()} could not start {step['role']} on {step['ref']}: {error}", flush=True)
        wake_lead(decisions, config)
    unread = {ref_of(item): item["plans_unread"] for item in items if item.get("plans_unread")}
    for ref, why in unread.items():
        if UNREAD.get(ref) != why:
            print(f"{stamp()} {ref}: the issues under it can't be read, so the planner isn't started on it. GitHub said: {why}", flush=True)
    UNREAD.clear()
    UNREAD.update(unread)
    for line in eval_order_lines(items, decisions, config) + old_flow_lines(items, config):
        print(f"{stamp()} {line}", flush=True)
    write_state(config)
    run_mirror(config)
    close_finished_terminals(config)
    tidy_sessions(items, config)
    return looked


def cmd_up(arguments, config):
    port = int(arguments[arguments.index("--port") + 1]) if "--port" in arguments else 4000
    STATE.mkdir(parents=True, exist_ok=True)
    lock = STATE / "lead.pid"
    if lock.exists() and lock.read_text().strip().isdigit() and process_is_alive(int(lock.read_text())):
        print(f"refused: a lead is already running on this machine (process {lock.read_text().strip()})", file=sys.stderr)
        return 1
    lock.write_text(str(os.getpid()))
    scrub_run_folders()
    if config.get("runner") == "herdr":
        lent = os.environ.get("AGENT_HQ_LENT", "").split(",")
        clean = {key: value for key, value in os.environ.items() if key not in lent}
        if not herdr_core.start_server(env=clean):
            print("refused: herdr-core is not running and could not be started. Run tools/setup.", file=sys.stderr)
            lock.unlink()
            return 1
    if "--only" in arguments:
        os.environ["AGENT_HQ_ONLY"] = arguments[arguments.index("--only") + 1]
        config["only"] = os.environ["AGENT_HQ_ONLY"].split(",")
    if "--no-page" in arguments:
        print("no status page: the Herdr panel shows the same things", flush=True)
    else:
        serve(port, config)
        print(f"status page: http://localhost:{port}", flush=True)
    try:
        while True:
            wait_for_change(config, look_once(arguments, config))
    except KeyboardInterrupt:
        print("\nThe lead has stopped. Runs already going carry on.", flush=True)
        return 0
    finally:
        lock.unlink(missing_ok=True)


def main():
    arguments = sys.argv[1:]
    if arguments[:1] == ["_as"] and "--" in arguments:
        return run_as(arguments[1:])
    config = json.loads((HERE / "routes.json").read_text())
    if arguments[:1] not in (["_run"], ["_herdr"]):
        own = run_sign_ins(config["roles"]["lead"]["acts_as"], config)
        os.environ.update(own)
        if own:
            os.environ["AGENT_HQ_LENT"] = ",".join(own)
    if os.environ.get("AGENT_HQ_ONLY"):
        config["only"] = os.environ["AGENT_HQ_ONLY"].split(",")
        unknown = [name for name in config["only"] if name not in config["roles"]]
        if unknown:
            print(f"refused: routes.json has no role named {', '.join(unknown)}", file=sys.stderr)
            return 1
    if arguments[:1] == ["waiting"] and len(arguments) == 1:
        return cmd_waiting(config)
    if arguments[:1] == ["start"] and len(arguments) == 2:
        return cmd_start(arguments[1], config)
    if arguments[:1] == ["runs"] and len(arguments) == 1:
        return cmd_runs(config)
    if arguments[:1] == ["trouble"] and len(arguments) == 1:
        return cmd_trouble(config)
    if arguments[:1] == ["output"] and len(arguments) == 2:
        return cmd_output(arguments[1], config)
    if arguments[:1] == ["note"] and len(arguments) >= 3:
        return cmd_note(arguments[1], " ".join(arguments[2:]), config)
    if arguments[:1] == ["ready"] and len(arguments) == 1:
        return cmd_ready(config)
    if arguments[:1] == ["up"]:
        return cmd_up(arguments[1:], config)
    if arguments[:1] == ["_run"] and len(arguments) == 2:
        return run_in_folder(arguments[1])
    if arguments[:1] == ["_herdr"] and len(arguments) == 2:
        return run_in_herdr(arguments[1])
    if arguments[:1] == ["try-herdr"] and len(arguments) <= 2 and arguments[1:] in ([], ["claude"], ["agy"]):
        return cmd_try_herdr((arguments[1:] or [None])[0], config)
    print(__doc__.strip(), file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main() or 0)
