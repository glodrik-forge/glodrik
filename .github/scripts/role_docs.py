#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The installer roles' README.md and meta/argument_specs.yml, made by docsible with the templates in
.github/docsible/ from the roles' defaults, vars, tasks and .docsible.

    role_docs.py write            makes them; sets dt_dev in .docsible if they changed, dt_update if the README did
    role_docs.py write --release  the same for a release, with dt_prod instead of dt_dev (release.py set writes
                                  the version)
    role_docs.py check            fails if write would change anything but the dates

docsible is in requirements-lint.txt.
"""

from __future__ import annotations

import datetime
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ROLES = ROOT / "install/ansible/roles"
TEMPLATES = ROOT / ".github/docsible"
GENERATED = ("README.md", "meta/argument_specs.yml", ".docsible")


def docsible() -> str:
    beside = Path(sys.executable).parent / "docsible"
    found = str(beside) if beside.exists() else shutil.which("docsible")
    if found is None:
        sys.exit("docsible is missing: pip install --require-hashes -r requirements-lint.txt")
    return found


def render(role: Path) -> None:
    """docsible can't update an existing argument_specs.yml, and leaves its markers and empty lines in it."""
    run = [docsible(), "--role", ".", "--no-backup"]
    specs = role / "meta/argument_specs.yml"
    specs.unlink(missing_ok=True)
    for args in (
        ["--md-template", str(TEMPLATES / "argument-specs.yml.j2"), "-o", "meta/argument_specs.yml"],
        ["--md-template", str(TEMPLATES / "readme.md.j2"), "--comments"],
    ):
        subprocess.run([*run, *args], cwd=role, check=True, capture_output=True, text=True)
        if args[-1] == "meta/argument_specs.yml":
            lines = [line for line in specs.read_text().splitlines() if line and not line.startswith("<!--")]
            specs.write_text("\n".join(lines) + "\n")


def read(role: Path) -> dict[str, str]:
    return {name: (role / name).read_text() if (role / name).exists() else "" for name in GENERATED}


def set_date(role: Path, field: str) -> None:
    path = role / ".docsible"
    today = datetime.datetime.now(datetime.UTC).date().isoformat()
    text, n = re.subn(rf"(?m)^{field}:.*$", f"{field}: {today}", path.read_text())
    if n != 1:
        sys.exit(f"{path.relative_to(ROOT)}: one {field} expected, {n} found")
    path.write_text(text)


def write(role: Path, release: bool) -> None:
    before = read(role)
    if release:
        set_date(role, "dt_prod")
    render(role)
    after = read(role)
    changed = any(after[name] != before[name] for name in ("README.md", "meta/argument_specs.yml"))
    if release or changed:
        if not release:
            set_date(role, "dt_dev")
        if read(role)["README.md"] != before["README.md"]:
            set_date(role, "dt_update")
        render(role)


def check(role: Path) -> bool:
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / role.name
        shutil.copytree(role, copy)
        render(copy)
        stale = [name for name, text in read(copy).items() if text != read(role)[name]]
    for name in stale:
        print(f"{(role / name).relative_to(ROOT)} isn't what docsible makes", file=sys.stderr)
    return not stale


def main() -> None:
    roles = sorted(p.parent for p in ROLES.glob("*/.docsible"))
    match sys.argv[1:]:
        case ["write"]:
            for role in roles:
                write(role, release=False)
        case ["write", "--release"]:
            for role in roles:
                write(role, release=True)
        case ["check"]:
            if not all([check(role) for role in roles]):
                sys.exit("run: python3 .github/scripts/role_docs.py write (docsible from requirements-lint.txt)")
        case _:
            sys.exit(__doc__)


if __name__ == "__main__":
    main()
