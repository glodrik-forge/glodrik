#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Glodrik's version, for the release workflow (.github/workflows/release.yml).

    release.py check           every version file has the same version
    release.py set VERSION     writes VERSION into them; it must be newer than every release
    release.py latest          the newest release (its git tag), nothing before the first
    release.py build VERSION   the next build of VERSION: 0.1.0-1, then 0.1.0-2 and so on
    release.py notes VERSION   VERSION's section of CHANGELOG.md

A release is the git tag 0.1.0; each build of its images is the git tag 0.1.0-N on the same commit. The collection
has a version of its own (collection/galaxy.yml).
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VERSION = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
PYPROJECTS = ("api", "worker", "broker", "cli")
PYPROJECT = re.compile(r'(?m)^version = "([^"]+)"$')
CLI = re.compile(r'(?m)^__version__ = "([^"]+)"$')


def files() -> list[tuple[Path, re.Pattern[str]]]:
    return [
        *((ROOT / p / "pyproject.toml", PYPROJECT) for p in PYPROJECTS),
        (ROOT / "cli/src/glodrik_cli/__init__.py", CLI),
    ]


def versions() -> dict[str, str]:
    """Each version file's version."""
    out = {}
    for path, pattern in files():
        found = pattern.findall(path.read_text())
        if len(found) != 1:
            sys.exit(f"{path.relative_to(ROOT)}: one version expected, {len(found)} found")
        out[str(path.relative_to(ROOT))] = found[0]
    package = json.loads((ROOT / "frontend/package.json").read_text())
    lock = json.loads((ROOT / "frontend/package-lock.json").read_text())
    out["frontend/package.json"] = package["version"]
    out["frontend/package-lock.json"] = lock["version"]
    out["frontend/package-lock.json (packages)"] = lock["packages"][""]["version"]
    return out


def tags() -> list[str]:
    r = subprocess.run(["git", "tag", "--list"], cwd=ROOT, capture_output=True, text=True, check=True)
    return r.stdout.split()


def key(version: str) -> tuple[int, ...]:
    return tuple(int(x) for x in version.split("."))


def latest(known: list[str]) -> str | None:
    return max((t for t in known if VERSION.match(t)), key=key, default=None)


def next_build(version: str, known: list[str]) -> str:
    numbers = [int(m[1]) for t in known if (m := re.match(rf"^{re.escape(version)}-([1-9]\d*)$", t))]
    return f"{version}-{max(numbers, default=0) + 1}"


def check() -> None:
    found = versions()
    if len(set(found.values())) != 1:
        sys.exit("the version files differ:\n" + "\n".join(f"  {f}: {v}" for f, v in found.items()))


def set_version(version: str) -> None:
    if not VERSION.match(version):
        sys.exit(f"{version!r} isn't a version like 0.1.0")
    newest = latest(tags())
    if newest is not None and key(version) <= key(newest):
        sys.exit(f"{version} isn't newer than the latest release, {newest}")
    check()
    for path, pattern in files():
        path.write_text(pattern.sub(lambda m: m[0].replace(m[1], version), path.read_text()))
    for name in ("package.json", "package-lock.json"):
        path = ROOT / "frontend" / name
        data = json.loads(path.read_text())
        data["version"] = version
        if name == "package-lock.json":
            data["packages"][""]["version"] = version
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    if set(versions().values()) != {version}:
        sys.exit("not every version file took the version")


def notes(version: str) -> str:
    """antsibull-changelog's section of the version, without its anchors and escapes."""
    heading = "## v" + version.replace(".", r"\.")
    lines = (ROOT / "CHANGELOG.md").read_text().splitlines()
    if heading not in lines:
        sys.exit(f"CHANGELOG.md has no section for {version}")
    body = []
    for line in lines[lines.index(heading) + 1 :]:
        if line.startswith("## "):
            break
        if not line.startswith("<a id="):
            body.append(re.sub(r"\\([.!#()\-_*+{}\[\]>|])", r"\1", line))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(body)).strip()


def main() -> None:
    command, *args = sys.argv[1:] or [""]
    if command == "check" and not args:
        check()
    elif command == "set" and len(args) == 1:
        set_version(args[0])
    elif command == "latest" and not args:
        print(latest(tags()) or "")
    elif command == "build" and len(args) == 1:
        print(next_build(args[0], tags()))
    elif command == "notes" and len(args) == 1:
        print(notes(args[0]))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
