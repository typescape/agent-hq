#!/usr/bin/env python3
"""Set up the Linear team the founders use to follow and steer agent work.

Creates the team in team.json if it is missing, adds each status and view the
team lacks, makes the default status the one team.json names, archives the
stock statuses Linear gives a new team when they hold no issues, and puts the
statuses in the order team.json lists them. It never renames, recolours or
removes a status or view that already exists under the same name, so it is
safe to run again.

Usage: setup-linear.py [--dry-run]
Auth:  sends LINEAR_API_KEY if it is set. A cloud session leaves it unset and
       lets the environment's network secret for api.linear.app supply the key.
Exit:  0 done, 2 the Linear API refused a read or a write.
"""
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lib"))
from linear import fail, gql  # noqa: E402


def position_of(index):
    """Give the place of the status at this index in team.json, clear of the stock statuses' places."""
    return float((index + 1) * 100)


def find_team(key):
    data = gql("read the teams", """
        query($key: String!) {
          teams(filter: {key: {eq: $key}}, includeArchived: true) {
            nodes {
              id name key archivedAt
              defaultIssueState { id name }
              states(first: 100) { nodes { id name type position issues(first: 1) { nodes { id } } } }
            }
          }
        }""", {"key": key})
    nodes = data["teams"]["nodes"]
    if nodes and nodes[0]["archivedAt"]:
        fail("use the team", f"a retired team already holds the key {key}; restore it or change the key in team.json")
    return nodes[0] if nodes else None


def find_views(team_id):
    data = gql("read the views", """
        query($id: ID!) { customViews(first: 250, filter: {team: {id: {eq: $id}}}) { nodes { name } } }""",
               {"id": team_id})
    return {v["name"] for v in data["customViews"]["nodes"]}


def main():
    dry_run = sys.argv[1:] == ["--dry-run"]
    if sys.argv[1:] and not dry_run:
        fail("start", "usage: setup-linear.py [--dry-run]")
    would = "would have " if dry_run else ""
    config = json.loads((HERE / "team.json").read_text())
    want = config["team"]
    names = [s["name"] for s in config["statuses"]]
    for view in config["views"]:
        for status in view["statuses"]:
            if status not in names:
                fail("read team.json", f"the view {view['name']} names the status {status}, which is not listed")
    if config["default_status"] not in names:
        fail("read team.json", f"the default status {config['default_status']} is not listed")

    team = find_team(want["key"])
    if team and team["name"] != want["name"]:
        fail("use the team", f"the key {want['key']} belongs to the team {team['name']}, not {want['name']}")
    if team:
        print(f"unchanged    team {want['name']} ({want['key']})")
    else:
        if not dry_run:
            made = gql("create the team", """
                mutation($input: TeamCreateInput!) { teamCreate(input: $input) { success team { id } } }""",
                       {"input": {"name": want["name"], "key": want["key"], "description": want["description"],
                                  "cyclesEnabled": False, "triageEnabled": False}})
            if not made["teamCreate"]["success"]:
                fail("create the team", "Linear reported no success")
            team = find_team(want["key"])
        print(f"{would}created      team {want['name']} ({want['key']})")

    states = {s["name"]: s for s in team["states"]["nodes"]} if team else {}
    for position, status in enumerate(config["statuses"]):
        if status["name"] in states:
            print(f"unchanged    status {status['name']}")
            continue
        if not dry_run:
            made = gql(f"create the status {status['name']}", """
                mutation($input: WorkflowStateCreateInput!) {
                  workflowStateCreate(input: $input) { success workflowState { id name type position } }
                }""", {"input": {"teamId": team["id"], "name": status["name"], "type": status["type"],
                                 "color": status["color"], "description": status["description"],
                                 "position": position_of(position)}})
            states[status["name"]] = {**made["workflowStateCreate"]["workflowState"], "issues": {"nodes": []}}
        print(f"{would}created      status {status['name']}")

    default = config["default_status"]
    if team and (team["defaultIssueState"] or {}).get("name") == default:
        print(f"unchanged    default status {default}")
    else:
        if not dry_run:
            gql("set the default status", """
                mutation($id: String!, $input: TeamUpdateInput!) { teamUpdate(id: $id, input: $input) { success } }""",
                {"id": team["id"], "input": {"defaultIssueStateId": states[default]["id"]}})
        print(f"{would}set          default status {default}")

    for name in config["archive_if_empty"]:
        state = states.get(name)
        if name in names or (team and not state):
            continue
        if state and state["issues"]["nodes"]:
            print(f"kept         stock status {name}: it holds issues")
            continue
        if not dry_run:
            gql(f"archive the stock status {name}", """
                mutation($id: String!) { workflowStateArchive(id: $id) { success } }""", {"id": state["id"]})
        print(f"{would}archived     stock status {name}")

    moved = 0
    for index, status in enumerate(config["statuses"]):
        state = states.get(status["name"])
        if state and state["position"] != position_of(index):
            moved += 1
            if not dry_run:
                gql(f"move the status {status['name']}", """
                    mutation($id: String!, $input: WorkflowStateUpdateInput!) {
                      workflowStateUpdate(id: $id, input: $input) { success }
                    }""", {"id": state["id"], "input": {"position": position_of(index)}})
    if moved:
        print(f"{would}ordered      {moved} statuses")
    elif team:
        print("unchanged    status order")

    views = find_views(team["id"]) if team else set()
    for view in config["views"]:
        if view["name"] in views:
            print(f"unchanged    view {view['name']}")
            continue
        if not dry_run:
            gql(f"create the view {view['name']}", """
                mutation($input: CustomViewCreateInput!) { customViewCreate(input: $input) { success } }""",
                {"input": {"teamId": team["id"], "name": view["name"], "description": view["description"],
                           "shared": True, "filterData": {"state": {"name": {"in": view["statuses"]}}}}})
        print(f"{would}created      view {view['name']}")

    repos = [line.strip() for line in (HERE.parent / "repo-setup" / "repos.txt").read_text().splitlines()
             if line.strip() and not line.startswith("#")]
    print(f"\nBy hand, in Linear > Settings > Integrations > GitHub > Issues Sync, point each repo at {want['name']}:")
    for repo in repos:
        print(f"  {repo}")


if __name__ == "__main__":
    main()
