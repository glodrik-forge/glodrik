# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Execution environment images on this worker: pulling them as their
pull policy says, with the registry login of their registry credential, listing those it has (for the
heartbeat), and inspecting one (scripts/ee_inspect.sh: versions, collections, tools).

A job's container maps its user to the worker's, and podman copies an image's files for such a mapping the first
time. prepare() has it do that before the job's own containers start.

The registry login reaches podman only, as an auth file in the job's (or inspection's) own directory, mode 0600,
removed after the pull: never the EE, never the worker's own podman configuration.
"""

from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Callable
from importlib import resources
from pathlib import Path

from . import containers, telemetry
from .containers import Container, PodmanError, message, podman
from .spec import Registry

INSPECT = resources.files(__package__).joinpath("scripts", "ee_inspect.sh")
PULL_POLICIES = ("missing", "always", "never")
INSPECT_TIMEOUT = 300
TAGS_TIMEOUT = 60
TAGS_LIMIT = 10_000


class PullError(PodmanError):
    pass


class InspectError(Exception):
    pass


class TagsError(PodmanError):
    pass


# Told what a job does before its output starts, for its page.
OnStep = Callable[[str], None]


def present(image: str) -> bool:
    if containers.kubernetes():
        return True  # the node's kubelet pulls when the pod starts
    return subprocess.run([podman(), "image", "exists", image], capture_output=True).returncode == 0


def digest(image: str) -> str | None:
    if containers.kubernetes():
        from . import kube

        return kube.digests.get(image)
    r = subprocess.run([podman(), "image", "inspect", "--format", "{{.Digest}}", image], capture_output=True, text=True)
    return (r.stdout.strip() or None) if r.returncode == 0 else None


def _authfile(registry: Registry, workdir: Path) -> Path:
    path = workdir / "registry-auth.json"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump({"auths": registry.auth()}, f)
    return path


def ensure(image: str, pull: str, registry: Registry | None, workdir: Path, on_step: OnStep | None = None) -> bool:
    """The image on this worker as its pull policy says; True if it was pulled. PullError says why not. In a pod, the
    node pulls it when the pod starts."""
    if pull not in PULL_POLICIES:
        raise PullError(f"unknown pull policy {pull!r}")
    if containers.kubernetes():
        return False
    if pull == "never":
        if not present(image):
            raise PullError(
                f"{image} isn't on this worker: its execution environment is never pulled, so it must "
                "be put on every worker that runs playbooks"
            )
        return False
    if pull == "missing" and present(image):
        return False
    if on_step:
        on_step(f"Pulling the image {image}")
    auth = _authfile(registry, workdir) if registry is not None else None
    try:
        r = subprocess.run(
            [podman(), "pull", "-q", *(["--authfile", str(auth)] if auth else []), image],
            capture_output=True,
            text=True,
            timeout=containers.pull_timeout(),
        )
    except subprocess.TimeoutExpired:
        telemetry.IMAGE_PULLS.add(1, {"result": "timeout"})
        raise PullError(
            f"pulling {image} took longer than {containers.pull_timeout()} seconds (GLODRIK_PULL_TIMEOUT)"
        ) from None
    finally:
        if auth is not None:
            auth.unlink(missing_ok=True)
    if r.returncode != 0:
        telemetry.IMAGE_PULLS.add(1, {"result": "failed"})
        why = message(r.stderr or r.stdout)
        raise PullError(f"pulling {image} failed: {why}")
    telemetry.IMAGE_PULLS.add(1, {"result": "pulled"})
    return True


def tags(image: str) -> list[str]:
    """The tags of an image (named without one) in its registry, with the worker's own login."""
    try:
        r = subprocess.run(
            [podman(), "search", "--list-tags", "--limit", str(TAGS_LIMIT), "--format", "{{.Tag}}", image],
            capture_output=True,
            text=True,
            timeout=TAGS_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        raise TagsError(f"{image}: its registry didn't answer within {TAGS_TIMEOUT} seconds") from None
    if r.returncode != 0:
        raise TagsError(f"listing the tags of {image} failed: {message(r.stderr or r.stdout)}")
    return r.stdout.split()


# The images (by ID) podman has a copy of for a user mapping, as far as this process knows.
_prepared: set[tuple[str, str]] = set()


def prepare(image: str, uid: int, on_step: OnStep | None = None) -> None:
    """Has podman copy the image's files for the user mapping (podman run's --userns), if it hasn't yet, and syncs
    them to the disk: the copy itself doesn't (storage.conf), and a power cut would leave an image with empty
    files. A failure is left to the container that needs the image, which says why. Pods need none of it."""
    if containers.kubernetes():
        return
    r = subprocess.run([podman(), "image", "inspect", "--format", "{{.Id}}", image], capture_output=True, text=True)
    userns = containers.userns(uid)
    key = (r.stdout.strip(), userns)
    if r.returncode != 0 or key in _prepared:
        return
    if on_step:
        on_step(f"Preparing the image {image}")
    try:
        r = subprocess.run(
            [podman(), "create", "--pull=never", "--network", "none", "--userns", userns, image, "true"],
            capture_output=True,
            text=True,
            timeout=containers.pull_timeout(),
        )
        if r.returncode != 0:
            return
        subprocess.run([podman(), "rm", r.stdout.strip()], capture_output=True)
        store = subprocess.run(
            [podman(), "info", "--format", "{{.Store.GraphRoot}}"], capture_output=True, text=True
        ).stdout.strip()
        if store:
            subprocess.run(["sync", "--file-system", store], capture_output=True)
    except OSError, subprocess.SubprocessError:
        return
    _prepared.add(key)


def own(image: str, uid: int, workdir: Path, on_step: OnStep | None = None) -> None:
    """One of Glodrik's own images (containers.OWN_IMAGE_PULL), pulled if it's missing, and prepared."""
    ensure(image, "missing", None, workdir, on_step)
    prepare(image, uid, on_step)


def local_images(limit: int = 1000) -> list[dict]:
    """[{"image", "digest"}] for every name of every image podman has (for the heartbeat); with pods, those they
    started with."""
    if containers.kubernetes():
        from . import kube

        return [{"image": i, "digest": d} for i, d in sorted(kube.digests.items())][:limit]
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


def inspect(
    image: str, pull: str, registry: Registry | None, workdir: Path, uid: int, label: str | None = None
) -> dict:
    """Pulls the image as for a job, then runs the inspection in it, as the user uid, without network."""
    ensure(image, pull, registry, workdir)
    prepare(image, uid)
    inspection = Container(
        image,
        ("sh", "-c", INSPECT.read_text()),
        uid=uid,
        network=containers.NO_NETWORK,
        label=label,
        pull=pull,
        registry=registry,
    )
    try:
        with containers.session(inspection) as cmd:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=INSPECT_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise InspectError(f"the inspection took longer than {INSPECT_TIMEOUT} seconds") from None
    if r.returncode != 0:
        why = message(r.stderr or r.stdout)
        raise InspectError(f"the image didn't run the inspection: {why}")
    found = parse_inspection(r.stdout)
    found["digest"] = digest(image)
    return found
