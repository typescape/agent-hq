#!/usr/bin/env python3
"""What the product roles use to work with captures in Linear.

  linear.py captures                 list the captures that are tagged and waiting
  linear.py cards                    list the cards waiting to be shaped into a brief
  linear.py show ID                  one issue in full: its text, comments, labels and related issues
  linear.py search TEXT              issues whose text matches, to find captures that belong together
  linear.py card --title TITLE --body FILE --captures ID,ID
                                     open a card for one piece of work, link its captures, and take their tag off
  linear.py reject ID --why TEXT     propose that a capture or a card is not taken on, and say why. A founder decides
  linear.py brief CARD --repo OWNER/REPO --title TITLE --body FILE
                                     post a card's brief as a GitHub issue, and record it on the card and its captures
  linear.py labels                   create the labels if the workspace lacks them

A capture is any Linear issue a founder tagged. A card is an issue in the
Agents team that stands for one piece of work until its brief exists. The
names of the tag, the card's label and the team are in intake.json. A capture
or card proposed for rejection is left out of the lists until a founder keeps it.
"""
import argparse
import json
import pathlib
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lib"))
from github import act, gh  # noqa: E402
from linear import gql  # noqa: E402

CONFIG = json.loads((HERE / "intake.json").read_text())
OPEN = {"state": {"type": {"nin": ["completed", "canceled"]}}}
LINE = "identifier title url team { key } state { name }"


def tagged(label):
    """Return the open issues that carry a label and aren't proposed for rejection."""
    found = gql(f"list the issues labelled {label}",
                "query($f: IssueFilter) { issues(first: 100, filter: $f, orderBy: createdAt) { nodes { id " + LINE + " labels { nodes { name } } } } }",
                {"f": dict(OPEN, labels={"name": {"eq": label}})})["issues"]["nodes"]
    waiting = [issue for issue in found if CONFIG["rejection"] not in {name["name"] for name in issue["labels"]["nodes"]}]
    return sorted(waiting, key=lambda issue: issue["identifier"])


def issue(identifier, more=""):
    found = gql(f"read {identifier}", "query($id: String!) { issue(id: $id) { id " + LINE + " " + more + " } }", {"id": identifier})["issue"]
    if not found:
        raise SystemExit(f"refused: Linear has no issue {identifier}")
    return found


def label_id(name):
    found = gql(f"find the label {name}", "query($n: String!) { issueLabels(filter: {name: {eq: $n}}) { nodes { id team { key } } } }", {"n": name})["issueLabels"]["nodes"]
    if not found:
        raise SystemExit(f"refused: Linear has no label {name}. Run: linear.py labels")
    return found[0]["id"]


def team():
    found = gql("find the team", "query($k: String!) { teams(filter: {key: {eq: $k}}) { nodes { id } } }", {"k": CONFIG["team"]})["teams"]["nodes"]
    if not found:
        raise SystemExit(f"refused: Linear has no team with the key {CONFIG['team']}")
    return found[0]


def comment(issue_id, text):
    gql("comment", "mutation($i: CommentCreateInput!) { commentCreate(input: $i) { success } }", {"i": {"issueId": issue_id, "body": text}})


def untag(issue_id, label):
    gql("take a label off", "mutation($id: String!, $l: String!) { issueRemoveLabel(id: $id, labelId: $l) { success } }", {"id": issue_id, "l": label})


def print_lines(issues, none):
    for found in issues:
        print(f"{found['identifier']:<9} {found['team']['key']:<4} {found['state']['name']:<12} {found['title']}  {found['url']}")
    if not issues:
        print(none)


def cmd_show(identifier):
    found = issue(identifier, "description createdAt creator { displayName } labels { nodes { name } } "
                              "comments(first: 50) { nodes { body createdAt user { displayName } } } "
                              "relations(first: 50) { nodes { type relatedIssue { identifier title } } } "
                              "inverseRelations(first: 50) { nodes { type issue { identifier title } } }")
    print(f"{found['identifier']}  {found['title']}\n{found['url']}")
    print(f"Team {found['team']['key']} · {found['state']['name']} · by {(found.get('creator') or {}).get('displayName', 'unknown')} on {found['createdAt'][:10]}"
          f" · labels: {', '.join(label['name'] for label in found['labels']['nodes']) or 'none'}")
    related = [f"{r['relatedIssue']['identifier']} {r['relatedIssue']['title']}" for r in found["relations"]["nodes"]]
    related += [f"{r['issue']['identifier']} {r['issue']['title']}" for r in found["inverseRelations"]["nodes"]]
    if related:
        print("Related: " + "; ".join(related))
    print("\n" + (found.get("description") or "(no text)"))
    for note in sorted(found["comments"]["nodes"], key=lambda note: note["createdAt"]):
        print(f"\n--- {(note.get('user') or {}).get('displayName', 'someone')} on {note['createdAt'][:10]}\n{note['body']}")


def cmd_search(text):
    found = gql("search", "query($t: String!) { searchIssues(term: $t, first: 25) { nodes { " + LINE + " } } }", {"t": text})["searchIssues"]["nodes"]
    print_lines(found, "nothing matches")


def cmd_card(title, body_file, captures):
    text = pathlib.Path(body_file).read_text().strip()
    if not text or not captures:
        raise SystemExit("refused: a card needs text and at least one capture")
    taken = [issue(identifier) for identifier in captures]
    tag, shape, home = label_id(CONFIG["tag"]), label_id(CONFIG["shape"]), team()
    listed = "\n".join(f"- [{found['identifier']}]({found['url']}) {found['title']}" for found in taken)
    made = gql("open the card", "mutation($i: IssueCreateInput!) { issueCreate(input: $i) { issue { id identifier url } } }",
               {"i": {"teamId": home["id"], "title": title, "description": f"{text}\n\n## Captures\n\n{listed}\n", "labelIds": [shape]}})["issueCreate"]["issue"]
    print(f"{made['identifier']}  {made['url']}")
    for found in taken:
        relate(made["id"], found["id"], "related")
        comment(found["id"], f"Taken into [{made['identifier']}]({made['url']}), which a feature owner will shape into a brief.")
        untag(found["id"], tag)


def cmd_reject(identifier, why):
    """Propose that a capture or a card isn't taken on. It keeps its tag, and nothing starts on it until a founder decides."""
    found = issue(identifier)
    if not why.strip():
        raise SystemExit("refused: say why, with what you checked")
    comment(found["id"], f"{CONFIG['proposal_starts']} {why.strip()}")
    gql("add a label", "mutation($id: String!, $l: String!) { issueAddLabel(id: $id, labelId: $l) { success } }",
        {"id": found["id"], "l": label_id(CONFIG["rejection"])})
    print(f"proposed {identifier} for rejection. A founder decides.")


def card_of(url, wait):
    """Return the Linear issue that GitHub's sync made for an issue, waiting a while for it to appear. None if it never does."""
    for attempt in range(max(wait // 5, 1)):
        found = gql("find the brief's own card", "query($u: String!) { attachmentsForURL(url: $u) { nodes { issue { id identifier } } } }",
                    {"u": url})["attachmentsForURL"]["nodes"]
        if found:
            return found[0]["issue"]
        if attempt + 1 < max(wait // 5, 1):
            time.sleep(5)
    return None


def relate(issue_id, other_id, kind):
    gql("link two issues", "mutation($i: IssueRelationCreateInput!) { issueRelationCreate(input: $i) { success } }",
        {"i": {"issueId": issue_id, "relatedIssueId": other_id, "type": kind}})


BRIEF_LABEL = "agent-brief"
KINDS = ("[Feature]", "[Bug]")


def cmd_brief(identifier, repo, title, body_file, wait=90):
    """Post a card's brief to GitHub, tell the card and its captures, then fold the card into the brief's own card.

    The issue is labelled as a brief only after the card says where it is, so
    whoever watches both sees the card's brief before the brief's review starts.
    """
    text = pathlib.Path(body_file).read_text().strip()
    if not text or not title.startswith(KINDS):
        raise SystemExit("refused: a brief needs text, and a title that starts with [Feature] or [Bug]")
    card = issue(identifier, "relations(first: 50) { nodes { relatedIssue { id identifier title url } } }")
    captures = [relation["relatedIssue"] for relation in card["relations"]["nodes"]]
    listed = "\n".join(f"- [{capture['identifier']}]({capture['url']}) {capture['title']}" for capture in captures)
    made = gh(f"post the brief in {repo}", f"repos/{repo}/issues", method="POST",
              fields=[("title", title), ("body", text + (f"\n\n## Captures\n\n{listed}\n" if listed else "\n"))])
    brief = made["html_url"]
    comment(card["id"], f"{CONFIG['brief_starts']} {brief}")
    for capture in captures:
        comment(capture["id"], f"A brief that covers this is written: {brief}")
    untag(card["id"], label_id(CONFIG["shape"]))
    worked, problem = act(f"label {brief}", f"repos/{repo}/issues/{made['number']}/labels", fields=[("labels[]", BRIEF_LABEL)])
    if not worked:
        raise SystemExit(f"{brief} is posted, but {problem}. Add the label {BRIEF_LABEL} to it.")
    print(brief)
    synced = card_of(brief, wait)
    if not synced or synced["id"] == card["id"]:
        print(f"{identifier} stays open: Linear has no card for the brief yet. It can be closed by hand once it does.")
        return
    for capture in captures:
        relate(synced["id"], capture["id"], "related")
    relate(card["id"], synced["id"], "duplicate")
    print(f"{identifier} is now a duplicate of {synced['identifier']}, which carries the captures")


def cmd_labels():
    home = team()
    for name, team_id in ((CONFIG["tag"], None), (CONFIG["rejection"], None), (CONFIG["shape"], home["id"])):
        there = gql("find a label", "query($n: String!) { issueLabels(filter: {name: {eq: $n}}) { nodes { id } } }", {"n": name})["issueLabels"]["nodes"]
        if there:
            print(f"unchanged    label {name}")
            continue
        made = {"name": name, "color": CONFIG["colors"][name], "description": CONFIG["says"][name]}
        gql("create a label", "mutation($i: IssueLabelCreateInput!) { issueLabelCreate(input: $i) { success } }", {"i": dict(made, **({"teamId": team_id} if team_id else {}))})
        print(f"created      label {name}" + (f" in {CONFIG['team']}" if team_id else " for every team"))


def main():
    parser = argparse.ArgumentParser(prog="linear.py", description="Work with captures and cards in Linear.")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("captures", "cards", "labels"):
        commands.add_parser(name)
    commands.add_parser("show").add_argument("id")
    commands.add_parser("search").add_argument("text")
    card = commands.add_parser("card")
    card.add_argument("--title", required=True)
    card.add_argument("--body", required=True)
    card.add_argument("--captures", required=True)
    reject = commands.add_parser("reject")
    reject.add_argument("id")
    reject.add_argument("--why", required=True)
    brief = commands.add_parser("brief")
    brief.add_argument("id")
    brief.add_argument("--repo", required=True)
    brief.add_argument("--title", required=True)
    brief.add_argument("--body", required=True)
    asked = parser.parse_args()
    if asked.command == "captures":
        print_lines(tagged(CONFIG["tag"]), "no capture is tagged")
    elif asked.command == "cards":
        print_lines(tagged(CONFIG["shape"]), "no card is waiting to be shaped")
    elif asked.command == "labels":
        cmd_labels()
    elif asked.command == "show":
        cmd_show(asked.id)
    elif asked.command == "search":
        cmd_search(asked.text)
    elif asked.command == "card":
        cmd_card(asked.title, asked.body, [part.strip() for part in asked.captures.split(",") if part.strip()])
    elif asked.command == "reject":
        cmd_reject(asked.id, asked.why)
    elif asked.command == "brief":
        cmd_brief(asked.id, asked.repo, asked.title, asked.body)
    return 0


if __name__ == "__main__":
    sys.exit(main())
