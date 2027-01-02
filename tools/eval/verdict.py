#!/usr/bin/env python3
"""Works out an eval run's verdict from its cases, and posts the run: its results comment, the verdict line, and each pull request's comment and label.

  verdict.py EVAL_URL --tested PULL_URL=COMMIT [--tested ...] [--at-fault PULL_URL ...]
             [--no-staging PULL_URL=REASON ...] [--summary TEXT] [--run FOLDER]

It reads the results tools/eval/record.py kept in FOLDER/results.json, by
default eval-run/results.json, and refuses while a case or regression check
of the eval has none. The verdict follows from them:

  every one passed                          Passed
  any one failed                            Failed
  none failed, and at least one not proven  Not proven

--tested names each open pull request the eval covers, with the commit that
was tested, and has to name every one. --at-fault names each pull request
whose code made it fail, and a failed run needs at least one. --no-staging
names a pull request that wasn't staged, such as one with no staging, and why.

Then, in this order, each step once:

1. It posts one comment on the eval issue with the run's results: the
   verdict, the date and the commit of each pull request, then each case and
   check under its id, in the eval's order. A run too long for one comment is
   posted in numbered parts, each case whole in one part.
2. It rewrites the verdict line in the eval issue's body to link the run's
   comment, the first part when there are several, and adds a line to the
   top of the run history. The rest of the body is left as it was, and so
   are its labels.
3. It comments once on each pull request with the verdict and a link.
4. It labels each pull request. Passed: agent-pr-eval-passed, or
   agent-pr-eval-skipped on one that wasn't staged. Not proven:
   agent-pr-eval-skipped. Failed: agent-pr-changes-requested on each at
   fault, and neither eval label on the others. An eval label that no longer
   holds comes off.

A pull request a founder has approved keeps its labels: taking an approval
off is a founder's call. Its comment says so, and the lead lists it for the
founders. A failed run with an approved pull request at fault asks a founder
to comment /changes on it.

FOLDER/results.json remembers each step done, so after a refusal from GitHub
the same command goes on where it stopped. Once the last step is done the run
is complete, and the folder is refused: a new run records into a new one.
Exit: 0 done, 1 refused, 2 GitHub refused a read or a change.
"""
import argparse
import datetime
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lib"))
import eval_issue  # noqa: E402
from github import act, gh  # noqa: E402

LIMIT = 65536
ROOM = LIMIT - 1536
PASSED, SKIPPED, FIX, APPROVED = "agent-pr-eval-passed", "agent-pr-eval-skipped", "agent-pr-changes-requested", "agent-pr-approved"
PULL = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)")
WORDS = {"passed": "Passed", "failed": "Failed", "not-proven": "Not proven"}


def refused(why):
    print(f"refused: {why}", file=sys.stderr)
    return 1


def verdict_of(results):
    """Work out the verdict from the result of each case and check."""
    found = set(results)
    return "Failed" if "failed" in found else "Passed" if found == {"passed"} else "Not proven"


def named(values, with_value):
    """Read PULL_URL or PULL_URL=VALUE arguments. Return ({owner/repo#number: value}, None) or (None, why not)."""
    found = {}
    for text in values:
        address, _, value = text.partition("=") if with_value else (text, "", "")
        match = PULL.fullmatch(address.strip())
        if not match:
            return None, f"{address} isn't a pull request's address, such as https://github.com/OWNER/REPO/pull/12"
        if with_value and not value.strip():
            return None, f"{text} needs =, then {'the commit tested' if with_value == 'commit' else 'the reason'}"
        if with_value == "commit" and not re.fullmatch(r"[0-9a-f]{7,40}", value.strip()):
            return None, f"{value} isn't a commit id"
        found[f"{match.group(1)}#{match.group(2)}"] = value.strip()
    return found, None


def cell(text):
    """Make text safe for one cell of a Markdown table: one line, and no column marks."""
    return " ".join(text.split()).replace("|", "\\|")


def picture(address, name):
    return f"![{name}]({address}?raw=true)"


def block(case, result):
    """Write one case's or check's part of the results comment."""
    lines = [f"### {case['id']}. {case['name']}", "", f"**{WORDS[result['result']]}.** {result['note']}"]
    if result.get("evidence"):
        lines += [""] + [picture(address, pathlib.Path(address).stem) for address in result["evidence"]]
    before, after = result.get("before") or [], result.get("after") or []
    if before or after:
        lines += ["", "| Before: the mainline | After: this change |", "| --- | --- |"]
        for index in range(max(len(before), len(after))):
            cells = [picture(side[index], pathlib.Path(side[index]).stem) if index < len(side) else "" for side in (before, after)]
            lines.append(f"| {cells[0]} | {cells[1]} |")
    if result.get("said"):
        lines += ["", "What the product told the person:", ""]
        lines += [f"- {mark.capitalize()}: \"{' '.join(text.split())}\"" for mark, text in result["said"]]
    return "\n".join(lines)


def comments_for(head, blocks):
    """Put the run into as few comments as fit under GitHub's limit, each case whole in one. Return their texts, or None when a case alone is too long."""
    parts, current = [], []
    for text in blocks:
        if len(text) + len(head) + 200 > ROOM:
            return None
        if current and len(head) + 200 + sum(len(done) + 2 for done in current) + len(text) > ROOM:
            parts.append(current)
            current = []
        current.append(text)
    parts.append(current)
    if len(parts) == 1:
        return ["\n\n".join([head] + parts[0]) + "\n"]
    return ["\n\n".join([head.replace("\n", f", part {index + 1} of {len(parts)}\n", 1)] + part) + "\n" for index, part in enumerate(parts)]


def save(path, results):
    scratch = path.with_name("results.json.new")
    scratch.write_text(json.dumps(results, indent=1))
    scratch.replace(path)


def main():
    parser = argparse.ArgumentParser(description="Post an eval run's results, verdict and labels.")
    parser.add_argument("eval", metavar="EVAL_URL")
    parser.add_argument("--tested", action="append", default=[], metavar="PULL_URL=COMMIT", help="a pull request the eval covers, and the commit tested")
    parser.add_argument("--at-fault", action="append", default=[], metavar="PULL_URL", help="a pull request whose code made the run fail")
    parser.add_argument("--no-staging", action="append", default=[], metavar="PULL_URL=REASON", help="a pull request that wasn't staged, and why")
    parser.add_argument("--summary", default="", help="a line or two a founder reads first")
    parser.add_argument("--run", default="eval-run", metavar="FOLDER", help="where record.py kept this run's results")
    asked = parser.parse_args()
    try:
        issue, name, read = eval_issue.fetch(asked.eval)
    except eval_issue.Unreadable as why:
        return refused(why)
    if "agent-build-ready" not in {label["name"] for label in issue["labels"]}:
        return refused(f"{name} isn't locked: it lacks agent-build-ready, so the plan reviewer hasn't passed its cases")
    path = pathlib.Path(asked.run) / "results.json"
    if not path.exists():
        return refused(f"{path} doesn't exist. Record each case with tools/eval/record.py first")
    results = json.loads(path.read_text())
    if results["eval"] != name:
        return refused(f"{path} holds a run of {results['eval']}, not of {name}")
    if results.get("complete"):
        return refused(f"{path} holds run {results['run']} of {name}, which is posted and labelled already. "
                       "Give --run with the folder record.py kept this run's results in")
    everything = read["cases"] + read["checks"]
    missing = [case["id"] for case in everything if case["id"] not in results["cases"]]
    if missing:
        return refused(f"{', '.join(missing)} {'has' if len(missing) == 1 else 'have'} no result yet. Record each with tools/eval/record.py, "
                       "as not proven where it couldn't be run")
    extra = sorted(set(results["cases"]) - {case["id"] for case in everything})
    if extra:
        return refused(f"{path} has a result for {', '.join(extra)}, which the eval no longer has. Record the run again in a new folder")
    tested, why = named(asked.tested, "commit")
    faults, why = (named(asked.at_fault, None) if not why else (None, why))
    unstaged, why = (named(asked.no_staging, "reason") if not why else (None, why))
    if why:
        return refused(why)
    verdict = verdict_of(result["result"] for result in results["cases"].values())
    repos = {ref.split("#")[0] for ref in read["group"]["tasks"]}
    closing, covered = eval_issue.pulls_closing(repos), {}
    for task in read["group"]["tasks"]:
        covered.update({pull["ref"]: pull for pull in closing.get(task, [])})
    if not covered:
        return refused(f"no open pull request closes a task of {name}, so there is nothing to post on")
    for label, refs in (("--tested", tested), ("--at-fault", faults), ("--no-staging", unstaged)):
        outside = sorted(set(refs) - set(covered))
        if outside:
            return refused(f"{label} names {outside[0]}, which isn't an open pull request of a task {name} covers")
    untested = sorted(set(covered) - set(tested))
    if untested:
        return refused(f"give --tested for {untested[0]} too, with the commit tested: the eval covers it")
    if verdict == "Failed" and not faults:
        return refused("the run failed, so name each pull request at fault with --at-fault")
    if verdict != "Failed" and faults:
        return refused(f"the run is {verdict.lower()}, so no pull request is at fault. Leave out --at-fault")
    today = results.setdefault("date", datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d"))
    run = results["run"]
    rows = [f"| {ref} | {tested[ref][:7]} | {('Not staged: ' + cell(unstaged[ref])) if ref in unstaged else 'Staged'} |" for ref in covered]
    head = "\n".join([f"## Eval run {run}: {verdict}", "", f"{today}. The results of {name}, case by case, in the eval's order.", "",
                      "| Pull request | Commit tested | On staging |", "| --- | --- | --- |"] + rows
                     + ([f"\n{' '.join(asked.summary.split())}"] if asked.summary.strip() else []))
    texts = comments_for(head, [block(case, results["cases"][case["id"]]) for case in everything])
    if texts is None:
        return refused("one case's result is too long for one comment. Shorten its note or the words it quotes")
    issue_path = f"repos/{name.replace('#', '/issues/')}"
    posted = results.setdefault("posted", [])
    save(path, results)
    for text in texts[len(posted):]:
        made = gh(f"post the results on {name}", f"{issue_path}/comments", method="POST", fields=[("body", text)])
        posted.append(made["html_url"])
        save(path, results)
    first = posted[0]
    commits = " and ".join(f"{ref.split('/')[-1]} at {tested[ref][:7]}" for ref in covered)
    done = results.setdefault("done", {})
    if not done.get("body"):
        line = f"- {today}. Run {run}: {verdict}. {commits}. [Its results]({first})"
        history = line if read["history"] == eval_issue.NOT_RUN else f"{line}\n{read['history']}"
        body = eval_issue.put_marked(issue.get("body"), eval_issue.VERDICT, f"{verdict} on {today}, in [run {run}]({first}).")
        body = eval_issue.put_marked(body, eval_issue.HISTORY, history)
        worked, problem = act(f"write the verdict into the body of {name}", issue_path, method="PATCH", fields=[("body", body)])
        if not worked:
            print(f"The results are posted at {first}, but it {problem}. Run this again.", file=sys.stderr)
            return 2
        done["body"] = True
        save(path, results)
    fixing = " and ".join(sorted(faults))
    for ref in covered:
        key = f"comment {ref}"
        if done.get(key):
            continue
        words = [f"Eval run {run} of {name}: **{verdict}**. The cases and their evidence are in [the run's results]({first})."]
        if ref in unstaged:
            words.append(f"This pull request wasn't staged: {unstaged[ref]}")
        approved = APPROVED in covered[ref]["labels"]
        if verdict == "Failed" and approved and ref in faults:
            words.append("Its code is at fault, and it is approved, so its labels stay as they are: taking an approval off is a founder's call. "
                         "A founder comments /changes here to send it back for a fix.")
        elif verdict == "Failed":
            words.append("Its code is at fault, so it goes back for a fix." if ref in faults else
                         f"The group failed, and {fixing} is being fixed. This pull request keeps its sign-offs, and its eval runs again with the group.")
        if approved and not (verdict == "Failed" and ref in faults):
            words.append("It is approved, so its labels stay as they are: taking an approval off is a founder's call.")
        worked, problem = act(f"comment on {ref}", f"repos/{ref.replace('#', '/issues/')}/comments", fields=[("body", " ".join(words))])
        if not worked:
            print(f"{problem}. Run this again.", file=sys.stderr)
            return 2
        done[key] = True
        save(path, results)
    for ref in covered:
        if APPROVED in covered[ref]["labels"]:
            continue
        if verdict == "Passed":
            add = [SKIPPED if ref in unstaged else PASSED]
        elif verdict == "Not proven":
            add = [SKIPPED]
        else:
            add = [FIX] if ref in faults else []
        labels = set(covered[ref]["labels"])
        pull_path = f"repos/{ref.replace('#', '/issues/')}/labels"
        if add and not set(add) <= labels:
            worked, problem = act(f"label {ref}", pull_path, fields=[("labels[]", label) for label in add])
            if not worked:
                print(f"{problem}. Run this again.", file=sys.stderr)
                return 2
        for label in sorted({PASSED, SKIPPED} & labels - set(add)):
            worked, problem = act(f"remove {label} from {ref}", f"{pull_path}/{label}", method="DELETE")
            if not worked:
                print(f"{problem}. Run this again.", file=sys.stderr)
                return 2
    results["complete"] = True
    save(path, results)
    held = [ref for ref in covered if APPROVED in covered[ref]["labels"]]
    if held:
        print(f"Approved, so left as they are: {', '.join(held)}. A founder decides on each.", file=sys.stderr)
    print(f"Run {run} of {name}: {verdict}. {first}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
