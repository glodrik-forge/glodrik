# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How the worker runs containers: each one is described once (Container: image, command, user, mounts, network),
and run_args() turns that into podman's command (GLODRIK_PODMAN). Stopping, removing and checking containers, and
podman's own message when a container doesn't start, for the job's error, are here too.

A container that runs ansible-runner writes its result to its artifacts; when podman fails before that (no image,
no storage, a user namespace it can't set up: exit status 125 to 127), podman's message on stderr is the only
explanation. It goes to a file in the job's directory, outside every container's mounts, and the job's error
takes its last lines.
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from .mask import Masker

STDERR = "podman-stderr.log"
# Glodrik's own images (the connection broker, the management EE) come back on their own when missing, e.g. after
# `podman image prune -a`, with the worker's own registry login if any. Execution environments are pulled as their
# pull policy says (images.py) and run with --pull=never.
OWN_IMAGE_PULL = "--pull=missing"
# podman run's own exit statuses: podman failed (125), the command couldn't run (126) or wasn't found (127).
PODMAN_FAILED = (125, 126, 127)
TAIL_BYTES = 4096


def podman() -> str:
    return os.environ.get("GLODRIK_PODMAN", "podman")


@dataclass(frozen=True)
class Mount:
    """A directory of the worker's in a container. shared: other containers use it at the same time (the project
    clones), so it keeps a label they all may read; otherwise it gets the container's own."""

    source: Path
    target: str
    read_only: bool = False
    shared: bool = False


@dataclass(frozen=True)
class Container:
    """A container of a job, a sync or an inspection: what it runs, with which user, mounts and network.

    network: None for a network of its own, NO_NETWORK for none, or another container's name to join its network.
    uid: the user it runs as, mapped to the worker's own user (podman's keep-id), so files in the mounts are the
    worker's. env: variables, a value of None takes the worker's own (so a token isn't on the command line).
    own_image: one of Glodrik's own images, pulled when missing; an execution environment is pulled beforehand as its
    pull policy says (images.py)."""

    image: str
    command: tuple[str, ...] = ()
    name: str | None = None
    uid: int = 1000
    run_as: bool = False  # also set the user explicitly (the broker), not only its mapping
    mounts: tuple[Mount, ...] = ()
    network: str | None = None
    workdir: str | None = None
    env: tuple[tuple[str, str | None], ...] = ()
    stdin: bool = False
    detach: bool = False
    own_image: bool = False
    proxy: bool = True  # the worker's proxy variables (podman passes them on unless told not to)
    label: str | None = None  # an SELinux level for the job's containers, so only they share files


NO_NETWORK = "none"


def userns(uid: int) -> str:
    return f"keep-id:uid={uid},gid={uid}"


def run_args(c: Container) -> list[str]:
    """podman run for c."""
    if c.network is None:
        network = []
    elif c.network == NO_NETWORK:
        network = ["--network", NO_NETWORK]
    else:
        network = ["--network", f"container:{c.network}"]
    return [
        podman(),
        "run",
        "-d" if c.detach else "--rm",
        *(["-i"] if c.stdin else []),
        *(["--name", c.name] if c.name else []),
        OWN_IMAGE_PULL if c.own_image else "--pull=never",
        *([] if c.proxy else ["--http-proxy=false"]),
        *network,
        "--userns",
        userns(c.uid),
        *(["--user", f"{c.uid}:{c.uid}"] if c.run_as else []),
        *(["--security-opt", c.label] if c.label else []),
        *[a for m in c.mounts for a in ("-v", _volume(m))],
        *(["-w", c.workdir] if c.workdir else []),
        *[a for k, v in c.env for a in ("--env", k if v is None else f"{k}={v}")],
        c.image,
        *c.command,
    ]


def _volume(m: Mount) -> str:
    options = ",".join([*(["ro"] if m.read_only else []), "z" if m.shared else "Z"])
    return f"{m.source}:{m.target}:{options}"


def remove(*names: str, grace: int = 5) -> None:
    """Removes the containers, stopping them first if they still run; missing ones are fine."""
    if names:
        subprocess.run([podman(), "rm", "-f", "-t", str(grace), *names], capture_output=True)


def stop(name: str, grace: int) -> None:
    subprocess.run([podman(), "stop", "-t", str(grace), name], capture_output=True)


def running(name: str) -> bool:
    r = subprocess.run([podman(), "inspect", "--format", "{{.State.Running}}", name], capture_output=True, text=True)
    return r.stdout.strip() == "true"


def logs(name: str) -> str:
    r = subprocess.run([podman(), "logs", name], capture_output=True, text=True)
    return r.stdout + r.stderr


class PodmanError(subprocess.SubprocessError):
    """A podman command failed; the message is podman's."""


def message(text: str, lines: int = 3) -> str:
    """The last lines of a container's output, on one line; podman's own last "Error:" line if it has one (not the
    retries before it), with up to lines more after it (pasta's reason follows "pasta failed with exit code 1:")."""
    said = [line.strip() for line in text.strip().splitlines() if line.strip()]
    errors = [i for i, line in enumerate(said) if line.startswith("Error: ")]
    return " ".join(said[errors[-1] : errors[-1] + 1 + lines] if errors else said[-lines:])


def run(cmd: list[str], what: str, **kwargs) -> subprocess.CompletedProcess[str]:
    """cmd (podman …); PodmanError with podman's message if it fails. what: what it does, for the message."""
    r = subprocess.run(cmd, capture_output=True, text=True, **kwargs)
    if r.returncode != 0:
        raise PodmanError(f"{what} failed (podman exit status {r.returncode}): {message(r.stderr or r.stdout)}")
    return r


def start(cmd: list[str], jobdir: Path, stream: IO[str] | None) -> subprocess.Popen:
    """A container that runs ansible-runner: its output to stream (or nowhere; the events are the output), podman's
    stderr to the job directory's STDERR file for failure()."""
    with open(jobdir / STDERR, "wb") as err:
        return subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE if stream is not None else subprocess.DEVNULL,
            stderr=err,
            text=stream is not None,
        )


def failure(jobdir: Path, rc: int | None, masker: Masker) -> str | None:
    """Why a container that wrote no result didn't run: podman's message, for its own exit statuses only (the
    container's own output is never an error message). Masked all the same."""
    if rc not in PODMAN_FAILED:
        return None
    try:
        with open(jobdir / STDERR, "rb") as f:
            f.seek(max(0, f.seek(0, os.SEEK_END) - TAIL_BYTES))
            said = message(f.read().decode(errors="replace"))
    except OSError:
        return None
    if not said:
        return None
    return f"the container didn't run (podman exit status {rc}): {masker.text(said)}"
