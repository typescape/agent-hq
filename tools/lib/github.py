"""Reads issues and pull requests from GitHub through gh, shared by the tools that need them."""
import json
import re
import subprocess

from linear import fail

CLOSES = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\b:?\s+"
    r"(?:https://github\.com/([\w.-]+/[\w.-]+)/issues/(\d+)|([\w.-]+/[\w.-]+)?#(\d+))",
    re.IGNORECASE,
)


def closing_references(body, repo):
    """List the (repo, number) of each issue a pull request's description says it closes."""
    found = []
    for url_repo, url_number, short_repo, short_number in CLOSES.findall(body or ""):
        found.append((url_repo or short_repo or repo, int(url_number or short_number)))
    return found


def gh(doing, path, method="GET", fields=()):
    """Call GitHub's REST API through gh and return the parsed reply, or stop with exit code 2."""
    command = ["gh", "api", "-X", method, path]
    for name, value in fields:
        command += ["-f", f"{name}={value}"]
    done = subprocess.run(command, capture_output=True, text=True)
    if done.returncode != 0:
        fail(doing, (done.stderr or done.stdout).strip()[:300])
    return json.loads(done.stdout) if done.stdout.strip() else None


def gh_pages(doing, path):
    """Read every page of a GitHub list."""
    items, page = [], 1
    while True:
        batch = gh(doing, f"{path}{'&' if '?' in path else '?'}per_page=100&page={page}")
        items += batch
        if len(batch) < 100:
            return items
        page += 1


def issue_ref(api_url):
    """Turn GitHub's API address of an issue into "owner/repo#number", or None when there is none."""
    found = re.search(r"/repos/([^/]+/[^/]+)/issues/(\d+)$", api_url or "")
    return f"{found.group(1)}#{found.group(2)}" if found else None


def facts(item):
    """Keep the parts of a GitHub issue or pull request the tools read."""
    return {"number": item["number"], "state": item["state"], "state_reason": item.get("state_reason"),
            "labels": {label["name"] for label in item["labels"]}, "body": item.get("body"),
            "is_pull_request": "pull_request" in item, "title": item.get("title", ""), "url": item.get("html_url", ""),
            "parent": issue_ref(item.get("parent_issue_url")), "sub_issues": (item.get("sub_issues_summary") or {}).get("total", 0),
            "sub_issues_done": (item.get("sub_issues_summary") or {}).get("completed", 0)}


def read_repo(repo, since=None):
    """Read a repo's open issues and pull requests, and the ones closed since a date if one is given, keyed by number."""
    items = {}
    for query in ("state=open",) + ((f"state=closed&since={since}",) if since else ()):
        for item in gh_pages(f"read {repo}", f"repos/{repo}/issues?{query}"):
            items[item["number"]] = facts(item)
    return items


def whose_token(env):
    """Return the GitHub login a set of sign-ins belongs to, or None when GitHub won't say."""
    done = subprocess.run(["gh", "api", "user", "--jq", ".login"], capture_output=True, text=True, env=env)
    return done.stdout.strip() if done.returncode == 0 and done.stdout.strip() else None


def reach(repo, env):
    """Say what a set of sign-ins can do in a repo: "write", "read" or "none".

    An empty request to create a label is turned down as invalid when the
    sign-in may write issues and as forbidden when it may not. Neither creates
    anything.
    """
    read = subprocess.run(["gh", "api", f"repos/{repo}/labels?per_page=1"], capture_output=True, text=True, env=env)
    if read.returncode != 0:
        return "none"
    write = subprocess.run(["gh", "api", "-X", "POST", f"repos/{repo}/labels"], capture_output=True, text=True, env=env)
    return "write" if "HTTP 422" in write.stderr or '"status":"422"' in write.stdout else "read"


SEEN_VERSIONS = {}


def changed_since(repo, moment):
    """Say whether any issue or pull request in a repo changed at or after a moment, with one small request.

    The request names the version of the answer seen last. GitHub replies
    "not modified" to that without counting it against the hourly limit, so
    this can be asked every few seconds. A request that fails counts as no
    change, and the slower full look reports the trouble.
    """
    path = f"repos/{repo}/issues?state=all&sort=updated&direction=desc&per_page=1"
    known = ["-H", f"If-None-Match: {SEEN_VERSIONS[repo]}"] if repo in SEEN_VERSIONS else []
    done = subprocess.run(["gh", "api", "-i", path] + known, capture_output=True, text=True)
    head, _, body = done.stdout.replace("\r\n", "\n").partition("\n\n")
    lines = head.splitlines()
    if not lines or lines[0].split()[1:2] != ["200"]:
        return False
    version = next((line.split(":", 1)[1].strip() for line in lines if line.lower().startswith("etag:")), None)
    if version:
        SEEN_VERSIONS[repo] = version
    try:
        newest = json.loads(body)
    except ValueError:
        return False
    return bool(newest) and newest[0]["updated_at"] >= moment


def comments_since(repo, since):
    """List the comments on a repo's issues and pull requests made or edited since a moment, oldest first.

    `reacted` says a thumbs-up or a confused face is already on the comment.
    """
    comments = gh_pages(f"read the comments in {repo}", f"repos/{repo}/issues/comments?since={since}&sort=created&direction=asc")
    return [{"id": comment["id"], "number": int(comment["issue_url"].rsplit("/", 1)[1]), "by": comment["user"]["login"],
             "url": comment["html_url"], "at": comment["created_at"], "body": comment.get("body") or "",
             "reacted": any((comment.get("reactions") or {}).get(kind) for kind in ("+1", "confused"))}
            for comment in comments]


def mentions_account(body, name):
    """Say whether a comment mentions an account by its whole name."""
    return bool(re.search(rf"(?<![\w-])@{re.escape(name)}(?![\w-])", body, re.IGNORECASE))


def command_in(body):
    """Return the slash command a comment opens with, such as "approve" for "/approve", or None."""
    found = re.match(r"\s*/([a-z][a-z-]*)(?:\s|$)", body)
    return found.group(1) if found else None


def act(doing, path, method="POST", fields=(), typed=False):
    """Make one change on GitHub through gh. Return (worked, what GitHub said when it did not).

    `typed` sends each field as a number or a true or false where it reads as one, which GitHub needs for ids.
    """
    command = ["gh", "api", "-X", method, path]
    for name, value in fields:
        command += ["-F" if typed else "-f", f"{name}={value}"]
    done = subprocess.run(command, capture_output=True, text=True)
    return done.returncode == 0, "" if done.returncode == 0 else f"could not {doing}: {(done.stderr or done.stdout).strip()[:200]}"


def act_json(doing, path, method, payload):
    """Make one change on GitHub that needs a JSON body, such as storing a file. Return (worked, what GitHub said when it did not)."""
    done = subprocess.run(["gh", "api", "-X", method, path, "--input", "-"], input=json.dumps(payload), capture_output=True, text=True)
    return done.returncode == 0, "" if done.returncode == 0 else f"could not {doing}: {(done.stderr or done.stdout).strip()[:200]}"


def can_store(repo, env):
    """Say what a set of sign-ins can do with a repo's files: "write", "read" or "none". It stores nothing.

    A request to store a file with no content is turned down as invalid when
    the sign-in may write files, and as forbidden or not found when it may not.
    """
    return storing(repo, env)[0]


def storing(repo, env):
    """Return (what the sign-ins can do with a repo's files, what GitHub said when that is not "write")."""
    read = subprocess.run(["gh", "api", f"repos/{repo}", "--jq", ".full_name"], capture_output=True, text=True, env=env)
    if read.returncode != 0:
        return "none", (read.stderr or read.stdout).strip().splitlines()[-1][:160] if (read.stderr or read.stdout).strip() else "no answer"
    write = subprocess.run(["gh", "api", "-X", "PUT", f"repos/{repo}/contents/.can-store-check", "--input", "-"],
                           input=json.dumps({"message": "A check that stores nothing"}), capture_output=True, text=True, env=env)
    said = (write.stderr or write.stdout).strip()
    if "HTTP 422" in said or '"status":"422"' in said:
        return "write", ""
    return "read", said.splitlines()[-1][:160] if said else "no answer"


def pull_heads(repo):
    """Return the latest commit of each open pull request in a repo, by number."""
    return {pull["number"]: pull["head"]["sha"] for pull in gh_pages(f"read the pull requests in {repo}", f"repos/{repo}/pulls?state=open")}


def read_quietly(path, env=None):
    """Read one thing from GitHub. Return (the parsed reply, "") or (None, what GitHub said), and never stop the program."""
    done = subprocess.run(["gh", "api", path], capture_output=True, text=True, env=env)
    if done.returncode != 0:
        said = (done.stderr or done.stdout).strip()
        return None, said.splitlines()[-1][:200] if said else "no answer"
    try:
        return json.loads(done.stdout), ""
    except ValueError:
        return None, "an answer that isn't JSON"


def checks_of(repo, commit, passed, env=None):
    """Say how the checks on one commit stand. `commit` is the whole id, and `passed` lists the results that count as passed.

    Return {"failed": [names], "running": [names], "passed": a count}, or
    {"unreadable": what GitHub said} when the sign-in may not read them. A
    check is a GitHub Actions workflow run or a commit status. They are read
    through the Actions and Commit statuses parts of the API, which a
    fine-grained token can be given. GitHub's Checks API refuses those tokens,
    so a check that some other app reports only there isn't seen. Only the
    latest run of each workflow counts. A failed run is named by its jobs
    that failed, as "workflow / job", the way GitHub shows them.
    """
    runs, said = read_quietly(f"repos/{repo}/actions/runs?head_sha={commit}&per_page=100", env)
    if runs is None:
        return {"unreadable": f"reading the workflow runs: {said}"}
    statuses, said = read_quietly(f"repos/{repo}/commits/{commit}/status?per_page=100", env)
    if statuses is None:
        return {"unreadable": f"reading the commit statuses: {said}"}
    latest = {}
    for run in sorted(runs.get("workflow_runs", []), key=lambda run: (run.get("created_at") or "", run["id"])):
        latest[(run.get("workflow_id"), run.get("event"))] = run
    found = {"failed": [], "running": [], "passed": 0}
    for run in latest.values():
        name = run.get("name") or f"workflow run {run['id']}"
        if run.get("status") != "completed":
            found["running"].append(name)
        elif run.get("conclusion") in passed:
            found["passed"] += 1
        else:
            jobs, _ = read_quietly(f"repos/{repo}/actions/runs/{run['id']}/jobs?filter=latest&per_page=100", env)
            bad = [job["name"] for job in (jobs or {}).get("jobs", [])
                   if job.get("status") == "completed" and job.get("conclusion") not in passed]
            found["failed"] += [f"{name} / {job}" for job in bad] or [name]
    for status in statuses.get("statuses", []):
        if status["state"] == "pending":
            found["running"].append(status["context"])
        elif status["state"] in passed:
            found["passed"] += 1
        else:
            found["failed"].append(status["context"])
    return {"failed": sorted(found["failed"]), "running": sorted(found["running"]), "passed": found["passed"]}


def checks_reach(repo, env):
    """Say what stops a set of sign-ins from reading a repo's checks, in GitHub's words, or "" when nothing does.

    It asks for one workflow run and for the commit statuses of the default
    branch, the two things checks_of reads.
    """
    for path in (f"repos/{repo}/actions/runs?per_page=1", f"repos/{repo}/commits/HEAD/status?per_page=1"):
        _, said = read_quietly(path, env)
        if said:
            return said
    return ""


def pull_head(repo, number, env=None):
    """Return (the whole id of a pull request's latest commit, "") or (None, what GitHub said when it can't be read)."""
    pull, said = read_quietly(f"repos/{repo}/pulls/{number}", env)
    commit = ((pull or {}).get("head") or {}).get("sha")
    return commit, "" if commit else said or "an answer that names no commit"


THREADS = """query($owner: String!, $name: String!, $number: Int!, $after: String) {
  viewer { login }
  repository(owner: $owner, name: $name) { pullRequest(number: $number) { reviewThreads(first: 100, after: $after) {
    pageInfo { hasNextPage endCursor }
    nodes { id isResolved isOutdated path line
            opened: comments(first: 1) { nodes { author { login __typename } body url } }
            latest: comments(last: 1) { nodes { id author { login __typename } } } } } } } }"""
THREAD_CHANGES = {
    "resolve": "mutation($thread: ID!) { resolveReviewThread(input: {threadId: $thread}) { thread { isResolved } } }",
    "reopen": "mutation($thread: ID!) { unresolveReviewThread(input: {threadId: $thread}) { thread { isResolved } } }",
    "reply": "mutation($thread: ID!, $body: String!) { addPullRequestReviewThreadReply("
             "input: {pullRequestReviewThreadId: $thread, body: $body}) { comment { url } } }",
}


def graphql(query, fields, env=None):
    """Ask GitHub's GraphQL API one thing through gh. Return (the data, "") or (None, what GitHub said). A whole number is sent as one."""
    command = ["gh", "api", "graphql", "-f", f"query={query}"]
    for name, value in fields:
        command += ["-F" if isinstance(value, int) else "-f", f"{name}={value}"]
    done = subprocess.run(command, capture_output=True, text=True, env=env)
    said = (done.stderr or done.stdout).strip()
    if done.returncode != 0:
        return None, said.splitlines()[-1][:200] if said else "no answer"
    try:
        reply = json.loads(done.stdout)
    except ValueError:
        return None, "an answer that isn't JSON"
    if reply.get("errors") or not reply.get("data"):
        return None, "; ".join(error.get("message", "") for error in reply.get("errors") or [])[:200] or "an answer with nothing in it"
    return reply["data"], ""


def name_of(author):
    """Name who wrote a comment the way the REST API does, so an app's name ends in [bot]. A deleted account reads as "ghost"."""
    if not author:
        return "ghost"
    return author["login"] + ("[bot]" if author.get("__typename") == "Bot" and not author["login"].endswith("[bot]") else "")


def threads_of(repo, number, env=None):
    """List the review threads on a pull request, oldest first, and say whose sign-in read them.

    A review thread is one inline comment on the code and the replies under
    it. Return {"viewer": login, "threads": [...]}, or {"unreadable": what
    GitHub said}. Each thread has its id, whether it is resolved, whether
    GitHub marks it outdated because the code under it changed, its file and
    line, who opened it, who wrote in it last and the id of that comment,
    its first words and its address. Only GraphQL knows whether a thread is resolved. The REST API
    does not.
    """
    owner, name = repo.split("/")
    threads, after, viewer = [], None, None
    while True:
        fields = [("owner", owner), ("name", name), ("number", int(number))] + ([("after", after)] if after else [])
        data, said = graphql(THREADS, fields, env)
        pull = ((data or {}).get("repository") or {}).get("pullRequest")
        if not pull:
            return {"unreadable": said or f"{repo} has no pull request {number} that this sign-in can read"}
        viewer = data["viewer"]["login"]
        for node in pull["reviewThreads"]["nodes"]:
            opened, latest = (node["opened"]["nodes"] or [{}])[0], (node["latest"]["nodes"] or [{}])[0]
            threads.append({"id": node["id"], "resolved": node["isResolved"], "outdated": node["isOutdated"], "path": node.get("path") or "",
                            "line": node.get("line"), "by": name_of(opened.get("author")), "last_by": name_of(latest.get("author")), "last_id": latest.get("id", ""),
                            "words": " ".join((opened.get("body") or "").split())[:120], "url": opened.get("url", "")})
        page = pull["reviewThreads"]["pageInfo"]
        if not page["hasNextPage"]:
            return {"viewer": viewer, "threads": threads}
        after = page["endCursor"]


def change_thread(what, thread, body=None, env=None):
    """Resolve a review thread, reopen it, or reply in it. Return (worked, what GitHub said when it did not)."""
    data, said = graphql(THREAD_CHANGES[what], [("thread", thread)] + ([("body", body)] if what == "reply" else []), env)
    return data is not None, "" if data is not None else f"could not {what} the thread: {said}"


def threads_reach(repo, env):
    """Say what stops a set of sign-ins from reading a repo's review threads, in GitHub's words, or "" when nothing does.

    It asks GraphQL for one thread of one pull request. A repo with no pull
    request still answers.
    """
    owner, name = repo.split("/")
    query = ("query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) { pullRequests(first: 1) "
             "{ nodes { reviewThreads(first: 1) { nodes { isResolved } } } } } }")
    data, said = graphql(query, [("owner", owner), ("name", name)], env)
    return "" if data and data.get("repository") else said or "GitHub named no repository"


def reviews_of(repo, number):
    """List the reviews on a pull request, oldest first: who gave each, its verdict and the commit it covers."""
    reviews = gh_pages(f"read the reviews on {repo}#{number}", f"repos/{repo}/pulls/{number}/reviews")
    return [{"id": review["id"], "by": review["user"]["login"], "state": review["state"], "commit": review.get("commit_id"),
             "at": review.get("submitted_at") or ""} for review in reviews if review.get("user")]


def pull_state(repo, number):
    """Say how a pull request stands: whether it is open, whether it was merged, and what its description says it closes. None if it can't be read."""
    done = subprocess.run(["gh", "api", f"repos/{repo}/pulls/{number}"], capture_output=True, text=True)
    if done.returncode != 0:
        return None
    pull = json.loads(done.stdout)
    return {"open": pull["state"] == "open", "merged": bool(pull.get("merged")), "closes": closing_references(pull.get("body"), repo)}


def issue_state(repo, number):
    """Say whether an issue or pull request is "open" or "closed", read by itself. None if it can't be read."""
    done = subprocess.run(["gh", "api", f"repos/{repo}/issues/{number}", "--jq", ".state"], capture_output=True, text=True)
    return done.stdout.strip() if done.returncode == 0 and done.stdout.strip() in ("open", "closed") else None


def read_list_quietly(path, env=None, pages=20):
    """Read every page of a list from GitHub. Return (the list, "") or (None, what GitHub said), and never stop the program.

    A list longer than `pages` pages reads as unreadable, so a caller never acts on part of one.
    """
    found = []
    for page in range(1, pages + 1):
        batch, said = read_quietly(f"{path}{'&' if '?' in path else '?'}per_page=100&page={page}", env)
        if not isinstance(batch, list):
            return None, said or "an answer that isn't a list"
        found += batch
        if len(batch) < 100:
            return found, ""
    return None, f"a list longer than {pages} pages"


def issue_facts(repo, number, env=None):
    """Read one issue by itself, with the parts the tools read. Return (the facts, "") or (None, what GitHub said)."""
    issue, said = read_quietly(f"repos/{repo}/issues/{number}", env)
    if not isinstance(issue, dict) or "number" not in issue:
        return None, said or "an answer that names no issue"
    return dict(facts(issue), repo=repo), ""


def sub_issues_of(repo, number, env=None):
    """List the issues under one issue, in whichever repo each is, read from that issue itself. Return (the list, "") or (None, what GitHub said)."""
    listed, said = read_list_quietly(f"repos/{repo}/issues/{number}/sub_issues", env)
    if listed is None:
        return None, said
    found = []
    for issue in listed:
        where = issue_ref(issue.get("url"))
        if not where:
            return None, "a sub-issue with no address"
        found.append(dict(facts(issue), repo=where.rsplit("#", 1)[0]))
    return found, ""


def history_of(repo, number, env=None):
    """Read what happened to one issue. Return ({"reopened": whether it was ever reopened, "pulls": [...]}, "") or (None, what GitHub said).

    `pulls` lists each pull request that mentions the issue, with its name,
    whether it is open, whether it was merged, and the issues its description
    says it closes. GitHub's timeline of an issue holds all of it, pull
    requests in other repos included.
    """
    events, said = read_list_quietly(f"repos/{repo}/issues/{number}/timeline", env)
    if events is None:
        return None, said
    pulls = {}
    for event in events:
        source = (event.get("source") or {}).get("issue") or {}
        home = (source.get("repository") or {}).get("full_name")
        if event.get("event") == "cross-referenced" and source.get("pull_request") and home:
            pulls[f"{home}#{source['number']}"] = {
                "ref": f"{home}#{source['number']}", "open": source.get("state") == "open",
                "merged": bool(source["pull_request"].get("merged_at")),
                "closes": [f"{found[0]}#{found[1]}" for found in closing_references(source.get("body"), home)]}
    return {"reopened": any(event.get("event") == "reopened" for event in events), "pulls": list(pulls.values())}, ""
