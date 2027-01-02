# The evidence tools

What the builder and the build reviewer use to show a change working: a browser to open the app in, and a place to keep the pictures so they show inside the pull request.

Both tools are tested against stand-ins, and the browser one has taken a real picture. The evidence repo exists, and a founder has confirmed that a picture kept there shows inline in a comment on another repo. `post.py` has not yet stored a picture with a real token: the one picture there was pushed by hand.

| File | What it is |
| --- | --- |
| `browser.py` | Runs a Playwright script with the browser this machine keeps for the roles |
| `post.py` | Stores pictures for a pull request and prints the lines that show them |
| `animate.py` | Turns a recording into an animated picture that plays inline |
| `evidence.json` | The evidence repo, the kinds of picture allowed, and the size limit |

## Taking pictures

`tools/setup` installs Playwright with its own Chromium under the state folder, in `browser/`. A role writes an ordinary Playwright script and runs it:

```bash
python3 agent-hq/tools/evidence/browser.py shots.js
```

```js
const { chromium } = require("playwright");
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
  await page.goto("http://localhost:5173/preview");
  await page.screenshot({ path: "empty-state.png", fullPage: true });
  await browser.close();
})();
```

`browser.py --check` says whether the browser opens.

Playwright needs Node.js 20 or newer. When the machine's own `node` is older, the tool uses a newer one from where nvm, fnm, Volta, asdf or Homebrew keep theirs, for the browser only. When there is none, `tools/setup` offers to install Node.js 22 with Homebrew beside the machine's own, without replacing it.

## Putting them in the pull request

GitHub gives a program no way to attach a picture to a pull request. So pictures are kept in the evidence repo, and the pull request links to them.

```bash
python3 agent-hq/tools/evidence/post.py --pr https://github.com/your-org/product-web/pull/88 \
  --by builder --commit 4894bc0 empty-state.png open-menu.png
```

It prints one Markdown line for each picture. Pasted into the pull request's description or a review, each shows inline to anyone who can see the evidence repo.

- **Where a picture is kept:** `<repo>/pr-<number>/<who>/<commit>/<name>`. A name that is taken gets a number.
- **A recording is not stored.** GitHub plays a video inline only when a person uploads it in the browser, and removes a video tag from a comment a program writes. A founder confirmed that a stored MP4 or WebM can only be downloaded. So `animate.py RECORDING` turns the recording into an animated picture, which plays inline, and that is what gets stored. After a few final evals a founder found it enough, so `post.py` refuses a recording and `animate.py` no longer makes an MP4. It needs ffmpeg, which `tools/setup` installs, and makes the picture smaller until it fits the 8 MB limit. [The final eval](../../domains/dev/roles/evaluator/skills/final-eval/SKILL.md) records with Playwright's `recordVideo`.
- **What is allowed:** `.png`, `.jpg`, `.jpeg`, `.gif` and `.webp`, up to 8 MB each.
- **Who can store one:** the builder, the build reviewer and the evaluator.
- **Only the addresses.** `--addresses` prints each stored picture's address alone, one a line, in place of the Markdown line. [`tools/eval/record.py`](../eval/record.py) stores an eval's pictures the same way, under `<repo>/eval-<number>/evaluator/run-<n>/<case>/`, and places them under their case.
- **The tokens.** Each account stores pictures with its one token, which needs Contents read and write and has to include the evidence repo. The account also needs write access to that repo. `tools/setup` checks both accounts, prints what GitHub answered, and says what to change. Three things have to hold for each account: it has write access to the evidence repo, its token lists that repo under Repository access, and its token's Contents permission is Read and write. Where the organisation approves tokens, a changed token also waits for an owner's approval. A token's permissions cover every repo in it, so this lets the build reviewer's account write files in the product repos too. [The lead's tool](../lead/README.md) says what limits that today and what would limit it better.

## Why a repo of its own

- **Pictures stay out of the code's history.** Committing them to the pull request's branch would keep them in the product repo for good.
- **A reviewer's pictures never go near the code.** The build reviewer has no reason to push to a product repo, and its job file tells it not to.
