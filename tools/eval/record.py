#!/usr/bin/env python3
"""Adds one case's result to the results of an eval run, with its evidence and a note, under the case's id.

  record.py EVAL_URL --case C1 --result passed|failed|not-proven --note TEXT
            [--evidence FILE ...] [--before FILE ...] [--after FILE ...]
            [--right TEXT ...] [--wrong TEXT ...] [--run FOLDER]

The id is one of the eval's cases, C1 and on, or its regression checks, R1
and on. --evidence takes the animated pictures and the stills that prove the
result. --before takes pictures of the mainline and --after pictures of the
staged change, shown side by side. A case whose "Before and after" says yes
needs both, unless it is not proven. --right and --wrong each take one thing
the product told the person, word for word, marked right or wrong, in the
order given. The note is a line or two.

The pictures are stored in the evidence repo at once, under the eval issue, the run and the case.
The result is kept in FOLDER/results.json, by default eval-run/results.json,
and nothing is posted: tools/eval/verdict.py posts the run's results comment
once every case and check has a result. Recording a case again replaces its
result. The run's number is one more than the runs in the eval's history,
and a new folder is needed for a new run.
Exit: 0 done, 1 refused, 2 GitHub refused a read or a picture.
"""
import argparse
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lib"))
sys.path.insert(0, str(HERE.parent / "evidence"))
import eval_issue  # noqa: E402
import post  # noqa: E402

RESULTS = ("passed", "failed", "not-proven")


def refused(why):
    print(f"refused: {why}", file=sys.stderr)
    return 1


def runs_in(history):
    """Count the runs an eval's history lists: one line each."""
    return sum(1 for line in (history or "").splitlines() if line.startswith("- "))


def main():
    parser = argparse.ArgumentParser(description="Add one case's result to an eval run's results.")
    parser.add_argument("eval", metavar="EVAL_URL")
    parser.add_argument("--case", required=True, help="the case's or regression check's id, such as C1 or R2")
    parser.add_argument("--result", required=True, choices=RESULTS)
    parser.add_argument("--note", required=True, help="a line or two on what was seen")
    parser.add_argument("--evidence", action="append", default=[], metavar="FILE", help="an animated picture or a still that proves it")
    parser.add_argument("--before", action="append", default=[], metavar="FILE", help="a picture of the mainline")
    parser.add_argument("--after", action="append", default=[], metavar="FILE", help="a picture of the staged change")
    parser.add_argument("--right", action="append", dest="said", default=[], type=lambda text: ("right", text), metavar="TEXT",
                        help="something the product told the person that is true")
    parser.add_argument("--wrong", action="append", dest="said", type=lambda text: ("wrong", text), metavar="TEXT",
                        help="something the product told the person that is untrue or misleads")
    parser.add_argument("--run", default="eval-run", metavar="FOLDER", help="where this run's results are kept")
    asked = parser.parse_args()
    try:
        issue, name, read = eval_issue.fetch(asked.eval)
    except eval_issue.Unreadable as why:
        return refused(why)
    case = next((found for found in read["cases"] + read["checks"] if found["id"] == asked.case.strip().upper()), None)
    if not case:
        ids = ", ".join(found["id"] for found in read["cases"] + read["checks"])
        return refused(f"{name} has no case or check {asked.case}. It has {ids}")
    if not asked.note.strip():
        return refused("--note is empty")
    if case["compare"] and asked.result != "not-proven" and not (asked.before and asked.after):
        return refused(f"{case['id']} asks for a before-and-after comparison, so give --before with the mainline and --after with the staged change. "
                       "If it couldn't be compared, it is not proven")
    folder = pathlib.Path(asked.run)
    path = folder / "results.json"
    results = json.loads(path.read_text()) if path.exists() else {"eval": name, "run": runs_in(read["history"]) + 1, "cases": {}}
    if results["eval"] != name:
        return refused(f"{path} holds a run of {results['eval']}, not of {name}. Give another --run folder")
    if results.get("posted"):
        return refused(f"{path} holds run {results['run']}, which is posted already. Give a new --run folder for a new run")
    files = {kind: [pathlib.Path(name) for name in getattr(asked, kind)] for kind in ("evidence", "before", "after")}
    why = post.refusal([picture for kind in files.values() for picture in kind])
    if why:
        return refused(why)
    repo, number = name.split("#")
    stored = {}
    for kind, pictures in files.items():
        stored[kind], problem = post.store({"repo": repo, "number": number, "kind": "eval"}, "evaluator",
                                              f"run-{results['run']}/{case['id'].lower()}", pictures)
        if problem:
            print(f"{problem}. {case['id']} is not recorded, and the pictures before this one were stored. Run this again.", file=sys.stderr)
            return 2
    results["cases"][case["id"]] = {"result": asked.result, "note": asked.note.strip(), "said": [list(pair) for pair in asked.said], **stored}
    folder.mkdir(parents=True, exist_ok=True)
    scratch = folder / "results.json.new"
    scratch.write_text(json.dumps(results, indent=1))
    scratch.replace(path)
    left = [found["id"] for found in read["cases"] + read["checks"] if found["id"] not in results["cases"]]
    print(f"{case['id']} is recorded as {asked.result.replace('-', ' ')} in run {results['run']}. "
          + (f"Still to record: {', '.join(left)}" if left else "Every case and check has a result. Post them with tools/eval/verdict.py"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
