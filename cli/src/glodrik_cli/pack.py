# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The working copy a test run uploads: the files git would commit (tracked and untracked, without what
.gitignore ignores) or, outside git, every file but the usual clutter; as tar.gz, with git's facts."""

from __future__ import annotations

import fnmatch
import hashlib
import io
import os
import subprocess
import tarfile
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path

SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", ".tox", ".mypy_cache", ".pytest_cache", "node_modules"}
SKIP_FILES = ("*.pyc", "*.retry")


@dataclass
class Packed:
    data: bytes
    files: list[str]
    sha256: str
    git: dict | None = None
    skipped: list[str] = field(default_factory=list)


def _git(root: Path, *args: str) -> str | None:
    try:
        r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def git_facts(root: Path) -> dict | None:
    commit = (_git(root, "rev-parse", "HEAD") or "").strip()
    if not commit:
        return None
    facts: dict = {"commit": commit, "dirty": bool((_git(root, "status", "--porcelain") or "").strip())}
    branch = (_git(root, "rev-parse", "--abbrev-ref", "HEAD") or "").strip()
    if branch and branch != "HEAD":
        facts["branch"] = branch
    remote = (_git(root, "config", "--get", "remote.origin.url") or "").strip()
    if remote:
        u = urllib.parse.urlsplit(remote)
        if u.scheme and (u.username or u.password):  # never a login or token
            remote = urllib.parse.urlunsplit(u._replace(netloc=(u.hostname or "") + (f":{u.port}" if u.port else "")))
        facts["remote"] = remote
    return facts


def file_list(root: Path, exclude: list[str]) -> list[str]:
    """Relative paths (posix) of what goes up."""
    listed = _git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    if listed is not None:
        names = [n for n in listed.split("\0") if n and (root / n).exists() or n and (root / n).is_symlink()]
    else:
        names = []
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
            links = [d for d in dirnames if (Path(dirpath) / d).is_symlink()]  # to directories: not walked into
            for f in sorted([*filenames, *links]):
                names.append((Path(dirpath) / f).relative_to(root).as_posix())
    return sorted(
        n
        for n in names
        if not any(fnmatch.fnmatch(Path(n).name, p) for p in SKIP_FILES)
        and not any(fnmatch.fnmatch(n, p) or n.startswith(p.rstrip("/") + "/") for p in exclude)
    )


def _too_large(max_bytes: int) -> ValueError:
    return ValueError(
        f"the working copy is larger than {max_bytes / 1024 / 1024:g} MB compressed: leave out big "
        "files with exclude in .glodrik.toml, or in .gitignore"
    )


def pack(root: Path, exclude: list[str] | None = None, max_bytes: int | None = None) -> Packed:
    root = root.resolve()
    files = file_list(root, exclude or [])
    buf = io.BytesIO()
    skipped = []
    with tarfile.open(fileobj=buf, mode="w:gz", compresslevel=6) as tar:
        for name in files:
            path = root / name
            if path.is_symlink():
                target = os.readlink(path)
                resolved = (path.parent / target).resolve()
                if Path(target).is_absolute() or not resolved.is_relative_to(root):
                    skipped.append(f"{name} (a link out of the directory)")
                    continue
            elif not path.is_file():
                continue
            tar.add(path, arcname=name, recursive=False)
            if max_bytes is not None and buf.tell() > max_bytes:  # early, while packing (gzip buffers a little)
                raise _too_large(max_bytes)
    data = buf.getvalue()
    if max_bytes is not None and len(data) > max_bytes:
        raise _too_large(max_bytes)
    return Packed(
        data=data,
        files=[f for f in files if not any(s.startswith(f + " ") for s in skipped)],
        sha256=hashlib.sha256(data).hexdigest(),
        git=git_facts(root),
        skipped=skipped,
    )
