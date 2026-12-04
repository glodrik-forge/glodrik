#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Glodrik's version, for the release workflow (.github/workflows/release.yml).

    release.py check           every version file has the same version
    release.py set VERSION     writes VERSION into them; it must be newer than every release
    release.py latest          the newest release (its git tag) that isn't a pre-release, nothing before the first
    release.py build VERSION   the next build of VERSION: 0.1.0-1, then 0.1.0-2 and so on; reads the image tags
                               the registry has, one per line, from stdin
    release.py tags VERSION    the images' tags that move to a new build of VERSION
    release.py kind VERSION    release or prerelease
    release.py notes VERSION   VERSION's section of CHANGELOG.md

A release is the git tag 0.1.0, a pre-release 0.1.0a1, 0.1.0b1 or 0.1.0rc1. Each build of its images is the image tag
0.1.0-N; git has no tags for builds. The collection has a version of its own (collection/galaxy.yml).
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VERSION = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:(a|b|rc)([1-9]\d*))?$")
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


def key(version: str) -> tuple:
    """For comparing: 0.1.0a1 < 0.1.0b1 < 0.1.0rc1 < 0.1.0."""
    m = VERSION.match(version)
    if m is None:
        sys.exit(f"{version!r} isn't a version like 0.1.0 or 0.1.0rc1")
    major, minor, patch, pre, n = m.groups()
    return int(major), int(minor), int(patch), pre or "z", int(n or 0)


def prerelease(version: str) -> bool:
    return key(version)[3] != "z"


def newest(known: list[str], pre: bool) -> str | None:
    """The newest release, among them pre-releases (pre) or not."""
    return max((t for t in known if VERSION.match(t) and (pre or not prerelease(t))), key=key, default=None)


def moving(version: str, known: list[str]) -> list[str]:
    """A pre-release moves its own tag only, never 0.1.0, 0.1 or 0; latest is the newest of all."""
    out = [version]
    if not prerelease(version):
        major, minor, _ = version.split(".")
        out += [f"{major}.{minor}", major]
    return out + (["latest"] if newest([*known, version], pre=True) == version else [])


def next_build(version: str, known: list[str]) -> str:
    numbers = [int(m[1]) for t in known if (m := re.match(rf"^{re.escape(version)}-([1-9]\d*)$", t))]
    return f"{version}-{max(numbers, default=0) + 1}"


def check() -> None:
    found = versions()
    if len(set(found.values())) != 1:
        sys.exit("the version files differ:\n" + "\n".join(f"  {f}: {v}" for f, v in found.items()))


def set_version(version: str) -> None:
    last = newest(tags(), pre=True)
    if key(version) <= key(last or "0.0.0a1"):
        sys.exit(f"{version} isn't newer than the latest release, {last}")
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
        print(newest(tags(), pre=False) or "")
    elif command == "build" and len(args) == 1:
        print(next_build(args[0], sys.stdin.read().split()))
    elif command == "tags" and len(args) == 1:
        print("\n".join(moving(args[0], tags())))
    elif command == "kind" and len(args) == 1:
        print("prerelease" if prerelease(args[0]) else "release")
    elif command == "notes" and len(args) == 1:
        print(notes(args[0]))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
