#!/bin/bash
# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
# Closes the milestone "glodrik VERSION" after a release (release.yml).
#   close-milestone.sh VERSION
# It stays open for a pre-release, and if an issue or pull request in it is still open.
# Needs GH_TOKEN (issues: write) and GITHUB_REPOSITORY.
set -euo pipefail

version=$1
title="glodrik $version"
milestones="repos/$GITHUB_REPOSITORY/milestones"

if test "$(python3 "$(dirname "$0")/release.py" kind "$version")" != release; then
  echo "$version is a pre-release, its milestone stays open."
  exit 0
fi

found=$(gh api --paginate "$milestones?state=open&per_page=100" --jq '.[] | [.number, .open_issues, .title] | @tsv' |
  awk -F '\t' -v title="$title" '$3 == title { print $1, $2 }')
if test -z "$found"; then
  echo "::notice::There is no open milestone \"$title\"."
  exit 0
fi

read -r number open <<< "$found"
if test "$open" -gt 0; then
  echo "::warning::The milestone \"$title\" stays open, as issues or pull requests in it are open: $open."
  exit 0
fi

gh api --silent --method PATCH "$milestones/$number" -f state=closed
echo "Closed the milestone \"$title\"."
