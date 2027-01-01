#!/usr/bin/env python3
"""Stores pictures that show a change working, and prints the lines that show them in a pull request.

  post.py --pr PULL_REQUEST_URL --by builder|build-reviewer [--commit SHA] FILE [FILE ...]

Each file goes to the evidence repo named in evidence.json, under the pull
request it belongs to. GitHub gives a program no way to attach a file to a
pull request, so it is kept there and the pull request links to it. For each
one, a Markdown line is printed to paste into the pull request's description,
a review or a comment. A picture shows inline, and an animated one plays.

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


def place_for(pull, by, commit, name, attempt):
    """Name where one picture is kept: by repo, pull request, who took it, and the commit when given."""
    stem, kind = pathlib.Path(name).stem, pathlib.Path(name).suffix.lower()
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", stem).strip("-") or "picture"
    parts = [pull["repo"].replace("/", "-"), f"pr-{pull['number']}", by] + ([commit[:7]] if commit else [])
    return "/".join(parts + [f"{stem}{'' if attempt == 0 else f'-{attempt + 1}'}{kind}"])


def main():
    config = json.loads((HERE / "evidence.json").read_text())
    parser = argparse.ArgumentParser(description="Store pictures for a pull request and print the lines that show them.")
    parser.add_argument("--pr", required=True, help="the pull request's address, https://github.com/OWNER/REPO/pull/NUMBER")
    parser.add_argument("--by", required=True, choices=config["who"], help="who took the pictures")
    parser.add_argument("--commit", default="", help="the commit the pictures were taken at")
    parser.add_argument("pictures", nargs="+", metavar="FILE")
    asked = parser.parse_args()
    found = re.fullmatch(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)", asked.pr.strip())
    if not found:
        print("refused: --pr must be a pull request's address, such as https://github.com/OWNER/REPO/pull/12", file=sys.stderr)
        return 1
    if asked.commit and not re.fullmatch(r"[0-9a-f]{7,40}", asked.commit):
        print("refused: --commit must be a commit id", file=sys.stderr)
        return 1
    pull = {"repo": found.group(1), "number": found.group(2)}
    files = [pathlib.Path(name) for name in asked.pictures]
    for path in files:
        if path.suffix.lower() in RECORDINGS:
            print(f"refused: {path.name} is a recording, and recordings are not stored. Make an animated picture of it with "
                  f"animate.py {path.name}, and store that.", file=sys.stderr)
            return 1
        if path.suffix.lower() not in config["kinds"]:
            print(f"refused: {path.name} is not a picture. Allowed: {', '.join(config['kinds'])}", file=sys.stderr)
            return 1
        if not path.is_file() or path.stat().st_size == 0:
            print(f"refused: {path} is missing or empty", file=sys.stderr)
            return 1
        largest = config["largest_file_mb"]
        if path.stat().st_size > largest * 1024 * 1024:
            print(f"refused: {path.name} is larger than {largest} MB", file=sys.stderr)
            return 1
    for path in files:
        content = base64.b64encode(path.read_bytes()).decode()
        for attempt in range(6):
            place = place_for(pull, asked.by, asked.commit, path.name, attempt)
            worked, problem = act_json(f"store {path.name}", f"repos/{config['repo']}/contents/{place}", "PUT", {
                "message": f"Evidence for {pull['repo']}#{pull['number']} from the {asked.by.replace('-', ' ')}",
                "content": content, "branch": config["branch"]})
            if worked or "HTTP 422" not in problem:
                break
        if not worked:
            print(f"{problem}. Pictures before this one were stored.", file=sys.stderr)
            return 1
        address = f"https://github.com/{config['repo']}/blob/{config['branch']}/{place}"
        print(f"![{pathlib.Path(place).stem}]({address}?raw=true)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
