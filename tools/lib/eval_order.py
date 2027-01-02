"""Reads and writes the section of a task's body that says how its final eval runs, shared by the task tools and the lead.

A task names two things, each as a list of other tasks under the same brief:

- the tasks it is evaluated together with, on staging at once;
- the tasks whose pull requests have to merge before its final eval can run.

The section has one fixed form, written only by tools/task/open.py and
tools/task/order.py. The lead reads it from the task's body, which the list
of open issues already gives it. A section that doesn't parse is reported as
unreadable, never guessed at, so a hand edit holds the eval instead of
quietly changing who waits for whom.

    <!-- eval-order: written by tools/task/order.py. Change it with that tool, not by hand. -->
    ## Final eval order

    - Evaluated together with: your-org/product-web#273
    - Merges after: your-org/product-api#571
    <!-- /eval-order -->

The eval issue, which tools/eval/open.py writes, names its group in a block
of the same fixed form, read with the same code. GROUP is that form: its
lines name the tasks the eval covers and the tasks that merge before it runs.

    <!-- eval-group: written by tools/eval/open.py. Change it with that tool, not by hand. -->
    - Tasks: your-org/product-app#1103, your-org/product-web#273
    - Runs after: your-org/product-api#571
    <!-- /eval-group -->
"""
import json
import pathlib
import re

START = "<!-- eval-order: written by tools/task/order.py. Change it with that tool, not by hand. -->"
END = "<!-- /eval-order -->"
HEADING = "## Final eval order"
WITH = "Evaluated together with"
AFTER = "Merges after"
REF = re.compile(r"[\w.-]+/[\w.-]+#\d+")
ISSUE = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/issues/(\d+)")
SHORT = re.compile(r"([\w.-]+/[\w.-]+)#(\d+)")
ROUTES = pathlib.Path(__file__).resolve().parent.parent / "lead" / "routes.json"
START_MARK = re.compile(r"<!--\s*eval-order\b[^>]*-->")
END_MARK = re.compile(r"<!--\s*/eval-order\s*-->")
ORDER = {"start": START, "end": END, "heading": HEADING, "names": {WITH: "with", AFTER: "after"},
         "start_mark": START_MARK, "end_mark": END_MARK, "none": {"with", "after"}}
TASKS, RUNS_AFTER = "Tasks", "Runs after"
GROUP = {"start": "<!-- eval-group: written by tools/eval/open.py. Change it with that tool, not by hand. -->", "end": "<!-- /eval-group -->",
         "heading": None, "names": {TASKS: "tasks", RUNS_AFTER: "after"},
         "start_mark": re.compile(r"<!--\s*eval-group\b[^>]*-->"), "end_mark": re.compile(r"<!--\s*/eval-group\s*-->"), "none": {"after"}}


def section(together, after, form=ORDER):
    """Write the section for two lists of task names, owner/repo#number. `form` is ORDER, a task's section, or GROUP, an eval issue's block."""
    def listed(refs):
        return ", ".join(refs) if refs else "none"
    first, second = form["names"]
    head = [form["heading"], ""] if form["heading"] else []
    return "\n".join([form["start"]] + head + [f"- {first}: {listed(together)}", f"- {second}: {listed(after)}", form["end"]])


def read(body, form=ORDER):
    """Read the section from a task's body, or the group block from an eval issue's body with `form` GROUP.

    Return None when the body has no section, {"with": [...], "after": [...]}
    when it has one in the fixed form, or {"unreadable": why} when it has one
    that doesn't parse. GROUP's keys are "tasks" and "after", and its list of
    tasks can't be none.
    """
    body = (body or "").replace("\r\n", "\n")
    starts, ends = form["start_mark"].findall(body), form["end_mark"].findall(body)
    if not starts and not ends:
        return None
    if len(starts) != 1 or len(ends) != 1:
        return {"unreadable": f"it has {len(starts)} start and {len(ends)} end markers of the section, where it needs one of each"}
    inside = body.split(starts[0], 1)[1]
    if ends[0] not in inside:
        return {"unreadable": "the section's end marker comes before its start"}
    lines = [line.strip() for line in inside.split(ends[0], 1)[0].splitlines() if line.strip() and line.strip() != form["heading"]]
    found = {}
    for line in lines:
        name, _, value = line.lstrip("-* ").partition(":")
        key = form["names"].get(name.strip())
        if not key or key in found:
            return {"unreadable": f"it has a line the section doesn't allow: {line[:120]}"}
        value = value.strip()
        refs = [] if value == "none" and key in form["none"] else [part.strip() for part in value.split(",")]
        if not value or any(not REF.fullmatch(ref) for ref in refs):
            allowed = ", or none" if key in form["none"] else ""
            return {"unreadable": f"its line \"{name.strip()}\" names something that isn't a task, such as owner/repo#12{allowed}: {value[:120]}"}
        found[key] = refs
    if set(found) != set(form["names"].values()):
        first, second = form["names"]
        return {"unreadable": f"it needs a line \"{first}\" and a line \"{second}\""}
    return found


def put(body, together, after, form=ORDER):
    """Return the body with its section set to these lists: the old section replaced where it was, or a new one added at the end."""
    body = (body or "").replace("\r\n", "\n").rstrip()
    written = section(together, after, form)
    starts, ends = list(form["start_mark"].finditer(body)), list(form["end_mark"].finditer(body))
    if len(starts) == 1 and len(ends) == 1 and starts[0].start() < ends[0].start():
        return f"{body[:starts[0].start()]}{written}{body[ends[0].end():]}".rstrip() + "\n"
    if starts or ends:
        raise ValueError("the body holds a broken section, with markers out of place. Fix the body by hand first")
    return f"{body}\n\n{written}\n"


def take_out(body):
    """Return the body without its section. A body with no section comes back as it was."""
    body = (body or "").replace("\r\n", "\n")
    starts, ends = list(START_MARK.finditer(body)), list(END_MARK.finditer(body))
    if not starts and not ends:
        return body
    if len(starts) != 1 or len(ends) != 1 or starts[0].start() > ends[0].start():
        raise ValueError("the body holds a broken section, with markers out of place. Fix the body by hand first")
    return f"{body[:starts[0].start()].rstrip()}\n\n{body[ends[0].end():].lstrip()}".strip() + "\n"


def conflict(orders):
    """Say what makes a set of orders impossible to satisfy, or None.

    `orders` maps each task's name to its read section. Tasks evaluated
    together form one group, whoever names whom. A group in which one task
    has to merge before another of the same group can't be evaluated at
    once, and groups whose merges wait for each other in a loop never start.
    """
    group = {ref: ref for ref in orders}

    def top(ref):
        group.setdefault(ref, ref)
        while group[ref] != ref:
            ref = group[ref]
        return ref

    for ref, order in sorted(orders.items()):
        for other in order.get("with", []):
            group[top(other)] = top(ref)
    needs = {}
    for ref, order in sorted(orders.items()):
        for other in order.get("after", []):
            if top(other) == top(ref):
                return f"{ref} is evaluated together with {other}, and also has to merge after it"
            needs.setdefault(top(ref), set()).add(top(other))
    members = {}
    for ref in sorted(group):
        members.setdefault(top(ref), []).append(ref)
    state = {}

    def walk(node, path):
        state[node] = "on the path"
        for nxt in sorted(needs.get(node, ())):
            if state.get(nxt) == "on the path":
                loop = path[path.index(nxt):] + [nxt]
                return "the merges wait for each other in a loop: " + ", which merges after ".join(" and ".join(members[n]) for n in loop)
            if nxt not in state:
                found = walk(nxt, path + [nxt])
                if found:
                    return found
        state[node] = "done"
        return None

    for node in sorted(needs):
        if node not in state:
            found = walk(node, [node])
            if found:
                return found
    return None


def name_of(text):
    """Turn an issue's address, or owner/repo#number, into owner/repo#number. None when it is neither."""
    found = ISSUE.fullmatch(text.strip()) or SHORT.fullmatch(text.strip())
    return f"{found.group(1)}#{found.group(2)}" if found else None


def planned_labels():
    """Return the labels that make an issue under a brief a task, as routes.json names them."""
    return set(json.loads(ROUTES.read_text())["planned_when_a_task_has"])


def walk(start, known, look):
    """Find a task's group and what that group merges after, as the lead reads the sections.

    `known` maps each open task of the brief to its section, readable or not.
    `look(ref)` says what is known of any other task: (True, its section or
    None), or (False, None) when it couldn't be looked at. The group is the
    task and every task joined to it by "Evaluated together with", whoever
    names whom. Return (orders, group, after, missing): every section met, the
    group in the order it was reached with `start` first, the tasks the group
    merges after, and the tasks that couldn't be looked at.
    """
    orders, missing = dict(known), []
    group, todo, after = [], [start], []

    def visit(ref):
        if ref in orders:
            return True
        found, order = look(ref)
        if not found:
            missing.append(ref)
        elif order is not None:
            orders[ref] = order
        return found

    while todo:
        ref = todo.pop(0)
        if ref in group:
            continue
        group.append(ref)
        if not visit(ref):
            continue
        mine = orders.get(ref) or {}
        if "unreadable" in mine:
            continue
        todo += [other for other in mine.get("with", []) if other not in group]
        todo += [other for other, order in sorted(orders.items()) if ref in order.get("with", []) and other not in group]
        after += [other for other in mine.get("after", []) if other not in after]
    for ref in after:
        if ref not in group:
            visit(ref)
    return orders, group, after, missing


def checked(brief, task, together, after):
    """Check an order before it is written on `task`, a task of `brief`. Return (why it can't be, None, None) or (None, together, after) with each named as owner/repo#number.

    `task` may be a name no issue has yet, for a task about to be opened. The
    brief's sub-issues are read once, bodies included, so the sections of its
    other tasks are checked with this one.
    """
    from github import gh_pages, issue_ref
    bad = [text for text in list(together) + list(after) if not name_of(text)]
    if bad:
        return f"{bad[0]} isn't a task's address or owner/repo#number", None, None
    together, after = [name_of(text) for text in together], [name_of(text) for text in after]
    if task in together + after:
        return f"{task} can't name itself", None, None
    both = sorted(set(together) & set(after))
    if both:
        return f"{both[0]} is named as evaluated together with {task} and as merging before it. It can be one or the other", None, None
    if len(set(together)) != len(together) or len(set(after)) != len(after):
        return "a task is named twice", None, None
    repo, number = brief.split("#")
    under = {}
    for issue in gh_pages(f"read the issues under {brief}", f"repos/{repo}/issues/{number}/sub_issues"):
        ref = issue_ref(issue.get("url"))
        if ref:
            under[ref] = issue
    plan = planned_labels()
    for ref in together + after:
        issue = under.get(ref)
        if not issue:
            return f"{ref} isn't under {brief}. A task can only be evaluated with, or wait for, a task of its own brief", None, None
        if not plan & {label["name"] for label in issue["labels"]}:
            return f"{ref} is under {brief} but isn't a task: it carries none of {', '.join(sorted(plan))}", None, None
    orders = {ref: read(issue.get("body")) for ref, issue in under.items()}
    orders = {ref: order for ref, order in orders.items() if order and "unreadable" not in order}
    orders[task] = {"with": together, "after": after}
    found = conflict(orders)
    return (f"the order can't be met, because {found}", None, None) if found else (None, together, after)
