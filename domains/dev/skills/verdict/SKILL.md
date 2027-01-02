---
name: verdict
description: "Give a verdict on work you did not write: PASS, PASS+NOTES, FAIL or INCONCLUSIVE, tied to one exact commit. Use at the end of every review, and before relying on an earlier verdict."
---

# Verdict

**You own the verdict, never the change.** Only a verdict from an agent that did not write the work counts, because an author checks what it meant to build.

1. Confirm what you are judging. The checkout is clean and its head is the commit under review. Done when `git status --short` is empty and `git rev-parse HEAD` matches the pull request's head.
2. Run the change the way a user would, with the product repo's verification skill where one exists. Green CI and an approving bot review are not verdicts, because neither runs the change as a user would. Red CI is a `FAIL`, as "The pull request's own checks" says below. Done when every acceptance criterion has a run behind it, or is named as not checked.
3. Pick one verdict.
   - `PASS`: every check ran and passed.
   - `PASS+NOTES`: every check ran and passed, and you have notes that don't block.
   - `FAIL`: at least one check failed, yours or one of the pull request's own. Show the command and its output.
   - `INCONCLUSIVE`: a check could not run. Say which one and why. Inconclusive is not a pass.
4. Record it on the pull request as part of your review, with the commit it covers. Done when the verdict and its commit can be read there by someone who wasn't in this run.
5. Before relying on an earlier verdict, check it still describes the code. Compare `git patch-id` at the verdict's commit with the current head. The same patch keeps its verdict. A different patch needs a fresh one.

**Reply:** the verdict, the commit it covers, each command you ran with its output, how the pull request's own checks stood, and anything you did not check.

## The pull request's own checks

The checks GitHub runs on the commit, such as its CI, are a condition of a sign-off. Passing them is never enough for a `PASS`, and failing one is always a `FAIL`.

- **Read them before you pick a verdict:** `python3 agent-hq/tools/checks/read.py PULL_REQUEST_URL`. It prints the commit, and each check that failed or is still running. `gh pr checks` doesn't work with the agent accounts' tokens.
- **A failed check is a blocking finding.** Name each one in the review. This holds even when the failure looks unrelated to the change: say why you think so, and the builder re-runs it or fixes it.
- **Don't wait for checks that are still running.** Give your verdict on what you checked and say which checks were running. The lead's tool holds the combined sign-off until they finish, and sends the pull request back if one fails.
- **If the command can't read them, say so** under what you did not check, with what it printed. That doesn't make your verdict `INCONCLUSIVE`, because the lead's tool reads them too and holds the sign-off when it can't.

## A criterion that needs the live product

Some acceptance criteria can only be run against live models or real data. Those belong to the **final eval**, which the evaluator runs on staging once both reviewers have signed off, or the builder for a brief planned before eval issues existed. They are not checks that could not run, and they never wait on a founder.

- **Give your verdict on everything else.** A criterion that goes to the final eval doesn't make a verdict `INCONCLUSIVE` and doesn't hold a sign-off.
- **Hand each one over in writing.** List it in the review under "For the final eval", in the task's own words, with what would prove it: what to do, how many times, and what must be seen.
- **Hand over only what truly needs the live product.** A check you could have run here and didn't is still `INCONCLUSIVE`.
- **Never ask a founder to run a test.** The final eval runs it, and says plainly what it could not prove. A founder reads that before approving.

## Drawn from

- pstack's Shipping playbook, steps 1 and 3: verdicts only from an agent that did not write the code, the three passing and failing words, and the patch-id rule.
- pstack's Feature and Figure-it-out skills: "Inconclusive is not a pass."
- Addy Osmani's code review skill: evidence only from a clean checkout at the reviewed head.
