# Incident

How an alert, a failed run or a surprising result becomes a fix.

| Step | Who | What happens |
| --- | --- | --- |
| 1 | A founder, today | Hands the alert, the failed run or the surprising result to on-call. |
| 2 | On-call | Reads the logs and the run and works out the cause. |
| 3 | On-call | Files a GitHub issue with the diagnosis and the evidence. |
| 4 | Feature owner | Writes a short brief for it. |
| 5 | Product owner | Places it in the bug lane and proposes clearing it. |
| 6 | Founder | Confirms the clearing. |
| 7 | Dev | Fixes it through [the build workflow](build.md). |

## Surprising results

When nothing failed but the outcome isn't what was expected, on-call needs the expected behaviour to compare against. It reads that from the brief or the plan. If it isn't written down, a founder says what they expected, and the feature owner records it in the brief so the question doesn't come up again.

## Side handoffs

- **Production needs a change now.** On-call hands it to DevOps. On-call never changes production itself.

## Still to work out

Step 1 is a founder pasting an alert from Slack. Starting on-call from the alert itself needs a trigger.
