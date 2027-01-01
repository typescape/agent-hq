---
name: architect
description: "Sketch types, signatures, and module structure before code, then stay in the loop while implementation fills in. Use for /architect, 'architect this', 'design this', or non-trivial work where jumping to code would lock in the wrong shape."
disable-model-invocation: true
---

# Architect

Before writing code, trace every system the change touches, then sketch two different shapes for it (types, signatures, module boundaries) and pick the one where each piece of state has one owner, each task has one way to do it, and callers need to know least. Redesign instead of patching if workarounds repeat.

For a large or contested design, run the **arena** skill instead of sketching alone.

## Source

Copied from `cursor/plugins`, `pstack/skills/architect/SKILL.md`, at commit `21fd23b`. MIT, © 2026 Lauren Tan. See [`THIRD-PARTY-LICENSES.md`](../../../../../../THIRD-PARTY-LICENSES.md).

Changes from the source: none.
