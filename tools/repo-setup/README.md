# Repo setup

Makes a repo ready for Agent HQ's roles to work in. Today that means its labels.

| File | What it is |
| --- | --- |
| `labels.tsv` | The agent labels: name, colour and description. This is the one place they are defined. |
| `setup-repo.sh` | Applies them to a repo |
| `repos.txt` | The repos roles work in, one per line. The Linear setup reads it too. |

## Running it

```bash
tools/repo-setup/setup-repo.sh --dry-run your-org/product-web
```

```bash
tools/repo-setup/setup-repo.sh your-org/product-web
```

It needs `gh` with write access to the repo.

## What it does

- Creates each label the repo lacks.
- Fills in the description where a label has none.
- Leaves an existing colour or description alone, so a repo that chose its own keeps them.

It prints one line per label: `created`, `described` or `unchanged`. It is safe to run again. If it can't read or write a label, it stops with exit code 2 and says why.

## Which repos

The repos in `repos.txt`. Its three lines are placeholders: replace them with your own repos, and add a repo to that file when you set it up.

## Adding a label

Add a line to `labels.tsv`, add the label to the table in [the build workflow](../../domains/dev/workflows/build.md), and run the script on each repo.

What each label means in the flow, who sets it and what it starts is in the build workflow, not here.
