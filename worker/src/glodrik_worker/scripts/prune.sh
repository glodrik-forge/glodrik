#!/bin/sh
# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
# Cleanup of one project's clone (projects.prune; docs: design/projects.md, "Cleanup and retention").
# Runs in the sync EE without network, under the project's lock.
#   $1     the project's directory (the clone is $1/repo)
#   stdin  one line per commit ref to drop: "<git dir, relative to $1> <commit>"
# Each git dir that lost refs gets its reflogs expired (they would keep the commits) and git gc, which
# removes what no ref reaches any more.
set -eu
base=$1
dirs=$(mktemp)
trap 'rm -f "$dirs"' EXIT
while read -r gitdir commit; do
  [ -n "$commit" ] || continue
  git --git-dir="$base/$gitdir" update-ref -d "refs/glodrik/$commit"
  printf '%s\n' "$gitdir" >>"$dirs"
done
sort -u "$dirs" | while read -r gitdir; do
  git --git-dir="$base/$gitdir" reflog expire --expire=now --expire-unreachable=now --all
  git --git-dir="$base/$gitdir" gc --prune=now --quiet
done
