"""Reads and writes the block of an eval issue's body that names its group, shared by the eval tools and the lead.

An eval issue, which tools/eval/open.py writes, names two lists of tasks
under the same brief: the tasks whose pull requests it evaluates together, on
staging at once, and the tasks whose pull requests have to merge before it
runs. The block has one fixed form, written only by that tool. A block that
doesn't parse is reported as unreadable, never guessed at, so a hand edit
holds the eval instead of quietly changing who waits for whom.

    <!-- eval-group: written by tools/eval/open.py. Change it with that tool, not by hand. -->
    - Tasks: your-org/product-app#1103, your-org/product-web#273
    - Runs after: your-org/product-api#571
    <!-- /eval-group -->
"""
import json
import pathlib
import re

REF = re.compile(r"[\w.-]+/[\w.-]+#\d+")
ISSUE = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/issues/(\d+)")
SHORT = re.compile(r"([\w.-]+/[\w.-]+)#(\d+)")
ROUTES = pathlib.Path(__file__).resolve().parent.parent / "lead" / "routes.json"
TASKS, RUNS_AFTER = "Tasks", "Runs after"
GROUP = {"start": "<!-- eval-group: written by tools/eval/open.py. Change it with that tool, not by hand. -->", "end": "<!-- /eval-group -->",
         "heading": None, "names": {TASKS: "tasks", RUNS_AFTER: "after"},
         "start_mark": re.compile(r"<!--\s*eval-group\b[^>]*-->"), "end_mark": re.compile(r"<!--\s*/eval-group\s*-->"), "none": {"after"}}


def section(together, after, form=GROUP):
    """Write the group block for two lists of task names, owner/repo#number."""
    def listed(refs):
        return ", ".join(refs) if refs else "none"
    first, second = form["names"]
    head = [form["heading"], ""] if form["heading"] else []
    return "\n".join([form["start"]] + head + [f"- {first}: {listed(together)}", f"- {second}: {listed(after)}", form["end"]])


def read(body, form=GROUP):
    """Read the group block from an eval issue's body.

    Return None when the body has no block, {"tasks": [...], "after": [...]}
    when it has one in the fixed form, or {"unreadable": why} when it has one
    that doesn't parse. Its list of tasks can't be none.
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


def conflict(orders):
    """Say what makes a set of orders impossible to satisfy, or None.

    `orders` maps a task's name to {"with": [...], "after": [...]}: the tasks
    evaluated together with it, and the tasks that merge before. Tasks
    evaluated together form one group, whoever names whom. A group in which one task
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
