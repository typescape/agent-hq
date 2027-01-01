#!/usr/bin/env python3
"""Lists the review threads on a pull request, and resolves, reopens or answers one.

  threads.py list PULL_REQUEST_URL             every thread: open or resolved, its id, who opened it, where, its first words
  threads.py reply PULL_REQUEST_URL ID TEXT    add a reply under a thread
  threads.py resolve PULL_REQUEST_URL ID       mark a thread resolved
  threads.py reopen PULL_REQUEST_URL ID        mark a resolved thread open again

A review thread is one inline comment on the code and the replies under it.
A sign-off stands only when every thread is resolved, so the builder and the
build reviewers use this in each round. An ID is the first word after "open"
or "resolved" in the list. `resolve` refuses a thread a person opened until
this account's reply is the last word in it, because nobody closes a person's
comment without answering it. The person who opened it can always resolve it. GitHub's REST API can't read or change whether
a thread is resolved, so this asks its GraphQL API through gh.
Exit: 0 done, and for `list` no thread is open. 1 `list` found an open thread,
or the request was refused. 2 GitHub could not be read or would not make the change.
"""
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lib"))
from github import change_thread, threads_of  # noqa: E402

AGENTS = {role["acts_as"] for role in json.loads((HERE.parent / "lead" / "routes.json").read_text())["roles"].values()}


def is_a_person(login):
    return login not in AGENTS and not login.endswith("[bot]")


def main():
    arguments = sys.argv[1:]
    found = re.fullmatch(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)/?", arguments[1]) if len(arguments) >= 2 else None
    wanted = {"list": 2, "reply": 4, "resolve": 3, "reopen": 3}.get(arguments[0] if arguments else "")
    if not found or len(arguments) != wanted:
        print(__doc__.strip(), file=sys.stderr)
        return 1
    what, (repo, number) = arguments[0], found.groups()
    read = threads_of(repo, number)
    if "unreadable" in read:
        print(f"can't read the review threads on {repo}#{number}: {read['unreadable']}", file=sys.stderr)
        return 2
    threads = read["threads"]
    if what == "list":
        for thread in threads:
            where = f"{thread['path']}:{thread['line']}" if thread["line"] else thread["path"]
            state = ("resolved" if thread["resolved"] else "open") + (", outdated" if thread["outdated"] else "")
            answered = "" if thread["last_by"] == thread["by"] else f", last reply by {thread['last_by']}"
            print(f"{state:<18} {thread['id']}  by {thread['by']}{answered}  {where}\n    {thread['words']}\n    {thread['url']}")
        still = sum(1 for thread in threads if not thread["resolved"])
        print(f"{still} open, {len(threads) - still} resolved")
        return 1 if still else 0
    thread = next((thread for thread in threads if thread["id"] == arguments[2]), None)
    if not thread:
        print(f"refused: {repo}#{number} has no review thread with the id {arguments[2]}. Run list to see them.", file=sys.stderr)
        return 1
    if what == "resolve" and thread["resolved"]:
        print("already resolved")
        return 0
    if what == "reopen" and not thread["resolved"]:
        print("already open")
        return 0
    if what == "resolve" and is_a_person(thread["by"]) and read["viewer"] not in (thread["by"], thread["last_by"]):
        print(f"refused: {thread['by']} opened this thread, and the last word in it isn't yours. Reply first, with what changed and the "
              "commit, then resolve it. If you didn't make the change it asks for, reply and leave it open for them.", file=sys.stderr)
        return 1
    worked, problem = change_thread(what, thread["id"], arguments[3] if what == "reply" else None)
    if not worked:
        print(problem, file=sys.stderr)
        return 2
    print({"reply": "replied", "resolve": "resolved", "reopen": "reopened"}[what])
    return 0


if __name__ == "__main__":
    sys.exit(main())
