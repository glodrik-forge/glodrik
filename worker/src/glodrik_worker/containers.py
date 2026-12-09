# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How the worker runs podman: the command (GLODRIK_PODMAN), and podman's own message when a container doesn't
start, for the job's error.

A container that runs ansible-runner writes its result to its artifacts; when podman fails before that (no image,
no storage, a user namespace it can't set up: exit status 125 to 127), podman's message on stderr is the only
explanation. It goes to a file in the job's directory, outside every container's mounts, and the job's error
takes its last lines.
"""

from __future__ import annotations

import os
import subprocess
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
