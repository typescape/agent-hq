# Principles

Short named rules. Each one says when it applies. A founder can steer a run by naming one.

Two rules for using them, in pstack's words:

- "Read the leaf skill in full for any principle you apply."
- "In your reply, name each principle that shaped a decision and the specific choice it changed. Cite only principles whose leaf SKILL.md you read this session."

A principle named with no decision behind it was cited, not applied.

## For every role

| Principle | When it applies |
| --- | --- |
| [Prove It Works](principle-prove-it-works/SKILL.md) | After a task, before declaring done. Verify against the real artifact, not a proxy or "it compiles". |
| [Sequence Work into Verifiable Units](principle-sequence-verifiable-units/SKILL.md) | Multi-step work (sweeps, migrations, runs of similar edits) and how you stack commits and PRs. Break work into small units that each end in a check, verify each before the next, and order delivery so the sequence proves itself. |
| [Fix Root Causes](principle-fix-root-causes/SKILL.md) | Debugging. Trace each symptom back to the first place the system went wrong and fix it there. A guard is a fix only when the state it handles is legitimate. |
| [Attack the Premise](principle-attack-the-premise/SKILL.md) | Two or more fixes that share one premise have failed the same gate. Write the premise down and test it directly before you write another fix that assumes it. |
| [Explain the Number](principle-explain-the-number/SKILL.md) | Apply before you measure, and before you trust, report, or act on a number you measured (a speedup, a regression, a throughput, a latency, or an eval result). Find what limits it, and rule out that it measured something other than the work you think. |
| [Build the Lever](principle-build-the-lever/SKILL.md) | Any non-trivial work. Build the tool that does or proves it (codemod, script, generator), not by hand. The tool is the artifact a reviewer reruns. |
| [Encode Lessons in Structure](principle-encode-lessons-in-structure/SKILL.md) | You catch yourself writing the same instruction a second time. Encode it as a lint, metadata flag, runtime check, or script instead of more text. |
| [Guard the Context Window](principle-guard-the-context-window/SKILL.md) | Context fills up: large outputs, long files, repeated reads, fan-out planning. Route bulk to subagents, keep summaries in the main thread. |

## For dev work

Dev's skills refer to these by name.

| Principle | When it applies |
| --- | --- |
| [Laziness Protocol](principle-laziness-protocol/SKILL.md) | Refactoring, sizing a diff, or tempted to add abstractions, layers, or signal threading. Bias to deletion and the smallest change that solves the problem. |
| [Redesign from First Principles](principle-redesign-from-first-principles/SKILL.md) | Integrating a new requirement into an existing design. Redesign as if it had been foundational from day one. |
| [Separate Before Serializing Shared State](principle-separate-before-serializing-shared-state/SKILL.md) | Concurrent actors might write the same file, branch, key, or object. Eliminate the sharing first. |
| [Exhaust the Design Space](principle-exhaust-the-design-space/SKILL.md) | A novel interaction or architectural decision with no precedent. Build 2-3 competing prototypes and compare before committing. |

## Source

All twelve are copied from `cursor/plugins`, `pstack/skills/principle-*/SKILL.md`, at commit `21fd23b`. MIT, © 2026 Lauren Tan. See [`THIRD-PARTY-LICENSES.md`](../../THIRD-PARTY-LICENSES.md).

The files are unchanged, except that one link in Explain the Number points at where the benchmark checklist lives here. The "when it applies" text above is copied from the index in `pstack/skills/poteto-mode/SKILL.md`.

pstack has twelve more principles, mostly about code design. They aren't carried here.
