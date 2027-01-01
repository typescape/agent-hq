#!/usr/bin/env python3
"""Asks a founder a question a role can't go on without, on an issue or a pull request on GitHub.

  founder.py --on URL --question TEXT [--option TEXT] [--option TEXT] ...

It comments with the question and the options, numbered, and labels the issue
or pull request agent-needs-human-input. The lead's tool then starts nobody on that
piece of work: the brief, its tasks and their pull requests. The company panel
lists the question under what waits on a founder. A founder answers with a
comment there that starts /answer, which takes the label off, and the roles go
on. Ask once, then end the run. The words it writes are in tools/lead/routes.json.
"""
import argparse
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lib"))
from github import act  # noqa: E402

NAMES = json.loads((HERE.parent / "lead" / "routes.json").read_text())["founder_question"]


def main():
    parser = argparse.ArgumentParser(description="Ask a founder a question. Nothing starts on the piece of work until a founder answers.")
    parser.add_argument("--on", required=True, help="the issue's or pull request's address, https://github.com/OWNER/REPO/issues/NUMBER or .../pull/NUMBER")
    parser.add_argument("--question", required=True, help="the question, with what a founder needs to know to answer it")
    parser.add_argument("--option", action="append", default=[], help="one answer a founder could give. Repeat it for each option")
    asked = parser.parse_args()
    where = re.fullmatch(r"https://github\.com/([\w.-]+/[\w.-]+)/(?:issues|pull)/(\d+)", asked.on.strip())
    options = [option.strip() for option in asked.option]
    if not where or not asked.question.strip() or not all(options):
        print("refused: give an issue's or a pull request's address, such as https://github.com/OWNER/REPO/issues/12, "
              "a question, and no empty option", file=sys.stderr)
        return 1
    repo, number = where.groups()
    listed = "".join(f"\n{place}. {option}" for place, option in enumerate(options, 1))
    body = f"{NAMES['starts']} {asked.question.strip()}\n" + (f"{listed}\n" if listed else "") + f"\n{NAMES['ends']}"
    for doing, path, fields in ((f"comment on {repo}#{number}", "comments", [("body", body)]),
                                (f"label {repo}#{number}", "labels", [("labels[]", NAMES["label"])])):
        worked, problem = act(doing, f"repos/{repo}/issues/{number}/{path}", fields=fields)
        if not worked:
            print(problem, file=sys.stderr)
            return 2
    print(f"asked a founder on {repo}#{number}. Nothing starts on this piece of work until a founder answers. End your run.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
