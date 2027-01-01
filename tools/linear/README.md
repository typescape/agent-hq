# The roles' Linear tool

How the product owner and the feature owner work with rough captures in Linear, so that nothing rough is written to GitHub.

Every command but `brief` has been run against the real workspace, on throwaway issues that were deleted afterwards. So has a founder's keep and reject of a proposed capture. `brief` has only been run against stand-ins.

## The flow

| Step | Who | In Linear |
| --- | --- | --- |
| 1 | A founder | Tags a capture, in any team, with `agent-intake` |
| 2 | Product owner | Groups tagged captures, and related ones it finds, into pieces of work. Opens a card for each in the Agents team, labelled `agent-shape`. Each capture is linked to its card, told so in a comment, and loses its tag |
| 3 | Feature owner | Shapes one card into a brief, which `linear.py brief` posts to GitHub. The card and its captures are told where the brief is |
| 4 | GitHub's sync | Makes the brief's own card in the Agents team. The shaping card becomes a duplicate of it, and the captures are linked to it |

A role that finds a capture or a card shouldn't be taken on proposes rejecting it. It gets the label `agent-rejection-proposed` and a comment with the reason, keeps its other labels, and leaves the lists below until a founder decides. A founder rejects or keeps it in the company panel, or in Linear itself: cancelling the issue rejects it, and taking the label off keeps it.

[The lead's tool](../lead/README.md) starts steps 2 and 3. It reads Linear every 30 seconds for tagged captures and cards waiting to be shaped.

## The commands

| Command | What it does |
| --- | --- |
| `linear.py captures` | Lists the open issues tagged `agent-intake` |
| `linear.py cards` | Lists the cards waiting to be shaped |
| `linear.py show ID` | One issue in full: its text, comments, labels and related issues |
| `linear.py search TEXT` | Issues whose text matches, to find captures that belong together |
| `linear.py card --title T --body FILE --captures ID,ID` | Opens a card, links its captures, comments on each and takes their tag off |
| `linear.py reject ID --why TEXT` | Proposes that a capture or a card isn't taken on: comments with the reason and adds `agent-rejection-proposed`. A founder decides |
| `linear.py brief CARD --repo OWNER/REPO --title T --body FILE` | Posts the card's brief as a GitHub issue with a "Captures" section, records it on the card and its captures, labels the issue `agent-brief`, then folds the card into the brief's own card |
| `linear.py labels` | Creates the three labels if the workspace lacks them |

`intake.json` names the team, the tag, the card's label and the label of a proposed rejection.

## The key

The commands use `LINEAR_API_KEY`. The product owner and the feature owner are given Product Agent's key, which `tools/setup` asks for and keeps in `hq-agent.env`. It has to be able to read every team founders capture in, and to create and update issues and comments. No other role is given a Linear key.

## Not done yet

- **Closing a capture when its brief ships.** A capture stays open and linked. Nothing closes it.

