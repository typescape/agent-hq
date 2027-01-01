# The company layout for Herdr

What turns [the Herdr app](https://herdr.dev)'s window into a view of the company: each role's session as a chat you can answer, and the company on the right.

It is two things put together:

- **Mobius**, for the chat. Mobius is the company's own chat view for Herdr. It shows each agent's tab as a conversation with a reply box. It lives in its own repository, and `tools/setup` installs it at one exact commit. The address in [`mobius.json`](mobius.json), `your-org/mobius`, is a placeholder: point it at your own copy of Mobius, or setup leaves the chat view out and says so. [Where Mobius comes from](#where-mobius-comes-from) says what it is built on.
- **The company panel**, which is ours. It shows what waits on a founder, each brief with its roles, and what has gone wrong. Herdr calls a plugin like this a mod.

The company's layout is Mobius's layout with the company panel added as a column on the right.

**How far this has been tried.** `tools/setup` has installed the chat view on a founder's Mac, and a founder has used it there. The company panel has run on that Mac too. Whether the company's layout shows the two side by side has not been confirmed. Mobius's newest changes have not been seen in Herdr.

## What you see

| Where | Shows |
| --- | --- |
| Top bar | Mobius's: one pill for each tab with its status, and buttons for a new tab and for the agent's real terminal |
| Left, hidden until Cmd-B | Mobius's sidebar: Needs you, Overview and your spaces |
| Middle | The shown tab's conversation, with a reply box under it. A card appears above the box when the agent asks a question or asks permission |
| Right | The company, in one panel. See below |

Every screen is described in the guide of the program Mobius is built on: its [README](https://github.com/minchenlee/flockbook#readme) and [`RECIPE.md`](https://github.com/minchenlee/flockbook/blob/v0.17.0/herdr-app/RECIPE.md).

The company panel, top to bottom:

| Section | Shows | A click |
| --- | --- | --- |
| Lead | A green dot while the lead is running, a red one and "not running" when it isn't. "Check now" on the right | Makes the lead look again at once |
| Your decisions | The work is fine and it is a founder's turn. Each approval a founder owes, with an Approve button. Each thing a role proposed for rejection, with its reason and Reject and Keep buttons. Each question a role asked with `tools/ask/founder.py`, with its words, the items it holds and a button that opens it in GitHub, where a founder comments `/answer`. Each approved pull request, waiting to be merged. Each signed pull request held by a review thread a founder opened, once an agent has answered it, with a button that opens it in GitHub. Each role stopped on a question, with a button that goes to its tab | The title opens the issue or pull request in the browser |
| Briefs | Each open brief with its stage, its tasks and pull requests, and the roles on it with what each is doing. A red `!` marks a brief that has something waiting on you | A role: its tab. A brief, task or pull request: the browser |
| Problems | Something went wrong and the work has stopped: a step that failed twice, a run that died, or a signed pull request whose checks or review threads can't be read, or whose checks still fail after it was sent back for them. Each has the lead's note on what happened | Opens the issue in the browser |

## The chat is Mobius

- **It covers every role.** Mobius reads Claude Code's conversations and Antigravity's, so the planner, the builder and both build reviewers all show as chats.
- **You can answer there.** The reply box sends what you type to the role's terminal. Ctrl-` shows the real terminal.
- **Roles here rarely ask permission.** They run unattended, so Mobius's approval cards will mostly stay out of sight. A role whose terminal is stopped on a question, such as permission to run a command, shows in Mobius's "Needs you" and under "Your decisions" in the company panel. A role that ends its turn with a question for a founder shows in neither by itself: its terminal is idle. It shows under "Your decisions" when it asked with `tools/ask/founder.py`, and never in "Needs you".
- **It reads the labels the lead's tool sets.** The tool places each session in a space and a tab by labelling its terminal. Mobius reads those labels and doesn't change them.

### Where Mobius comes from

Mobius is the company's own flavour of [Flockbook](https://github.com/minchenlee/flockbook), a program by Minchen Lee under the MIT licence. Mobius starts from Flockbook 0.17.0 with its history, and adds our changes on top. Each change is one commit with a test, and its README lists them.

It reaches a machine in two parts, both named in [`mobius.json`](mobius.json):

- **The base release** is release 0.17.0 of the program Mobius is built on. It gives the helper program, the layout, the themes and the keys. `tools/setup` downloads it, checks every file against the checksums in `mobius.json`, and only then runs the release's own installer on the files it checked. A file that doesn't match stops the install before anything runs.
- **Mobius's own mod** is fetched at the commit `mobius.json` names and copied over the base release's mod in the Herdr app.

Some names on the machine are still the base release's, because its files carry them: the helper is `flockbook-modfeed`, the mod and the base layout are called `flockbook` inside the Herdr app, and its files are kept in `~/.config/herdr-app/flockbook/`. Mobius will get names of its own once it builds its own helper.

- **The commit is named in full.** Git names a commit by a hash of everything in it, so setup gets exactly the code this repo was written against, and never whatever is newest in Mobius.
- **The checkout** is kept at `~/.agent-hq/mobius`. Setup brings it back to the named commit if anything in it was changed.
- **The Herdr app checks the mod after the copy.** If it finds a problem, setup puts every file back as it was.
- **The helper's own check for updates is turned off**, because this repo is where the versions are chosen.

To ship a change: open a pull request in Mobius with the change and its test. Once a founder has reviewed and merged it, open a pull request here that puts the merged commit's full name in `mobius.json`. Restart the Herdr app after setup, since it loads a mod's code when it starts. To move to a newer base release, change its version and checksums in `mobius.json`, after reading what changed and merging that release into Mobius.

What has been checked: the mod's tests pass in Mobius, on GitHub too, and each test of ours fails on the base release's unchanged code. Setup's fetch and copy were run against the real repository, over a copy of release 0.17.0's mod. A founder saw these work in Herdr: the Overview's width, History's filter, Overview staying open, and the message column's width at 120% zoom. Not seen in Herdr yet: the Resources window's place at a zoom, the long-command count, and a reply's text following the zoom.

### What Mobius does on the machine

This was checked in the source of release 0.17.0 by searching it for each of these, not by reading all of it. The mod is about 7,000 lines and its helper is far larger.

| | What was found |
| --- | --- |
| Programs | The mod runs its helper, `flockbook-modfeed`, and `osascript` for the file picker. The helper runs `hc` to read a terminal's screen and to send keys and text, and `curl` for the two network uses below |
| Files it reads | Each agent's conversation files: `~/.claude/projects/`, `~/.gemini/antigravity-cli/` and those of other agents it supports |
| Files it writes | Its own, under `~/.config/herdr-app/flockbook/` |
| Typing into terminals | Only on a press or a key: sending a reply, answering a card, stopping a turn |
| Network | A daily check for a newer release, which setup turns off. A phone page, which is off unless you turn it on |
| Claude's settings file | Changed only if you click to turn on the usage rings, with a backup beside it |
| Terminals' labels, Herdr's own files | Not changed |

## Approving from the panel

Approve takes two clicks: the button turns into "Confirm" first. On the second click the panel posts `/approve` as a comment on that issue or pull request, with the `gh` sign-in of whoever is at the machine. So the approval is a founder's own comment, and [the lead's tool](../lead/README.md) acts on it exactly as if it had been typed in GitHub.

- If `gh` isn't signed in, or the comment is refused, the card says why and nothing is approved.
- Reject and Keep work the same way, with two clicks each. On a GitHub issue they post `/reject` or `/keep`. On a capture or card in Linear they leave a file for the lead's tool, which cancels it or takes the proposal off with Product Agent's key.
- Approving a pull request doesn't merge it. A founder merges by hand for now, and an approved pull request stays in the inbox, with a button that opens it in GitHub, until it is merged.

## Where the panel's facts come from

- **`state.json`** in the lead's state folder, `~/.agent-hq`. The lead's tool rewrites it when something changes, and every half minute. The panel reads it every two seconds while the window shows, and redraws only when it has changed.
- **Herdr's own list of agents**, for each role's live state. That is quicker than the file, so a role that stops on a question shows at once.

The panel reads no web address. If the file is more than 90 seconds old, the dot by "Lead" turns red and the line says the lead is not running. Every other dot is an agent's state in Herdr's own colours: working, needs you, done or idle.

## Installing it

[`tools/setup`](../setup) does it, in this order:

1. Installs Mobius: its base release, after a question that says what it is and what it does, then Mobius's own mod.
2. Copies the company panel, `mods/agent-hq/`, into the Herdr app's folder, `~/.config/herdr-app/`, and asks the app to check it.
3. Writes the company's layout, `layouts/agent-hq.json`, from the base release's layout as installed, with [the company column](layouts/company-column.json) added. That layout is left as its installer wrote it.
4. Gives the company's layout the same keys Mobius's has.
5. Offers once to show the layout.

If Mobius isn't installed, or the panel doesn't pass the app's check, setup says so and leaves the layout in the app as it was. Running setup again after a pull brings everything up to date.

| To | Do |
| --- | --- |
| Switch between this layout and your own | Ctrl-Shift-L in Herdr |
| Show it from a terminal | `herdr-app do layout.switch '{"name":"agent-hq"}'` |
| See Mobius's layout without the company panel | `herdr-app do layout.switch '{"name":"flockbook"}'` |
| Check the panel by hand | `herdr-app check ~/.config/herdr-app/mods/agent-hq` |
| Get back to Herdr's stock window, whatever happened | Ctrl-Alt-Shift-Escape |
| Remove Mobius | `~/.config/herdr-app/flockbook/bin/flockbook-modfeed uninstall --home ~/.config/herdr-app` |
| Remove the panel and the layout | Delete `~/.config/herdr-app/mods/agent-hq` and `~/.config/herdr-app/layouts/agent-hq.json` |

## What the panel may do

The panel runs three programs on this machine: `open`, to show an issue in the browser, `touch`, to ask the lead to look again, and `gh`, to post a founder's `/approve`, `/reject` or `/keep`. `touch` also leaves a founder's decision on a Linear item in `decisions/`. It reads one file, `state.json`. It reaches no network address itself.

It doesn't label or rename a terminal, a tab or a space, start or stop a program, send anything to a terminal, or touch Herdr's settings or Claude's.
