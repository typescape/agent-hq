#!/usr/bin/env python3
"""Proposes that a brief or a task on GitHub is rejected, for a founder to decide.

  propose.py --issue ISSUE_URL --why TEXT

It comments on the issue with the reason and labels it
agent-rejection-proposed. Nothing starts on the issue while it carries that
label. A founder comments /reject, which closes it, or /keep, which takes the
label off. A capture or a card in Linear is proposed with linear.py reject.
"""
import argparse
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lib"))
from github import act  # noqa: E402

NAMES = json.loads((HERE.parent / "linear" / "intake.json").read_text())


def main():
    parser = argparse.ArgumentParser(description="Propose that an issue is rejected. A founder decides.")
    parser.add_argument("--issue", required=True, help="the issue's address, https://github.com/OWNER/REPO/issues/NUMBER")
    parser.add_argument("--why", required=True, help="the reason, with what you checked")
    asked = parser.parse_args()
    issue = re.fullmatch(r"https://github\.com/([\w.-]+/[\w.-]+)/issues/(\d+)", asked.issue.strip())
    if not issue or not asked.why.strip():
        print("refused: give an issue's address, such as https://github.com/OWNER/REPO/issues/12, and a reason", file=sys.stderr)
        return 1
    repo, number = issue.groups()
    for doing, path, fields in ((f"comment on {repo}#{number}", "comments", [("body", f"{NAMES['proposal_starts']} {asked.why.strip()}")]),
                                (f"label {repo}#{number}", "labels", [("labels[]", NAMES["rejection"])])):
        worked, problem = act(doing, f"repos/{repo}/issues/{number}/{path}", fields=fields)
        if not worked:
            print(problem, file=sys.stderr)
            return 2
    print(f"proposed {repo}#{number} for rejection. A founder decides.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
