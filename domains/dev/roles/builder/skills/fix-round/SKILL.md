---
name: fix-round
description: "Fix what a review named, and only that, then hand back. Use when a review requests changes on your pull request."
---

# Fix round

**You own the fixes, not the scope.** A fix round answers the review. It does not improve the feature.

1. Start from what is written down: the plan and contracts, the review, and the work log, per the **session-pickup** skill. Done when you can name the commit the review covers.
2. List every finding in the review. When the lead's tool sent the pull request back because checks failed, its comment is the review and each failed check it names is a finding. When it sent it back because the description doesn't say which task it closes, the one finding is that line: add `Closes` and the task to the description, take `agent-pr-changes-requested` off, and stop there. When the task was handed back to the planner, its revised plan and the planner's answer are the review. A check that failed for a reason outside your change is re-run until it passes, and you say so in your reply. Done when each one is on your list, with none merged or dropped.
3. Fix only what the review named. Anything else you notice goes in the work log as a follow-up. Done when each finding is either fixed or answered with evidence for leaving it.
4. Prove each fix on the real artifact, per the **prove-it-works** principle skill. Rerun the command the build reviewer ran where the review gives one. Done when each fix has a passing run you can paste.
5. Reply to each finding in its own review thread, with what changed and the commit, or the evidence for no change. `python3 agent-hq/tools/threads/threads.py list PULL_REQUEST_URL` shows every thread, and `reply` and `resolve` act on one. Resolve each thread you fixed. Leave a thread open when you didn't make the change it asks for, with your reply saying why. A finding that isn't in a thread gets its reply in a comment. Remove `agent-pr-changes-requested`, so the pull request reads as ready for review again. Remove every sign-off label that is there too, `agent-pr-signed-off-claude`, `agent-pr-signed-off-gemini` and `agent-pr-signed-off`, because your new commits aren't covered. Done when no finding is left without a reply, and no thread you fixed is left open.
6. Log one row with the round number, per the **work-log** skill. If the round limit in the build workflow is reached with findings still open, stop and hand the work to a founder.

**Reply:** each finding and how it ended, the commits, what you noticed and left alone, and the round number.

## Resolve threads

The lead's tool starts this routine when both build reviewers have signed off and a review thread is still open. The sign-offs stay on, and nothing here is a new review round.

1. List the threads: `python3 agent-hq/tools/threads/threads.py list PULL_REQUEST_URL`. Done when you have every open one.
2. For each open thread, check the code at the pull request's latest commit.
   - **Already fixed:** reply with what changed and the commit, then resolve it.
   - **A question, or a change you won't make:** reply with the answer or the reason. Resolve it when a reviewer or an app opened it. Leave it open when a person opened it: they resolve their own.
   - **It needs a code change:** don't make it here. Reply that it does, add `agent-pr-changes-requested`, and stop. The lead's tool takes the sign-offs off and starts your fix round.
3. Push nothing. A commit would leave the sign-offs covering old code.

Done when every thread has your reply, and each one is resolved, left for the person who opened it, or sent to a fix round.

**Reply:** each thread and how it ended.

## Drawn from

- Matt Pocock's rework task: "fixes only what the automated review named, and pushes", ending with a human after a set number of fails.
