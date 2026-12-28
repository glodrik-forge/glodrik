#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Which parts of CI a change needs: prints `name=true|false` for each area, for $GITHUB_OUTPUT.

changes.py BASE HEAD compares two commits; without a usable BASE (a first push, a run by hand), everything runs.
"""

from __future__ import annotations

import re
import subprocess
import sys

# A change to CI itself runs everything.
EVERYTHING = r"^\.github/"
LINT = r"^requirements-lint\.(in|txt)$"
# What mypy needs besides a component's own files.
AREAS = {
    "api": (r"^api/", r"^dev/", r"^cli/", LINT),
    "worker": (r"^worker/", LINT),
    "broker": (r"^broker/", LINT),
    "cli": (r"^cli/", LINT),
    "frontend": (r"^frontend/",),
    "reporter": (r"^frontend/reporter/",),
    "management_ee": (r"^management-ee/", r"^install/ansible/", r"^\.containerignore$"),
    "gateway": (r"^gateway/",),
    "debug": (r"^debug/",),
    "python": (r"\.py$", r"^ruff\.toml$", r"pyproject\.toml$", LINT),
    "yaml": (r"\.ya?ml$", r"\.yml\.example$", r"^\.yamllint$", LINT),
    "ansible": (
        r"^tests/system/project/",
        r"^install/",
        r"^\.github/docsible/",
        r"^\.github/scripts/installer\.py$",
        r"^worker/.*\.ya?ml$",
        r"^\.ansible-lint$",
        r"^\.yamllint$",
        LINT,
    ),
    "shell": (r"\.sh$", r"rootfs/usr/", r"^tests/system/gitserver/entrypoint$", LINT),
    "workflows": (LINT,),  # and every change to .github, as everything
    "containerfiles": (r"Containerfile$", r"^\.hadolint\.yaml$"),
    "system": (r"^(api|worker|broker|cli|frontend|management-ee|dev)/", r"^tests/", r"^\.containerignore$"),
    "upgrade": (
        r"^(api|worker|broker|frontend|management-ee|debug|install)/",
        r"^tests/upgrade/",
        r"^tests/system/gitserver/",
        r"^\.containerignore$",
    ),
}


def changed(base: str, head: str) -> list[str] | None:
    """The files that differ, None if that can't be told."""
    if not base or not base.strip("0"):
        return None
    r = subprocess.run(
        ["git", "diff", "--no-renames", "--name-only", "-z", f"{base}...{head}"], capture_output=True, text=True
    )
    return [f for f in r.stdout.split("\0") if f] if r.returncode == 0 else None


def needed(files: list[str] | None) -> dict[str, bool]:
    if files is None or any(re.search(EVERYTHING, f) for f in files):
        return dict.fromkeys(AREAS, True)
    # A component's documentation alone runs none of its tests.
    files = [f for f in files if not f.endswith(".md")]
    return {area: any(re.search(p, f) for p in patterns for f in files) for area, patterns in AREAS.items()}


def main() -> None:
    base, head = [*sys.argv[1:], "", ""][:2]
    for area, run in needed(changed(base, head or "HEAD")).items():
        print(f"{area}={str(run).lower()}")


if __name__ == "__main__":
    main()
