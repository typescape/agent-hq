#!/usr/bin/env python3
"""Make each issue in Linear's Agents team show the stage GitHub says it is at.

GitHub is the record. For every Linear issue that links to a GitHub issue, this
works out the stage from the issue's labels, its state and the pull requests
that close it, and moves the Linear issue to the matching status.

With --commands it also carries two founder decisions the other way: a founder
moving an issue along one of the paths in mirror.json adds the matching label
in GitHub. Any other move that disagrees with GitHub is put back.

Usage: mirror.py [--dry-run] [--commands]
Auth:  Linear as tools/lib/linear.py says; GitHub through gh.
Exit:  0 done, 2 Linear or GitHub refused a read or a write.
"""
import datetime
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lib"))
from github import closing_references, facts, gh, gh_pages, read_repo  # noqa: E402
from linear import fail, gql  # noqa: E402

GITHUB_ISSUE = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/issues/(\d+)")


def pull_request_stage(labels, sign_off_is_fresh, config):
    """Name the status one open pull request puts its issue in, or None when it isn't in review."""
    for label, status in config["pull_request_labels"]:
        if label in labels:
            if label == config["signed_off_label"] and not sign_off_is_fresh:
                return config["stale_sign_off"]
            return status
    return None


def issue_stage(issue, pull_request_stages, config):
    """Name the status GitHub's facts put an issue in, or None to leave the Linear status alone."""
    if issue["state"] == "closed":
        return config["closed"].get(issue["state_reason"] or "completed")
    stages = [s for s in pull_request_stages if s]
    if stages:
        return min(stages, key=config["pull_request_order"].index)
    for label, status in config["issue_labels"]:
        if label in issue["labels"]:
            return status
    return config["no_label"]


def command_for(current, target, last_move, config):
    """Return the command a founder gave by moving an issue in Linear, or None."""
    for command in config["commands"]:
        if (current == command["to"] and target == command["from"] and last_move
                and not last_move["bot"] and last_move["actor"] in config["founders"]
                and last_move["from"] == command["from"] and last_move["to"] == command["to"]):
            return command
    return None


def sign_off_is_fresh(repo, number, label):
    """Say whether the sign-off label was added after the pull request's latest commit."""
    events = gh_pages(f"read the events of {repo}#{number}", f"repos/{repo}/issues/{number}/events")
    labeled = [e["created_at"] for e in events if e["event"] == "labeled" and e["label"]["name"] == label]
    commits = gh_pages(f"read the commits of {repo}#{number}", f"repos/{repo}/pulls/{number}/commits")
    if not labeled or not commits:
        return False
    return max(labeled) >= max(c["commit"]["committer"]["date"] for c in commits)


def read_linear(team_key):
    """Read the team's statuses and every issue in it that links to a GitHub issue."""
    team = gql("read the team", """
        query($key: String!) { teams(filter: {key: {eq: $key}}) { nodes { states(first: 100) { nodes { id name } } } } }""",
               {"key": team_key})["teams"]["nodes"]
    if not team:
        fail("read the team", f"no team has the key {team_key}; run tools/linear-setup first")
    issues, after = [], None
    while True:
        page = gql("read the issues", """
            query($key: String!, $after: String) {
              issues(first: 50, after: $after, filter: {team: {key: {eq: $key}}}) {
                pageInfo { hasNextPage endCursor }
                nodes {
                  id identifier state { name }
                  attachments(first: 20) { nodes { url } }
                }
              }
            }""", {"key": team_key, "after": after})["issues"]
        for node in page["nodes"]:
            for attachment in node["attachments"]["nodes"]:
                link = GITHUB_ISSUE.fullmatch(attachment["url"])
                if link:
                    issues.append({"id": node["id"], "identifier": node["identifier"], "status": node["state"]["name"],
                                   "repo": link.group(1), "number": int(link.group(2))})
                    break
        if not page["pageInfo"]["hasNextPage"]:
            return {s["name"]: s["id"] for s in team[0]["states"]["nodes"]}, issues
        after = page["pageInfo"]["endCursor"]


def last_move(issue_id):
    """Return who last changed an issue's status in Linear, and between which statuses."""
    nodes = gql("read the issue's history", """
        query($id: String!) {
          issue(id: $id) { history(first: 50) { nodes {
            createdAt actor { displayName } botActor { name } fromState { name } toState { name }
          } } }
        }""", {"id": issue_id})["issue"]["history"]["nodes"]
    moves = [n for n in nodes if n["toState"]]
    if not moves:
        return None
    move = max(moves, key=lambda n: n["createdAt"])
    return {"actor": (move["actor"] or {}).get("displayName"), "bot": bool(move["botActor"]),
            "from": (move["fromState"] or {}).get("name"), "to": move["toState"]["name"]}


def main():
    flags = set(sys.argv[1:])
    if flags - {"--dry-run", "--commands"}:
        fail("start", "usage: mirror.py [--dry-run] [--commands]")
    dry_run, commands = "--dry-run" in flags, "--commands" in flags
    would = "would have " if dry_run else ""
    config = json.loads((HERE / "mirror.json").read_text())
    statuses, issues = read_linear(config["team"])
    named = ([s for _, s in config["pull_request_labels"] + config["issue_labels"]] + list(config["closed"].values())
             + [config["no_label"], config["stale_sign_off"]])
    for status in named:
        if status not in statuses:
            fail("read mirror.json", f"the team has no status named {status}")

    since = (datetime.datetime.now(datetime.timezone.utc)
             - datetime.timedelta(days=config["closed_lookback_days"])).strftime("%Y-%m-%dT%H:%M:%SZ")
    repos = {repo: read_repo(repo, since) for repo in sorted({i["repo"] for i in issues})}
    closers = {}
    for repo, items in repos.items():
        for item in items.values():
            if item["is_pull_request"] and item["state"] == "open":
                for target in closing_references(item["body"], repo):
                    closers.setdefault(target, []).append((repo, item))

    for issue in issues:
        repo, number = issue["repo"], issue["number"]
        github = repos[repo].get(number) or facts(gh(f"read {repo}#{number}", f"repos/{repo}/issues/{number}"))
        pull_requests = []
        for pr_repo, pr in closers.get((repo, number), []):
            fresh = (config["signed_off_label"] not in pr["labels"]
                     or sign_off_is_fresh(pr_repo, pr["number"], config["signed_off_label"]))
            pull_requests.append((pr_repo, pr, pull_request_stage(pr["labels"], fresh, config)))
        target = issue_stage(github, [stage for _, _, stage in pull_requests], config)
        name = f"{issue['identifier']} ({repo}#{number})"
        if target is None or target == issue["status"]:
            print(f"unchanged    {name} {issue['status']}")
            continue
        move = last_move(issue["id"])
        command = command_for(issue["status"], target, move, config)
        if command and not commands:
            print(f"waiting      {name}: {move['actor']} moved it to {command['to']}; "
                  f"run with --commands to add {command['adds']}")
        elif command:
            targets = ([(repo, number)] if command["on"] == "issue" else
                       [(r, pr["number"]) for r, pr, stage in pull_requests if stage == command["from"]])
            for target_repo, target_number in targets:
                if not dry_run:
                    gh(f"label {target_repo}#{target_number}", f"repos/{target_repo}/issues/{target_number}/labels",
                       "POST", [("labels[]", command["adds"])])
                print(f"{would}labelled     {target_repo}#{target_number} {command['adds']}, "
                      f"because {move['actor']} moved {issue['identifier']} to {command['to']}")
        else:
            if not dry_run:
                gql(f"move {issue['identifier']}", """
                    mutation($id: String!, $state: String!) { issueUpdate(id: $id, input: {stateId: $state}) { success } }""",
                    {"id": issue["id"], "state": statuses[target]})
            print(f"{would}moved        {name} {issue['status']} -> {target}")
    print(f"{len(issues)} issues in {config['team']} link to GitHub")


if __name__ == "__main__":
    main()
