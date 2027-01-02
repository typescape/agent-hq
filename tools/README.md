# Tools

The tools that power the company live here. Roles use them, and DevOps maintains them.

## Setting up a machine

A new machine needs only this repo cloned. Getting that far takes git and Python, which a Mac gets from Apple's Command Line Tools (`xcode-select --install`). Two commands then bring the company up:

```bash
tools/setup
```

```bash
tools/lead/lead.py up
```

`tools/setup` assumes nothing else is on the machine. It names every program the machine lacks and, after one question, installs them all: Homebrew on a Mac that lacks it, then git, `gh`, Claude Code, Antigravity's `agy` and ffmpeg. It uses Homebrew where the machine has it, a program's own installer where it has one, and apt on a Linux machine. If the machine lacks Herdr, it offers to install the Herdr app, or herdr-core alone on a machine with no desktop, and it starts the core. It settles Claude's question about trusting the folder runs live in, once, after asking. Then it asks for what the two agent accounts are missing: a GitHub token each, and a Linear key for Dev Agent. Each is pasted with the input hidden, checked against GitHub or Linear, and saved under `~/.agent-hq/accounts/` where only its owner can read it. It refuses a token from the wrong account, a token that can't write issues, and a token that can't read a repo's checks or its review threads. It is safe to run again, and `tools/setup --check` reports without asking or changing anything.

Three things still need a person, because each is a sign-in in a browser: `gh auth login`, and running `claude` and `agy` once each. Setup says which of these are still to do. Homebrew's installer asks for the Mac's password. If setup installed a program somewhere this terminal doesn't search yet, it says to open a new terminal before starting the lead.

A rule for this repo: anything `tools/setup` or the roles' tools run is installed by `tools/setup` when it is missing. A new tool that needs a program adds it to the list in `tools/setup`, and never assumes it is there.

To take Herdr off a machine again, so `tools/setup` can install it fresh:

```bash
tools/uninstall-herdr --dry-run
```

```bash
tools/uninstall-herdr
```

It stops herdr-core, which ends the terminals it is running, then removes the app, the core and their commands. Herdr's settings and mods are kept unless you add `--purge`. It never touches the account files or the record of runs under `~/.agent-hq`.

The labels on the repos and the team in Linear are set up once for the company, not for each machine. [`repo-setup/`](repo-setup/README.md) and [`linear-setup/`](linear-setup/README.md) do that.

## The tools

| Tool | What it does | State |
| --- | --- | --- |
| `setup` | Sets a machine up to run the company: installs the programs it lacks and saves each account's sign-ins. | The sign-ins, Herdr, Node and the browser have run on a founder's Mac. Installing git, `gh`, Claude Code, `agy`, ffmpeg and Homebrew has run against stand-ins only. |
| `uninstall-herdr` | Removes the Herdr app and herdr-core from a machine. | Built and tested against a made-up home folder. Only its dry run has been run on a real machine. |
| [`access/`](access/README.md) | Will give cloud sessions short-lived access to the company's systems, with no permanent key inside a sandbox, through the `agentctl` command roles run. | Not designed here. Each company fills it in for its own cloud. |
| [`store/`](store/README.md) | Holds what accumulates as roles work: entries, lessons, work logs and claims, with a searchable copy. | Agreed in outline. Not built. |
| [`repo-setup/`](repo-setup/README.md) | Makes a repo ready for roles to work in. Today that means its labels. | Built, and run on the three repos in scope. |
| [`linear-setup/`](linear-setup/README.md) | Sets up the Linear team the founders use to follow and steer the work: its statuses and views. | Built, and run once. |
| [`linear-mirror/`](linear-mirror/README.md) | Moves each Linear issue to the status its GitHub labels say, and carries two founder decisions back as labels. | Built. The lead's tool runs it on every look, and it has moved real cards. Carrying decisions back is switched off. |
| [`lead/`](lead/README.md) | Starts each role when its work is due, carries out a founder's slash commands, and serves the status page a founder watches. | Built, and running on a founder's Mac, where it has started real roles on Claude and on Google's agent. |
| [`herdr-panel/`](herdr-panel/README.md) | The company's view in the Herdr app: each role's session as a chat you can answer, and the company on the right with what waits on a founder. The chat is Mobius, the company's own chat view, which `setup` installs at one exact commit, on a base release whose files it checks first. The company panel is ours. | Both have run on a founder's Mac. Whether the company's layout shows them side by side has not been confirmed. |
| [`evidence/`](evidence/README.md) | Gives the builder, the build reviewer and the evaluator a browser to open the app in, and keeps their pictures so they show inside the pull request. | Tested against stand-ins, and the browser has taken a real picture. The evidence repo exists, and both agent accounts pass setup's check that they may store pictures there. No role has stored one yet. |
| [`linear/`](linear/README.md) | What the product owner and the feature owner use to turn captures tagged in Linear into cards and then briefs, so nothing rough is written to GitHub. | Every command has been run against the real workspace on throwaway issues. No role has used it yet. |
| `task/` | `open.py` opens a task: the issue that holds the plan for one pull request, linked under its brief. The planner runs it. `order.py` sets which tasks a task is evaluated with and which merge before it, as a section of its body that the lead reads. `handback.py` hands a task's plan back to the planner when the builder finds a locked contract wrong. `planned.py` says the planner has opened every task of a brief. | Built and tested with a stand-in for GitHub. The link it makes was checked against GitHub by hand. No role has used it yet. `order.py`, `handback.py` and `planned.py` have not been run against GitHub. |
| `eval/` | `open.py` opens an eval issue under a brief: the final eval of a group of pull requests, with its cases and regression checks, from the planner's file, and revises one. `show.py` prints an eval as the lead reads it: its group, each pull request with its labels, and its cases. `record.py` keeps one case's result and stores its pictures, and `verdict.py` works out the verdict and posts the run: its results comment, the verdict line, and each pull request's comment and label. | Tested with a stand-in for GitHub. No role has used them yet. |
| `reject/` | `propose.py` proposes that a brief or a task on GitHub is rejected: it comments with the reason and adds `agent-rejection-proposed`. A founder then comments `/reject` or `/keep`. | Run against stand-ins only. |
| `ask/` | `founder.py` asks a founder a question a role can't go on without: it comments with the question and its options and adds `agent-needs-human-input`. The lead's tool holds that piece of work and the company panel lists the question. A founder then comments `/answer`. | Run against stand-ins only. The label isn't on the product repos yet. |
| `checks/` | `read.py` says how the checks stand on a pull request's latest commit: which failed and which are still running. The build reviewers run it, and the lead's tool reads checks the same way before it sets `agent-pr-signed-off`. | Run by hand against a real pull request in product-app, with a different token from the agents'. No role has used it yet. |
| `threads/` | `threads.py` lists the review threads on a pull request, and replies in, resolves or reopens one. The builder and the build reviewers use it so that no thread is left open at sign-off, and the lead's tool reads threads the same way before it sets `agent-pr-signed-off`. | Run against stand-ins only. Whether the agent accounts' tokens may resolve a thread has not been tried. |
| `check` | Runs every check this repo has: its JSON parses, its programs parse, its Markdown links lead somewhere, and every test passes. CI runs it on each pull request and on `main`, on two versions of Python. | Run here and in tests. Its first run in CI is the pull request that adds it. |
| `lib/` | Code the tools share: the Linear API call and reading issues from GitHub. | |

Each tool gets its own folder. A tool's deploy is limited to its folder, so editing a job file never redeploys a tool.

What a tool stores stays out of this repo. The repo holds the tool, not its data.
