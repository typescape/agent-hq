---
name: final-eval
description: "Exercise signed-off pull requests on the real product and record them working. Use for the evaluator's Evaluate on a locked eval issue, and for the builder's Final eval on a pull request whose task no eval issue names."
---

# Final eval

**You prove it to a founder, not to yourself.** Tests and reviews have passed. The final eval shows the change doing its job in the real product, in a recording a founder can watch before approving.

It runs once both build reviewers have signed off the pull request's current commit. It is also where every acceptance criterion that needs live models or real data gets run: the reviewers hand those over and don't wait for them.

It ends with one of three outcomes on the pull request: passed, failed or not proven. It never waits on a founder.

There are two flows, and steps 1 to 11 are the same in both:

- **With an eval issue.** The evaluator runs it. The eval issue under the brief names the group and holds the cases, each with its pass criteria, and the regression checks. The results go on the eval issue, case by case, in steps 12 and 13.
- **Without one, the old flow.** The builder runs it, on a pull request whose task no eval issue names, such as the work of a brief planned before eval issues existed. The result goes on each pull request, as steps 12 and 13 say under "The old flow". That flow is removed once no open brief uses it.

## What a pass means

A pass says the whole experience is right, not only the one thing the issue describes. A change can do the right thing while a line on the same page tells the person a wrong number. The recording shows that line, and an eval that doesn't read it passes a wrong result.

Four things must hold. They are the least an eval checks, not all it may check.

1. **The outcome is achieved.** The change does what the issue and the task ask.
2. **The experience around it is complete and correct.** Everything a person goes through to get that outcome works, and so does everything the product shows them because of it.
3. **Everything the product tells the person matches what it did.** Every number, time, length, count, name and summary on screen is true, and no two of them disagree.
4. **Nothing in the tested experience got worse.** What worked there before the change still works.

## What it covers

| The change | Final eval |
| --- | --- |
| Something a person can see or do in the product | Run it |
| An acceptance criterion that needs live models or real data, whether or not anything shows on screen | Run it |
| Code with no staging to run on before it merges | Skip it, and say what stops it |
| Nothing a person can see or do, and no criterion that needs the live product: a refactor, tooling, docs | Skip it. The pull request's own evidence stands |

A skip is an answer, not a shortcut. Say which row applies and why, so a founder knows what was not proven.

## Staging

Staging is where a pull request's code meets real data, in the company's own test account on the product.

- **Each repo that has a staging has a `staging` branch.** Pushing to it deploys that repo's staging. The repo's runbooks or its verification skill say where that staging is served and how to tell which commit is live.
- **There is one staging, shared by everyone.** The lead starts one final eval at a time, in the order they became ready. Yours holds staging from the moment your run starts until it ends.
- **`staging` is throwaway.** It is rebuilt from the mainline every time. Never open a pull request from it or merge it anywhere.

## Steps

1. **Say what will be shown.** Read the brief, the task and the pull request. Write one or two sentences a founder could check against a recording. For a feature: what a person can now do. For a fix: what went wrong before, and what happens now in its place. Done when someone who hasn't read the code could tell from those sentences whether a recording shows it.
   Then write the experience out as a person meets it: what they do before, the action itself, and each thing the product shows in answer. That means every reply, heading line, count, length, time, label, list row and change on the page. This is the list you check in steps 8 and 9. Done when the list covers the whole way through, and not only the moment that proves the change.
   Then list every acceptance criterion that needs the live product: the eval issue's cases and regression checks, or in the old flow the ones the task puts under "For the final eval", and the ones the pull request and each review list under "For the final eval". Done when every one of them is on your list, in the words it was written in, with none merged or dropped. A criterion a pull request or a review hands over that no case covers is still run. Report it under the case nearest to it, or in the summary.
2. **Decide whether it applies**, from the table above. If it doesn't, go to step 12 with a skip.
3. **Find everything that goes on staging.** With an eval issue, its group is the tasks it names: `python3 agent-hq/tools/eval/show.py EVAL_URL` prints each with its open pull request. In the old flow, read the section headed "Final eval order" in the body of the task this pull request closes: `python3 agent-hq/tools/task/order.py TASK_URL --show`. Its group is this task and every task it is evaluated together with, including a task of the brief whose own section names this one. If the task's brief has no such section on any task, list every open pull request of this piece of work instead. Either way, list the open pull request of each task in the group, in every repo. The lead holds the eval until each of them is signed off and every task the group merges after has merged, so that a change in one repo and the change in another repo it depends on are exercised as one. Done when you have the list, and each one carries both sign-offs at its current commit. Never stage one that doesn't: staged code runs with real access.
   - **The group is evaluated once, together.** Every pull request on the list goes on staging at the same time, and one run covers them all. Step 12 posts the result, and step 13 labels each. The group has one outcome: a group that failed passes nothing.
   - **A pull request in the group with no staging** isn't staged. It gets the same comment, with the skip and its reason, and `agent-pr-eval-skipped`.
4. **Put them on staging.**
   - **Start clean.** If an earlier eval left something staged, put staging back first, as step 11 says.
   - **For each repo in the group**, rebuild its `staging` branch from the mainline and the pull requests, and push it. This also creates `staging` if the repo doesn't have it yet.
     ```bash
     git fetch origin main
     git checkout -B staging origin/main
     git merge --no-edit origin/BRANCH        # once for each pull request
     git push --force origin staging
     ```
     A repo whose runbook gives its own way to stage pull requests uses that way instead.
   - **Confirm each staging runs the commit you pushed.** Wait until it serves that build. If it still serves another commit after a few minutes, or can't be read at all, stop and skip.
   - The repo's own runbooks and verification skill say how to tell which commit is live. If nothing does, find a way. The builder writes it down with the **create-verification-skill** skill: in the old flow do it yourself, and with an eval issue say in the summary of step 12 what you did, so the builder can.
   - If a push is refused, or a repo's staging isn't set up, stop and skip. Say exactly what was missing or refused. Don't look for another way to deploy.
   Done when you can name the commit running on each staging.
5. **Choose the data and set up the conditions.** Use the account or data the brief or task names. Otherwise choose data in the company's test account that fits.
   - **A fix:** reproduce the failure first, on the code that is live today, and record it. Then go through the same steps on the staged code. A fix whose failure you couldn't reproduce is not proven: record what you tried and say so.
   - **A feature:** create what the feature needs in order to be used, then use it the way a person would, start to finish.
   - **Keep how the data stood before you touched it**, in a file such as `before.json`, read the way the repo's verification skill says. Step 8 measures what the product did against it.
6. **Record it.** Sign in as the test account the repo's verification skill names, without printing its login, then drive the browser with recording on. `EVAL_URL` is the staged page to start from:
   ```bash
   EVAL_URL=ORIGIN python3 agent-hq/tools/evidence/browser.py record.js out
   python3 agent-hq/tools/evidence/animate.py out/final-eval.webm
   ```
   ```js
   const fs = require("fs");
   const path = require("path");
   const { chromium } = require("playwright");
   (async () => {
     const out = process.argv[2];
     const browserUrl = process.env.EVAL_URL;
     const browser = await chromium.launch();
     const context = await browser.newContext({ viewport: { width: 1280, height: 800 }, recordVideo: { dir: out, size: { width: 1280, height: 800 } } });
     const page = await context.newPage();
     await page.goto(browserUrl, { waitUntil: "networkidle" });
     // The steps a person would take. Take a picture at each moment that matters,
     // and keep what the page says there, word for word, for step 8:
     await page.screenshot({ path: path.join(out, "01-what-this-shows.png") });
     fs.writeFileSync(path.join(out, "01-what-the-page-says.txt"), await page.locator("body").innerText());
     const video = page.video();
     await context.close();
     fs.renameSync(await video.path(), path.join(out, "final-eval.webm"));
     await browser.close();
   })();
   ```
   `animate.py` makes `final-eval.gif`, which plays inline in the pull request. It is what a founder watches, and the only form of the recording that is kept: GitHub plays no stored video. Move at a pace a person can follow, and pause on the moment that proves it. Keep each recording under a minute so its picture stays sharp, and make several short ones, one for each part, when there is more to show. A fix gets two: the failure, then the fix. Done when each recording plays and each picture shows what its name says.
7. **Run the live criteria.** Each one on your list gets a run on the staged code, as many times as it says. "Three out of three" means three runs, each one kept.
   - **Go through the product where a person would meet it.** A reply in the chat is proven by sending the message in the staging site and reading what comes back, with the recording on.
   - **Where the task names a command,** run it if this machine can reach what it needs. If it can't, prove the same thing through the staged product, and say that you did and how the two differ.
   - **Keep what proves it:** what you ran, where, the commit, and what came back, word for word where the criterion is about wording.
   - **One you can't run at all is not proven.** Don't wait for anyone and don't drop it. Finish the rest and report it in step 12.
   Done when every criterion on your list is marked proven, failed or not proven, each with its evidence or its reason.
8. **Check everything the product told the person.** Read the data again the same way, into `after.json`, and work out from the two what the product did: what was added, changed or removed, by how much, and where.
   - Go through what the page said at each step, from the text you kept and the recording. Write down every statement the product made: each reply, each heading line above a reply, each count, length, time, label and list row that this action changed.
   - Beside each one write what happened, from the data. Mark it right, wrong, or couldn't be checked.
   - Two statements that disagree are wrong, even before you know which one is true. "0 items" above a list that shows two is one finding.
   - A statement can be true and still mislead, such as a length rounded to nothing. Mark it wrong and say why.
   Done when every statement on the list from step 1 has a mark, and each wrong one has what the product said beside what it did.
9. **Check the experience around it.** Go once through the rest of what a person does in that part of the product, on the staged code: the steps before the action, and what they would do next, such as open the list it appears in, undo it and do it again.
   - Compare each with how the mainline behaves. For a fix, your recording of the failure shows it. For a feature, look at the mainline where the two can be compared.
   - Keep to the experience you are testing. This is not a tour of the product.
   - Something that is wrong on the mainline in the same way is not this change's doing. Note it for step 12, under "Wrong before this change too".
   Done when each step is marked as working as before, better, or worse, and anything worse has a picture.
10. **Judge it as a stranger would.** Watch every recording to its end, and read your pictures and the text you kept, as someone who knows nothing of the code. Check the four things under "What a pass means", one at a time.
    - The recording itself shows the sentences from step 1, and every live criterion is proven, on the staged commit.
    - No statement from step 8 is wrong.
    - Nothing from step 9 got worse.
    - What you know happened off screen doesn't count. What the recording shows wrong counts even if no criterion asked about it.
    It passes only if all of these hold.
11. **Put staging back.** This is what lets the next eval start, so do it whether the eval passed, failed or broke off.
    - **Each repo you staged:** `git fetch origin main && git push --force origin origin/main:staging`, or the way its runbook gives.
    Done when every staging you touched runs its mainline again.
12. **Post the result.**

    **With an eval issue.** Record each case and each regression check, under its id, in one run folder. Your session keeps its folder from run to run, so give each run a folder of its own, named for the eval issue and the run, and give the same `--run` to every command of that run. Each call stores its pictures in the evidence repo and keeps the result, and nothing is posted yet:
    ```bash
    python3 agent-hq/tools/eval/record.py EVAL_URL --run eval-1301-run-2 --case C1 --result passed --note "What the recording shows, in a line or two." \
      --evidence out/c1.gif --before out/c1-mainline.png --after out/c1-staged.png \
      --right "Renamed to Q3 plan" --wrong "Length 0:00, where the session runs 1:58"
    ```
    - **The result** is `passed`, `failed` or `not-proven`, from step 10 for that case alone.
    - **The evidence** is the animated picture of its recording and the stills that prove it. A case whose "Before and after" says yes needs `--before`, the mainline, and `--after`, the staged change. Without both it is not proven.
    - **What the product told the person**, from step 8, goes in word for word with `--right` or `--wrong`, in the order the person met it.
    - **The note** says what was seen, what you changed in the data, and, for a failure, what went wrong. Something the mainline gets wrong in the same way, from steps 8 and 9, goes in the note of the case it touches, marked "Wrong before this change too", with what a person sees and how to see it.
    Then post the run. The tool works out the verdict from the cases, refuses while one has no result, and posts one comment on the eval issue with every case under its id, in the eval's order. It moves the eval's verdict line to that comment, adds a line to its run history, and comments once on each pull request with a link:
    ```bash
    python3 agent-hq/tools/eval/verdict.py EVAL_URL --run eval-1301-run-2 --tested PULL_REQUEST_URL=COMMIT [--tested ...] \
      [--at-fault PULL_REQUEST_URL] [--no-staging PULL_REQUEST_URL=REASON] --summary "What was not shown or not proven, and the risk."
    ```
    The summary is what a founder reads first, so say there what was not shown or not proven, and why. The run number is one more than the lines in the eval's run history. `verdict.py` refuses a folder whose run it has already posted, so a folder from an earlier run can't be posted twice. A pull request a founder has approved keeps its labels, and its comment says so.

    **The old flow.** Store the animated pictures and the still ones, then post one comment on each pull request you staged:
    ```bash
    python3 agent-hq/tools/evidence/post.py --pr PULL_REQUEST_URL --by builder --commit COMMIT out/final-eval.gif out/01-what-this-shows.png
    ```
    The comment is headed "Final eval" and says, in this order:
    - **Passed**, **Failed** or **Not proven**, and the commit of each pull request staged.
    - What was to be shown, from step 1.
    - The data you used, and the steps taken, numbered, as a person would do them.
    - The animated picture of each recording, with what it shows.
    - What you changed in the data.
    - Each live criterion, in the task's words, marked proven, failed or not proven, with its evidence.
    - **What the product told the person**, as a table: what it said, word for word, what it did, and right or wrong. Every statement from step 8 is in it, the right ones too, so a founder can see that each was read.
    - **The experience around it**: each step from step 9, marked as before, better or worse.
    - **Wrong before this change too**: anything from steps 8 and 9 that the mainline gets wrong in the same way. Say what a person sees and how to see it, so a founder can decide whether it becomes work.
    - What was not shown or not proven, and why. This is the part a founder reads before approving, so say what the risk is.
13. **Label each pull request on the list from step 3.** The eval tested them together, so the outcome is the group's. With an eval issue, `verdict.py` in step 12 sets these labels, as the rest of this step says. In the old flow, set them yourself.
    - Passed: add `agent-pr-eval-passed` to each.
    - Not proven: add `agent-pr-eval-skipped` to each. This covers an eval that didn't apply, one that couldn't run, and one that ran but left a live criterion unproven. The comment says which.
    - A pull request with no staging gets `agent-pr-eval-skipped` with its reason when the group passed or wasn't proven.
    - Failed, because the recording shows it wrong, a live criterion failed, the product told the person something untrue, or something in the experience got worse:
      - Add `agent-pr-changes-requested` to each pull request whose code is at fault. The fix follows as any other fix round, and the reviewers look again.
      - Give every other pull request of the group no result label. If one carries `agent-pr-eval-passed` or `agent-pr-eval-skipped` from an earlier eval, take it off. It keeps its sign-offs. Its comment says the group failed, which pull request is being fixed, and that its own eval runs again with the group.
      - The lead holds the final eval of the others until the one at fault is signed off again, so the whole group is evaluated together once more. Never leave a pass on a pull request whose partner failed: a founder could approve it on an eval that tested the pair.
    - Something the mainline gets wrong in the same way doesn't fail the eval. It is reported, and the labels follow the rest.

## Rules

- **The login is real, and the test account is the company's test ground.** Change only what the eval needs in the data you chose. Don't delete data you didn't create.
- **Keep the login out of sight.** Never print a token or put one in a comment, and delete any file that held one when you are done.
- **Always put staging back**, pass or fail. The next eval starts when your run ends, and it trusts staging to be clean.
- **Don't call it passed on anything but the evidence.** If the recording doesn't show it, or a live criterion has no run behind it, it failed or it wasn't proven. Say which.
- **Read your own evidence before you post it.** A founder watches the recording. A wrong line in a recording you called passed is the worst result an eval can have.
- **Never wait on a founder.** An eval always ends with a label. What couldn't be proven goes in the comment, where a founder reads it at approval.
- **Nothing here merges or approves.** A founder does both.
