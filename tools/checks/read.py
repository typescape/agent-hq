#!/usr/bin/env python3
"""Says how the checks stand on a pull request's latest commit, the way the lead's tool reads them.

  read.py PULL_REQUEST_URL

It prints the commit, then each check that failed or is still running, by
name. A check is a GitHub Actions workflow run or a commit status. It reads
through the Actions and Commit statuses parts of GitHub's API, which the agent
accounts' tokens can use. `gh pr checks` asks GitHub's Checks API, which
refuses those tokens. It changes nothing.
Exit: 0 every check passed or there are none, 1 a check failed, 2 the checks
can't be read, 3 none failed and some are still running.
"""
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lib"))
from github import checks_of, pull_head  # noqa: E402

PASSED = json.loads((HERE.parent / "lead" / "routes.json").read_text())["sign_off"]["checks"]["passed"]


def main():
    found = re.fullmatch(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)/?", sys.argv[1]) if len(sys.argv) == 2 else None
    if not found:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    repo, number = found.groups()
    commit, said = pull_head(repo, number)
    if not commit:
        print(f"can't read: reading the pull request {repo}#{number}: {said}")
        return 2
    checks = checks_of(repo, commit, PASSED)
    print(f"commit {commit}")
    if "unreadable" in checks:
        print(f"can't read: {checks['unreadable']}")
        return 2
    for name in checks["failed"]:
        print(f"failed   {name}")
    for name in checks["running"]:
        print(f"running  {name}")
    print(f"{checks['passed']} passed, {len(checks['failed'])} failed, {len(checks['running'])} still running")
    return 1 if checks["failed"] else 3 if checks["running"] else 0


if __name__ == "__main__":
    sys.exit(main())
