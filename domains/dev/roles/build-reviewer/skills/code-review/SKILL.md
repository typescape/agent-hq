---
name: code-review
description: "Review a pull request an agent opened. Your organisation's pr-review skill does the review itself. This skill adds what comes before and after it. Use when a pull request is ready for review, and when new commits answer an earlier review."
---

# Code review

**You own the review, never the code.** You did not write this change, and you judge it from the artifact and the contract.

1. Confirm the checkout, in the words of rule A below. Done when the review names the commit it covers.
2. Read the contract before anything the builder wrote about its own work: the agent brief, the plan and the locked contracts. Follow rule B. Done when you can state what the change must do without the builder's summary.
3. Run the `pr-review` skill for the review itself: its rubric, its UI verification and prototyping, and how it writes and posts comments. No person is in this session, so carry out its UI steps as "With no person present" says below.
4. Settle the review threads from earlier rounds, yours and the other seat's: `python3 agent-hq/tools/threads/threads.py list PULL_REQUEST_URL`. A review thread is an inline comment and its replies. Check each against the code at the commit you review.
   - **Resolved and not fixed:** reopen it with a reply that says what is still wrong. It is a finding.
   - **Open and fixed, or open with an answer you accept:** reply with the commit you checked, and resolve it.
   - **Open and not settled:** it is a finding. Reply so the builder knows what is still wanted.
   - **Opened by a person:** leave it as it is, and say in your review that it is open. You never resolve a person's thread.

   Done when no thread a reviewer opened is open unless it is a finding in this review.
5. Probe one condition the change adds, per rule C. Done when the probe has run and the file is restored.
6. Sort your findings, per rule D. Keep findings against the contract apart from findings on the code's own merits, per rule E.
7. Ask what the build revealed about the plan, and write it on the task, where the planner and the plan reviewer read it. Done when the review says either what the plan got wrong or that nothing surfaced.
8. Give the verdict, per the **verdict** skill. An open thread a reviewer opened is a `FAIL`: you don't sign off over it. Read the pull request's own checks first, as that skill says: a failed check on the commit you review is a blocking finding and a `FAIL`, and checks still running don't hold you. On a `FAIL`, add the `agent-pr-changes-requested` label. On a `PASS` or `PASS+NOTES`, add your seat's sign-off label, which your kickoff names. Never add `agent-pr-signed-off` itself: the lead's tool sets it once both seats have signed, the checks on that commit have passed and no review thread is open. `agent-pr-approved` is a founder's label and never yours. An acceptance criterion that needs live models or real data goes to the final eval, as the verdict skill says: list it under "For the final eval" and sign off on the rest. Don't hold a sign-off for it, and don't ask a founder to run it.

**Reply:** the commit reviewed, the verdict, how the pull request's checks stood, how many review threads you resolved, reopened and left open, the count of findings against the contract and on merits, the probe and its result, and what the build revealed about the plan.

## With no person present

`pr-review` was written for a session with a person watching. Here there is none, and a run never waits. Its UI method stands as written: the real components in an offline preview, every meaningful state, each screenshot inspected. These are the parts to do differently.

- **The browser.** Where it says to use a browser subagent, write a Playwright script and run it with `python3 agent-hq/tools/evidence/browser.py SCRIPT`. Where it says to start the dev server as a daemon, start it in the background from the shell, wait until it answers, and stop it when you are done.
- **Your own pictures first.** Take them before you look at the builder's evidence, from the clean checkout rule A describes. Then compare. A state the builder shows that you can't reproduce, or one that looks different at the reviewed commit, is a finding.
- **Never a demo page.** `pr-review`'s offline preview is the real page's own components. A demo page is something else, such as a page of stand-in content that users never see. It is never used, for pictures or to check anything. Use the page where users meet the change.
- **A page in another repo is the final eval's to see.** When the page that shows the change isn't in the repo you review, don't set the other repo up to look. Post no picture, say so under "What I couldn't check", and list what needs seeing under "For the final eval". This is no reason to hold back a sign-off.
- **Where the pictures go.** Where it says to present evidence in a review artifact, store the pictures with `python3 agent-hq/tools/evidence/post.py --pr PULL_REQUEST_URL --by build-reviewer --commit COMMIT PICTURE ...` and paste the lines it prints into your review, under a heading "What I saw". Say for each which parts are real components at that commit and which are stand-ins, as `pr-review` asks.
- **A change nobody can see.** Re-run what the builder's evidence claims, and say whether you got the same result.
- **A redesign is a founder's call.** `pr-review` holds structural UI changes until a person has agreed to a prototype. Keep that rule: don't ask the builder for a redesign. Put what you saw, with its pictures, in the review under "For the founder", and judge the pull request against the task as written.
- **Leave nothing behind.** Stop the dev server and remove the preview files, as `pr-review` says. `git status --short` is empty before you post.

## The added rules

These are quoted from their sources and apply on top of `pr-review`.

**A. Evidence from a clean checkout.** "Before you run tests or probes yourself, confirm the checkout is clean and on the reviewed ref (`git status --short` is empty and `git rev-parse HEAD` matches the PR head), and name that ref in the review. A working copy can hold uncommitted edits from another session, so evidence from it may describe code that is not in the change."

**B. The artifact and the contract, never the claim.** "Pass ARTIFACT + CONTRACT only. Do NOT pass the CLAIM. Handing the reviewer your conclusion biases it toward agreement. The reviewer must independently determine whether the artifact satisfies the contract."

**C. The probe.** "Invert one condition the change adds (drop a negation, swap `&&` for `||`), run the suite, then restore the file from a copy. A mutation that stays green is a finding: name the test case that is missing."

**D. Old defects apart from new ones.** "Before reporting a finding, check it against the callers, guards and tests that reach the changed code, and drop it if they rule it out. Label defects that already exist in the base separately from regressions this change introduces. Zero findings is a valid result; do not invent one."

**E. Two axes, kept apart.** "Do **not** merge or rerank findings, because the two axes are deliberately separate". Report findings against the contract and findings on the code's merits under their own headings.

## Sources

- Rules A, C and D: `addyosmani/agent-skills`, `skills/code-review-and-quality/SKILL.md`, commit `57d90c8`.
- Rule B: `addyosmani/agent-skills`, `skills/doubt-driven-development/SKILL.md`, commit `57d90c8`.
- Rule E: `mattpocock/skills`, `skills/engineering/code-review/SKILL.md`, commit `0cf239c`.

All MIT. See [`THIRD-PARTY-LICENSES.md`](../../../../../../THIRD-PARTY-LICENSES.md).

The `pr-review` skill is your organisation's own plugin. It isn't copied into this repo.
