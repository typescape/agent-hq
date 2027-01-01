# Set up Linear for Agent HQ

Creates the Agents team in Linear with its statuses and views. Needed once for a workspace, and again whenever `tools/linear-setup/team.json` changes.

## Scope

No cloud scope. It uses a Linear API key that can create teams.

## Before

1. Confirm the key works. In a cloud session it is the environment's network secret for `api.linear.app`, saved with no prefix.
2. Run the dry run and read what it would change.

```bash
tools/linear-setup/setup-linear.py --dry-run
```

## Steps

1. Apply it.

```bash
tools/linear-setup/setup-linear.py
```

2. Ask a founder to point each repo the script lists at the Agents team, in Linear under Settings > Integrations > GitHub > Issues Sync. The script can't do this.

## Check

Run it a second time. Every line should say `unchanged`.

## Undo

A status or view it created can be archived or deleted in Linear's team settings. A stock status it archived can be restored there too. Retiring the team is a founder's call. Linear keeps a retired team's key reserved, so a new team needs a new key.
