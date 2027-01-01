# Set up a repo for Agent HQ

Makes a repo ready for roles to work in. Needed once for each repo, and again whenever the label list changes.

## Scope

No cloud scope. It uses `gh` with write access to the repo.

## Before

1. Confirm the repo is one the founders want roles working in.
2. Run the dry run and read what it would change.

```bash
tools/repo-setup/setup-repo.sh --dry-run OWNER/REPO
```

## Steps

1. Apply the labels.

```bash
tools/repo-setup/setup-repo.sh OWNER/REPO
```

## Check

Run it a second time. Every line should say `unchanged`.

## Undo

Delete a label it created, from the repo's Labels page. Deleting a label also removes it from every issue and pull request that carries it, and that can't be reversed.

## Not covered yet

This runbook only sets up labels. Branch protection, the triggers that start each role, and a repo's verification skill are set up by hand or on first need.
