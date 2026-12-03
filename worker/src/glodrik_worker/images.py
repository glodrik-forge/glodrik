# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Execution environment images on this worker (docs: design/execution-environments.md): pulling them as their
pull policy says, with the registry login of their registry credential, listing those it has (for the
heartbeat), and inspecting one (scripts/ee_inspect.sh: versions, collections, tools).

The registry login reaches podman only, as an auth file in the job's (or inspection's) own directory, mode 0600,
removed after the pull: never the EE, never the worker's own podman configuration.
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

from . import telemetry
from .projects import podman

INSPECT = resources.files(__package__).joinpath("scripts", "ee_inspect.sh")
PULL_POLICIES = ("missing", "always", "never")
INSPECT_TIMEOUT = 300


def pull_timeout() -> int:
    return int(os.environ.get("GLODRIK_PULL_TIMEOUT", "1800"))


class PullError(Exception):
    pass


class InspectError(Exception):
    pass


@dataclass(frozen=True)
class Registry:
    """A registry login: podman logs in to host with it when pulling."""

    host: str
    username: str
    password: str


def present(image: str) -> bool:
    return subprocess.run([podman(), "image", "exists", image], capture_output=True).returncode == 0


def digest(image: str) -> str | None:
    r = subprocess.run([podman(), "image", "inspect", "--format", "{{.Digest}}", image], capture_output=True, text=True)
    return (r.stdout.strip() or None) if r.returncode == 0 else None


def _authfile(registry: Registry, workdir: Path) -> Path:
    path = workdir / "registry-auth.json"
    login = base64.b64encode(f"{registry.username}:{registry.password}".encode()).decode()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump({"auths": {registry.host: {"auth": login}}}, f)
    return path


def ensure(image: str, pull: str, registry: Registry | None, workdir: Path) -> bool:
    """The image on this worker as its pull policy says; True if it was pulled. PullError says why not."""
    if pull not in PULL_POLICIES:
        raise PullError(f"unknown pull policy {pull!r}")
    if pull == "never":
        if not present(image):
            raise PullError(
                f"{image} isn't on this worker: its execution environment is never pulled, so it must "
                "be put on every worker that runs playbooks"
            )
        return False
    if pull == "missing" and present(image):
        return False
    auth = _authfile(registry, workdir) if registry is not None else None
    try:
        r = subprocess.run(
            [podman(), "pull", "-q", *(["--authfile", str(auth)] if auth else []), image],
            capture_output=True,
            text=True,
            timeout=pull_timeout(),
        )
    except subprocess.TimeoutExpired:
        telemetry.IMAGE_PULLS.add(1, {"result": "timeout"})
        raise PullError(f"pulling {image} took longer than {pull_timeout()} seconds (GLODRIK_PULL_TIMEOUT)") from None
    finally:
        if auth is not None:
            auth.unlink(missing_ok=True)
    if r.returncode != 0:
        telemetry.IMAGE_PULLS.add(1, {"result": "failed"})
        why = " ".join((r.stderr or r.stdout).strip().splitlines()[-2:])
        raise PullError(f"pulling {image} failed: {why}")
    telemetry.IMAGE_PULLS.add(1, {"result": "pulled"})
    return True


def local_images(limit: int = 1000) -> list[dict]:
    """[{"image", "digest"}] for every name of every image podman has (for the heartbeat)."""
    r = subprocess.run([podman(), "images", "--format", "json"], capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        return []
    try:
        rows = json.loads(r.stdout or "[]")
    except ValueError:
        return []
    out = []
    for row in rows:
        for name in row.get("Names") or []:
            out.append({"image": name, "digest": row.get("Digest")})
    return out[:limit]


def parse_inspection(stdout: str) -> dict:
    """The script's line of JSON, with Ansible's internal collections left out."""
    try:
        found = json.loads(stdout.strip().splitlines()[-1])
    except ValueError, IndexError:
        raise InspectError("the inspection printed no result") from None
    if not isinstance(found, dict):
        raise InspectError("the inspection printed no result")
    if found.get("error"):
        raise InspectError(str(found["error"]))
    found["collections"] = [
        {"name": c.get("name"), "version": c.get("version")}
        for c in found.get("collections") or []
        if isinstance(c, dict) and not str(c.get("name", "")).startswith("ansible._")
    ]
    return found


def inspect(image: str, pull: str, registry: Registry | None, workdir: Path, run: list[str]) -> dict:
    """Pulls the image as for a job, then runs the inspection in it. run: podman run's options (user namespace,
    no network) before the image."""
    ensure(image, pull, registry, workdir)
    try:
        r = subprocess.run(
            [*run, image, "sh", "-c", INSPECT.read_text()], capture_output=True, text=True, timeout=INSPECT_TIMEOUT
        )
    except subprocess.TimeoutExpired:
        raise InspectError(f"the inspection took longer than {INSPECT_TIMEOUT} seconds") from None
    if r.returncode != 0:
        why = " ".join((r.stderr or r.stdout).strip().splitlines()[-2:])
        raise InspectError(f"the image didn't run the inspection: {why}")
    found = parse_inspection(r.stdout)
    found["digest"] = digest(image)
    return found
