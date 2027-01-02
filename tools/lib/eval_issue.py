"""Reads and writes an eval issue: the GitHub issue that holds the final eval of a group of pull requests, under its brief.

tools/eval/open.py writes it from the planner's file, so every eval issue has
these sections in this order. The planner writes the four in the middle. The
tool adds the link to the brief, the group block in "What is evaluated", and
the marked lines under "Verdict" and "Run history", which tools/eval/verdict.py
keeps up to date.

    Brief: https://github.com/your-org/product-app/issues/1150

    ## Verdict

    <!-- eval-verdict -->
    No run yet.
    <!-- /eval-verdict -->

    ## What is evaluated

    A person who renames a list sees the new name in the heading.
    Where it runs: the staging site, in the company's test account.

    <!-- eval-group: written by tools/eval/open.py. Change it with that tool, not by hand. -->
    - Tasks: your-org/product-app#1103, your-org/product-web#273
    - Runs after: your-org/product-api#571
    <!-- /eval-group -->

    ## Cases

    ### C1. Renaming a list shows the new name
    Situation: why it matters.
    Steps:
    1. What a person does.
    Pass criteria:
    - Something that can be seen.
    Evidence: a recording of the rename, and the list read from the database.
    Before and after: yes

    ## Regression checks

    ### R1. Opening the list after a rename
    (the same five fields)

    ## Out of scope and risks

    What this eval won't prove, and why.

    ## Run history

    <!-- eval-history -->
    No run yet.
    <!-- /eval-history -->

A field's label may be bold, as **Pass criteria:** or **Pass criteria**:, and
reads the same. A section with no checks says "None.".
"""
import re

import eval_order

LABEL = "agent-eval"
SECTIONS = ["Verdict", "What is evaluated", "Cases", "Regression checks", "Out of scope and risks", "Run history"]
PLANNED = SECTIONS[1:5]
FIELDS = ["Situation", "Steps", "Pass criteria", "Evidence", "Before and after"]
LISTS = {"Steps", "Pass criteria"}
VERDICT = ("<!-- eval-verdict -->", "<!-- /eval-verdict -->")
HISTORY = ("<!-- eval-history -->", "<!-- /eval-history -->")
NOT_RUN = "No run yet."
VERDICTS = ("Passed", "Failed", "Not proven")
HEADING = re.compile(r"^## (.+?)\s*$", re.MULTILINE)
CASE = re.compile(r"^### ([A-Z])(\d+)\.\s+(.+?)\s*$", re.MULTILINE)
FIELD = re.compile(r"^\**(" + "|".join(FIELDS) + r")\**:\**\s*(.*)$")
ITEM = re.compile(r"^\s*(?:[-*]|\d+[.)])\s+(.*)$")


class Unreadable(ValueError):
    """What makes a plan file or an eval issue's body impossible to read, in words for the planner."""


def sections_of(text):
    """Split Markdown at its "## " headings. Return [(heading, text under it)], in order. Text before the first heading is left out."""
    text = (text or "").replace("\r\n", "\n")
    found = list(HEADING.finditer(text))
    return [(match.group(1), text[match.end():found[index + 1].start() if index + 1 < len(found) else len(text)].strip())
            for index, match in enumerate(found)]


def cases_of(text, letter, where):
    """Read the cases, or the regression checks, of one section. Return a list of dicts, in order.

    Each starts with a "### C1. Name" line, where the letter is C for a case
    and R for a regression check, numbered from 1 with no gap. Each has the
    five fields, and a list under "Steps" and under "Pass criteria".
    """
    heads = list(CASE.finditer(text))
    if not heads:
        if text.strip() and text.strip().lower().rstrip(".") != "none":
            raise Unreadable(f"{where} has text that isn't a \"### {letter}1. Name\" block. Write each as one, or write None. when there is none")
        return []
    if text[:heads[0].start()].strip():
        raise Unreadable(f"{where} has text before its first \"### {letter}1.\" line")
    found = []
    for index, head in enumerate(heads):
        ref = f"{head.group(1)}{head.group(2)}"
        if head.group(1) != letter or int(head.group(2)) != index + 1:
            raise Unreadable(f"{where} has \"{ref}\" where \"{letter}{index + 1}\" comes next. Number them {letter}1, {letter}2 and so on")
        body = text[head.end():heads[index + 1].start() if index + 1 < len(heads) else len(text)]
        fields, current = {}, None
        for line in body.splitlines():
            field = FIELD.match(line.strip())
            if field:
                current = field.group(1)
                if current in fields:
                    raise Unreadable(f"{ref} has \"{current}\" twice")
                fields[current] = {"text": field.group(2).strip(), "items": []}
                continue
            if current is None:
                if line.strip():
                    raise Unreadable(f"{ref} has text before its first field. Its fields are {', '.join(FIELDS)}")
                continue
            item = ITEM.match(line)
            if current in LISTS and item:
                fields[current]["items"].append(item.group(1).strip())
            elif line.strip() and current in LISTS and fields[current]["items"]:
                fields[current]["items"][-1] += " " + line.strip()
            elif line.strip():
                fields[current]["text"] = (fields[current]["text"] + " " + line.strip()).strip()
        missing = [name for name in FIELDS if name not in fields]
        if "Pass criteria" in missing or ("Pass criteria" in fields and not fields["Pass criteria"]["items"]):
            raise Unreadable(f"{ref} has no pass criteria. Give it a list under \"Pass criteria:\", each something that can be seen")
        if missing:
            raise Unreadable(f"{ref} has no \"{missing[0]}:\" field")
        if not fields["Steps"]["items"]:
            raise Unreadable(f"{ref} has no steps. Give it a numbered list under \"Steps:\"")
        for name in ("Situation", "Evidence"):
            if not fields[name]["text"]:
                raise Unreadable(f"{ref} says nothing after \"{name}:\"")
        compare = fields["Before and after"]["text"].lower().rstrip(".")
        if compare not in ("yes", "no"):
            raise Unreadable(f"{ref} says \"{fields['Before and after']['text']}\" after \"Before and after:\". Write yes or no")
        found.append({"id": ref, "name": head.group(3), "situation": fields["Situation"]["text"], "steps": fields["Steps"]["items"],
                      "criteria": fields["Pass criteria"]["items"], "evidence": fields["Evidence"]["text"], "compare": compare == "yes",
                      "text": text[head.start():heads[index + 1].start() if index + 1 < len(heads) else len(text)].strip()})
    return found


def plan_of(text, whole=False):
    """Read the planner's four sections from a file, or from an eval issue's body with `whole`. Return a dict, or raise Unreadable.

    The dict has "what", "cases", "checks" and "risks", and the text of each
    section under "texts", with the group block left out of "What is evaluated".
    """
    found = sections_of(text)
    names = [name for name, _ in found]
    wanted = SECTIONS if whole else PLANNED
    if names != wanted:
        extra = [name for name in names if name not in wanted]
        if extra:
            raise Unreadable(f"it has a section \"{extra[0]}\", and an eval has only {', '.join(wanted)}")
        missing = [name for name in wanted if name not in names]
        if missing:
            raise Unreadable(f"it has no section \"## {missing[0]}\"")
        raise Unreadable(f"its sections are out of order. They go {', '.join(wanted)}")
    texts = dict(found)
    what = texts["What is evaluated"]
    start, end = eval_order.GROUP["start_mark"].search(what), eval_order.GROUP["end_mark"].search(what)
    if start and end and start.start() < end.start():
        what = (what[:start.start()] + what[end.end():]).strip()
    elif start or end:
        raise Unreadable("its group block in \"What is evaluated\" has a marker out of place")
    if not what:
        raise Unreadable("\"What is evaluated\" is empty. Say the outcome in one sentence, in a person's words, and where it runs")
    cases = cases_of(texts["Cases"], "C", "\"Cases\"")
    if not cases:
        raise Unreadable("\"Cases\" has no case. Each starts with a line such as \"### C1. What it shows\"")
    checks = cases_of(texts["Regression checks"], "R", "\"Regression checks\"")
    if not texts["Out of scope and risks"]:
        raise Unreadable("\"Out of scope and risks\" is empty. Say what this eval won't prove, and why")
    return {"what": what, "cases": cases, "checks": checks, "risks": texts["Out of scope and risks"],
            "texts": dict(texts, **{"What is evaluated": what})}


def marked(body, marks):
    """Return the text between a pair of marker lines, or None when the body lacks them or has them out of place."""
    body = (body or "").replace("\r\n", "\n")
    if body.count(marks[0]) != 1 or body.count(marks[1]) != 1 or body.index(marks[0]) > body.index(marks[1]):
        return None
    return body.split(marks[0], 1)[1].split(marks[1], 1)[0].strip()


def put_marked(body, marks, text):
    """Return the body with the text between a pair of marker lines replaced. Raise Unreadable when the markers are missing or out of place."""
    body = (body or "").replace("\r\n", "\n")
    if marked(body, marks) is None:
        raise Unreadable(f"its body has lost the marker lines {marks[0]} and {marks[1]}, or has them out of place")
    before, rest = body.split(marks[0], 1)
    return f"{before}{marks[0]}\n{text.strip()}\n{marks[1]}{rest.split(marks[1], 1)[1]}"


def write(brief_url, plan, tasks, after, verdict=NOT_RUN, history=NOT_RUN):
    """Write an eval issue's body from the planner's sections, its group, and its verdict line and run history."""
    texts = plan["texts"]
    group = eval_order.section(tasks, after, eval_order.GROUP)
    parts = [f"Brief: {brief_url}", "## Verdict", f"{VERDICT[0]}\n{verdict}\n{VERDICT[1]}",
             "## What is evaluated", f"{texts['What is evaluated']}\n\n{group}"]
    for name in PLANNED[1:]:
        parts += [f"## {name}", texts[name] or "None."]
    parts += ["## Run history", f"{HISTORY[0]}\n{history}\n{HISTORY[1]}"]
    return "\n\n".join(parts) + "\n"


def read(body):
    """Read an eval issue's body. Return a dict.

    It always has "group": eval_order.read's answer for the group block, None
    when the body has none. When the rest reads, it also has the plan's parts
    as plan_of gives them, "verdict" and "history" as the text between their
    markers, and "outcome": Passed, Failed, Not proven, or None before the
    first run. When it doesn't, it has "unreadable" with why.
    """
    found = {"group": eval_order.read(body, eval_order.GROUP)}
    try:
        found.update(plan_of(body, whole=True))
    except Unreadable as why:
        return dict(found, unreadable=str(why))
    verdict, history = marked(body, VERDICT), marked(body, HISTORY)
    if verdict is None or history is None:
        return dict(found, unreadable="its verdict line or its run history has lost its marker lines")
    outcome = next((word for word in VERDICTS if verdict.startswith(word)), None)
    return dict(found, verdict=verdict, history=history, outcome=outcome)


def checked(brief, tasks, after, own=None):
    """Check an eval's group before it is written, for an eval under `brief`. Return (why it can't be, None, None) or (None, tasks, after) named as owner/repo#number.

    Every task named has to be a task of the brief: a sub-issue that carries a
    plan label and isn't an eval. A task belongs to one eval at most, so no
    other open eval issue of the brief may name it. `own` is the eval issue's
    own name when it is being revised. The groups of every eval of the brief
    are checked together, so their merges can't wait for each other in a loop.
    """
    from github import gh_pages, issue_ref
    bad = [text for text in list(tasks) + list(after) if not eval_order.name_of(text)]
    if bad:
        return f"{bad[0]} isn't a task's address or owner/repo#number", None, None
    tasks, after = [eval_order.name_of(text) for text in tasks], [eval_order.name_of(text) for text in after]
    if not tasks:
        return "name at least one task with --task", None, None
    if len(set(tasks)) != len(tasks) or len(set(after)) != len(after):
        return "a task is named twice", None, None
    both = sorted(set(tasks) & set(after))
    if both:
        return f"{both[0]} is named as a task of this eval and as one it runs after. It can be one or the other", None, None
    repo, number = brief.split("#")
    under = {}
    for issue in gh_pages(f"read the issues under {brief}", f"repos/{repo}/issues/{number}/sub_issues"):
        ref = issue_ref(issue.get("url"))
        if ref:
            under[ref] = dict(issue, labels={label["name"] for label in issue["labels"]})
    plan = eval_order.planned_labels()
    for ref in tasks + after:
        issue = under.get(ref)
        if not issue:
            return f"{ref} isn't under {brief}. An eval covers, or runs after, tasks of its own brief", None, None
        if LABEL in issue["labels"]:
            return f"{ref} is an eval issue itself. Name the tasks it covers", None, None
        if not plan & issue["labels"]:
            return f"{ref} is under {brief} but isn't a task: it carries none of {', '.join(sorted(plan))}", None, None
    orders = {}
    for ref, issue in sorted(under.items()):
        if ref == own or LABEL not in issue["labels"] or issue.get("state") != "open":
            continue
        group = eval_order.read(issue.get("body"), eval_order.GROUP)
        if not group or "unreadable" in group:
            continue
        taken = sorted(set(group["tasks"]) & set(tasks))
        if taken:
            return f"{taken[0]} is already covered by {ref}. A task belongs to one eval", None, None
        orders[group["tasks"][0]] = {"with": group["tasks"][1:], "after": group["after"]}
    orders[tasks[0]] = {"with": tasks[1:], "after": after}
    found = eval_order.conflict(orders)
    return (f"the evals can't all run, because {found}", None, None) if found else (None, tasks, after)


def pulls_closing(repos):
    """List the open pull requests of some repos by the task each says it closes first, as the lead joins them.

    Each comes as {"ref", "url", "labels"}.
    """
    from github import closing_references, gh_pages
    found = {}
    for repo in sorted(repos):
        for pull in gh_pages(f"read the pull requests in {repo}", f"repos/{repo}/pulls?state=open"):
            closes = closing_references(pull.get("body"), repo)
            if closes:
                found.setdefault(f"{closes[0][0]}#{closes[0][1]}", []).append(
                    {"ref": f"{repo}#{pull['number']}", "url": f"https://github.com/{repo}/pull/{pull['number']}",
                     "labels": sorted(label["name"] for label in pull["labels"])})
    return found


def fetch(address):
    """Read an eval issue from GitHub by its address. Return (the issue as GitHub gives it, its name, what read() says), or raise Unreadable."""
    from github import gh
    found = eval_order.ISSUE.fullmatch((address or "").strip())
    if not found:
        raise Unreadable("give the eval issue's address, such as https://github.com/OWNER/REPO/issues/12")
    repo, number = found.groups()
    name = f"{repo}#{number}"
    issue = gh(f"read {name}", f"repos/{repo}/issues/{number}")
    if LABEL not in {label["name"] for label in issue["labels"]} or "pull_request" in issue:
        raise Unreadable(f"{name} isn't an eval issue: it doesn't carry {LABEL}")
    if issue.get("state") != "open":
        raise Unreadable(f"{name} is closed, so no run is posted on it")
    found = read(issue.get("body"))
    if "unreadable" in found:
        raise Unreadable(f"{name} can't be read: {found['unreadable']}")
    if not found["group"] or "unreadable" in found["group"]:
        raise Unreadable(f"the group of {name} can't be read: {(found['group'] or {}).get('unreadable', 'its body has no group block')}")
    return issue, name, found
