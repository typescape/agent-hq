#!/usr/bin/env python3
"""Stores pictures that show a change working, and prints the lines that show them in a pull request.

  post.py --pr PULL_REQUEST_URL --by builder|build-reviewer|evaluator [--commit SHA] [--addresses] FILE [FILE ...]

Each file goes to the evidence repo named in evidence.json, under the pull
request it belongs to. GitHub gives a program no way to attach a file to a
pull request, so it is kept there and the pull request links to it. For each
one, a Markdown line is printed to paste into the pull request's description,
a review or a comment. A picture shows inline, and an animated one plays.

With --addresses it prints each picture's address alone, one a line, in
place of the Markdown line, for a tool that places the pictures itself.
tools/eval/record.py stores an eval's pictures with store() below, under the
eval issue in place of a pull request.

A recording is not stored. GitHub plays no stored video, so a recording is
shown as the animated picture animate.py makes of it.
"""
import argparse
import base64
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lib"))
from github import act_json  # noqa: E402

RECORDINGS = (".webm", ".mp4", ".mov")


CONFIG = json.loads((HERE / "evidence.json").read_text())


def place_for(pull, by, folder, name, attempt):
    """Name where one picture is kept: by repo, pull request or eval issue, who took it, and a folder under that when given.

    The folder is the short commit for a pull request's pictures, or the run
    and the case, such as run-2/c1, for an eval's.
    """
    stem, kind = pathlib.Path(name).stem, pathlib.Path(name).suffix.lower()
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", stem).strip("-") or "picture"
    parts = [pull["repo"].replace("/", "-"), f"{pull.get('kind', 'pr')}-{pull['number']}", by] + ([folder] if folder else [])
    return "/".join(parts + [f"{stem}{'' if attempt == 0 else f'-{attempt + 1}'}{kind}"])


def refusal(files):
    """Say why these files can't be stored, or None when every one can."""
    for path in files:
        if path.suffix.lower() in RECORDINGS:
            return (f"{path.name} is a recording, and recordings are not stored. Make an animated picture of it with "
                    f"animate.py {path.name}, and store that.")
        if path.suffix.lower() not in CONFIG["kinds"]:
            return f"{path.name} is not a picture. Allowed: {', '.join(CONFIG['kinds'])}"
        if not path.is_file() or path.stat().st_size == 0:
            return f"{path} is missing or empty"
        if path.stat().st_size > CONFIG["largest_file_mb"] * 1024 * 1024:
            return f"{path.name} is larger than {CONFIG['largest_file_mb']} MB"
    return None


def store(pull, by, folder, files):
    """Store pictures in the evidence repo. Return (the address of each, in order, None) or (those stored so far, what GitHub said).

    `pull` names where they belong: {"repo", "number"} for a pull request,
    with "kind": "eval" for an eval issue. Check them with refusal() first.
    """
    stored = []
    for path in files:
        content = base64.b64encode(path.read_bytes()).decode()
        for attempt in range(6):
            place = place_for(pull, by, folder, path.name, attempt)
            worked, problem = act_json(f"store {path.name}", f"repos/{CONFIG['repo']}/contents/{place}", "PUT", {
                "message": f"Evidence for {pull['repo']}#{pull['number']} from the {by.replace('-', ' ')}",
                "content": content, "branch": CONFIG["branch"]})
            if worked or "HTTP 422" not in problem:
                break
        if not worked:
            return stored, problem
        stored.append(f"https://github.com/{CONFIG['repo']}/blob/{CONFIG['branch']}/{place}")
    return stored, None


def main():
    parser = argparse.ArgumentParser(description="Store pictures for a pull request and print the lines that show them.")
    parser.add_argument("--pr", required=True, help="the pull request's address, https://github.com/OWNER/REPO/pull/NUMBER")
    parser.add_argument("--by", required=True, choices=CONFIG["who"], help="who took the pictures")
    parser.add_argument("--commit", default="", help="the commit the pictures were taken at")
    parser.add_argument("--addresses", action="store_true", help="print each stored picture's address alone, not a Markdown line")
    parser.add_argument("pictures", nargs="+", metavar="FILE")
    asked = parser.parse_args()
    found = re.fullmatch(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)", asked.pr.strip())
    if not found:
        print("refused: --pr must be a pull request's address, such as https://github.com/OWNER/REPO/pull/12", file=sys.stderr)
        return 1
    if asked.commit and not re.fullmatch(r"[0-9a-f]{7,40}", asked.commit):
        print("refused: --commit must be a commit id", file=sys.stderr)
        return 1
    files = [pathlib.Path(name) for name in asked.pictures]
    why = refusal(files)
    if why:
        print(f"refused: {why}", file=sys.stderr)
        return 1
    stored, problem = store({"repo": found.group(1), "number": found.group(2)}, asked.by, asked.commit[:7], files)
    for address in stored:
        print(address if asked.addresses else f"![{pathlib.Path(address).stem}]({address}?raw=true)")
    if problem:
        print(f"{problem}. Pictures before this one were stored.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
