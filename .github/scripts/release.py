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
    release.py chart VERSION   the Helm chart's version of VERSION, as the SemVer Helm requires: 0.1.0rc1 is 0.1.0-rc.1
    release.py dependencies    writes changelogs/fragments/dependencies.yml: what the images ship that changed since
                               the latest release (Python and npm packages, collections), if anything did

A release is the git tag 0.1.0, a pre-release 0.1.0a1, 0.1.0b1 or 0.1.0rc1. Each build of its images is the image tag
0.1.0-N; git has no tags for builds.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VERSION = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:(a|b|rc)([1-9]\d*))?$")
PYPROJECTS = ("api", "worker", "broker", "cli")
PYPROJECT = re.compile(r'(?m)^version = "([^"]+)"$')
CLI = re.compile(r'(?m)^__version__ = "([^"]+)"$')
DOCSIBLE = re.compile(r"(?m)^version: (\S+)$")


def files() -> list[tuple[Path, re.Pattern[str]]]:
    return [
        *((ROOT / p / "pyproject.toml", PYPROJECT) for p in PYPROJECTS),
        (ROOT / "cli/src/glodrik_cli/__init__.py", CLI),
        *((path, DOCSIBLE) for path in sorted(ROOT.glob("install/ansible/roles/*/.docsible"))),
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


def chart_version(version: str) -> str:
    major, minor, patch, pre, n = key(version)
    return f"{major}.{minor}.{patch}" + (f"-{pre}.{n}" if pre != "z" else "")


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
            body.append(re.sub(r"""\\([.,:;'"%!#()\-_*+{}\[\]>|])""", r"\1", line))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(body)).strip()


# What the images ship, as the release notes name it: the pinned files, not those of tests, linters and builds.
SHIPPED = (
    ("the backend's Python packages", "api/requirements.txt", "pip"),
    ("the worker's Python packages", "worker/requirements.txt", "pip"),
    ("the management execution environment's Python packages", "management-ee/requirements.txt", "pip"),
    ("the management execution environment's collections", "management-ee/requirements.yml", "galaxy"),
    ("the web UI's packages", "frontend/package.json", "npm"),
    ("the glodrik.report collection the backend serves", "api/Containerfile", "collection"),
)
PIN = re.compile(r"(?m)^([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s\\;]+)")
GALAXY = re.compile(r"(?m)^\s*-\s*name:\s*(\S+)\s*\n\s*version:\s*[\"']?([^\s\"']+)")
COLLECTION = re.compile(r"(?m)^ARG COLLECTION_VERSION=(\S+)$")


def at(ref: str | None, path: str) -> str | None:
    """A file as of a git ref (None: the working tree); None if it didn't exist."""
    if ref is None:
        file = ROOT / path
        return file.read_text() if file.exists() else None
    r = subprocess.run(["git", "show", f"{ref}:{path}"], cwd=ROOT, capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def pinned(kind: str, path: str, ref: str | None) -> dict[str, str]:
    """name: version, as of ref."""
    text = at(ref, path)
    if text is None:
        return {}
    if kind == "pip":
        return {name.lower().replace("_", "-"): v for name, v in PIN.findall(text)}
    if kind == "galaxy":
        # A collection from its Git repository has the repository as its name and a tag as its version.
        return {
            re.sub(r"^.*/ansible-collection-|\.git$", "", name): v.removeprefix("v") for name, v in GALAXY.findall(text)
        }
    if kind == "collection":
        found = COLLECTION.search(text)
        return {"glodrik.report": found[1]} if found else {}
    # npm: the runtime dependencies (bundled into the UI) at the versions the lock file resolved
    lock = at(ref, "frontend/package-lock.json")
    packages = json.loads(lock)["packages"] if lock else {}
    return {
        name: packages.get(f"node_modules/{name}", {}).get("version", wanted)
        for name, wanted in json.loads(text).get("dependencies", {}).items()
    }


def changes(old: dict[str, str], new: dict[str, str]) -> list[str]:
    out = []
    for name in sorted(old.keys() | new.keys()):
        before, after = old.get(name), new.get(name)
        if before == after:
            continue
        out.append(
            f"{name} {after} (new)"
            if before is None
            else f"{name} {before} removed"
            if after is None
            else f"{name} {before} → {after}"
        )
    return out


def dependencies() -> str | None:
    """The fragment's entries since the latest release (pre-releases too), or None without changes or a release."""
    last = newest(tags(), pre=True)
    if last is None:
        return None
    entries = []
    for label, path, kind in SHIPPED:
        if found := changes(pinned(kind, path, last), pinned(kind, path, None)):
            entries.append(f"Updated {label}: {', '.join(found)}.")
    if not entries:
        return None
    # Double-quoted, wrapped for yamllint: YAML reads each line break in it as a space.
    wrap = textwrap.TextWrapper(
        width=118, initial_indent="  - ", subsequent_indent="     ", break_long_words=False, break_on_hyphens=False
    )
    lines = ["---", "minor_changes:", *(wrap.fill(json.dumps(e, ensure_ascii=False)) for e in entries), "..."]
    fragment = ROOT / "changelogs/fragments/dependencies.yml"
    fragment.write_text("\n".join(lines) + "\n")
    return fragment.read_text()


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
    elif command == "chart" and len(args) == 1:
        print(chart_version(args[0]))
    elif command == "dependencies" and not args:
        print(dependencies() or "no dependency changed since the latest release")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
