#!/usr/bin/env bash
# Set a repo up for Agent HQ. Today that means its labels.
#
# Adds each label in labels.tsv that the repo lacks, and fills in a description
# where a label has none. It never changes a colour or a description that is
# already there, so it is safe to run again.
#
# Usage: setup-repo.sh [--dry-run] owner/repo
# Exit:  0 done, 2 a label could not be read or written.
set -euo pipefail

dry_run=0
if [ "${1:-}" = "--dry-run" ]; then dry_run=1; shift; fi
repo="${1:?usage: setup-repo.sh [--dry-run] owner/repo}"
labels="$(cd "$(dirname "$0")" && pwd)/labels.tsv"
would=""; [ "$dry_run" -eq 1 ] && would="would have "

fail() { echo "could not $1 the label $2 on $repo: $3" >&2; exit 2; }

while IFS=$'\t' read -r name color description; do
  [ -z "$name" ] && continue
  [ "$name" = "name" ] && continue
  if current="$(gh api "repos/$repo/labels/$name" --jq '.description // ""' 2>&1)"; then
    if [ -n "$current" ]; then
      echo "unchanged    $name"
      continue
    fi
    if [ "$dry_run" -eq 0 ]; then
      out="$(gh api -X PATCH "repos/$repo/labels/$name" -f description="$description" 2>&1)" || fail "describe" "$name" "$out"
    fi
    echo "${would}described    $name"
  elif printf '%s' "$current" | grep -q 'HTTP 404'; then
    if [ "$dry_run" -eq 0 ]; then
      out="$(gh api -X POST "repos/$repo/labels" -f name="$name" -f color="$color" -f description="$description" 2>&1)" || fail "create" "$name" "$out"
    fi
    echo "${would}created      $name"
  else
    fail "read" "$name" "$current"
  fi
done < "$labels"
