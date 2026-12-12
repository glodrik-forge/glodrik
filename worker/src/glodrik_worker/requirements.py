# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A test run's requirements files (docs: design/cli-and-test-runs.md): the working copy's
collections/requirements.yml and roles/requirements.yml, installed before it runs as a project sync installs them
(docs: design/projects.md): with ansible-galaxy, from the organization's Galaxy servers, into .glodrik/collections
and .glodrik/roles, which jobs put first on Ansible's paths (jobdir.content_paths). In the run's own EE, with
network; the job's timeout and a cancel stop it."""

from __future__ import annotations

import os
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Callable

from . import containers
from .jobdir import CONTENT_DIR, EE_ROOT
from .mask import Masker
from .projects import galaxy_env, trusted_ca
from .spec import JobSpec

KINDS = ("collections", "roles")
TIMEOUT = 600  # seconds, when the job has none (or more left)
POLL = 0.25
TRUSTED = "trusted-ca.pem"  # Glodrik's own certificate, in the copy's CONTENT_DIR
# The EE's CAs and Glodrik's certificate as ansible-galaxy's bundle: OpenSSL's default file (none on some
# distributions, which keep theirs in the default directory, still used), then Glodrik's.
WITH_TRUSTED = (
    'f=$(python3 -c "import ssl; print(ssl.get_default_verify_paths().openssl_cafile)" 2>/dev/null || true); '
    '{ if [ -n "$f" ] && [ -f "$f" ]; then cat "$f"; fi; cat "$GLODRIK_TRUSTED"; } > /tmp/glodrik-ca.pem && '
    'SSL_CERT_FILE=/tmp/glodrik-ca.pem REQUESTS_CA_BUNDLE=/tmp/glodrik-ca.pem exec ansible-galaxy "$@"'
)


class RequirementsError(Exception):
    pass


def find(project: Path) -> dict[str, str]:
    """The requirements files in the copy, by kind: their paths relative to it."""
    out = {}
    for kind in KINDS:
        for name in ("requirements.yml", "requirements.yaml"):
            if (project / kind / name).is_file():
                out[kind] = f"{kind}/{name}"
                break
    return out


def install_cmd(
    spec: JobSpec, project: Path, kind: str, path: str, name: str, env: dict[str, str], trusted: bool = False
) -> list[str]:
    """ansible-galaxy in the run's EE with the copy mounted as a job has it; the Galaxy settings by name only,
    their values from podman's environment (so tokens aren't on the command line). trusted: the copy has
    Glodrik's certificate (TRUSTED), which ansible-galaxy trusts besides the EE's CAs."""
    from .containers import podman
    from .runner import EE_USERNS

    target = f"{EE_ROOT}/project/{CONTENT_DIR}/{kind}"
    return [
        podman(),
        "run",
        "--rm",
        "--name",
        name,
        "--pull=never",
        "--userns",
        EE_USERNS,
        "-v",
        f"{project}:{EE_ROOT}/project:Z",
        "-w",
        f"{EE_ROOT}/project",
        *[a for k in sorted(env) for a in ("--env", k)],
        *(["--env", f"GLODRIK_TRUSTED={EE_ROOT}/project/{CONTENT_DIR}/{TRUSTED}"] if trusted else []),
        spec.ee_image,
        *(["sh", "-c", WITH_TRUSTED, "ansible-galaxy"] if trusted else ["ansible-galaxy"]),
        kind[:-1],
        "install",
        "--force",
        "-r",
        path,
        "-p",
        target,
    ]


def install(
    spec: JobSpec, project: Path, canceled: Callable[[], bool] | None = None, started: float | None = None
) -> list[str]:
    """Installs what the copy's requirements files ask for; the kinds installed. Returns early when canceled
    (the job then ends canceled); RequirementsError, masked, when ansible-galaxy fails or takes too long."""
    files = find(project) if spec.install_requirements else {}
    if not files:
        return []
    started = time.monotonic() if started is None else started
    deadline = time.monotonic() + TIMEOUT
    if spec.timeout:
        deadline = min(deadline, started + spec.timeout)
    env = galaxy_env(spec.galaxy)
    trusted = trusted_ca() if spec.galaxy else None
    if trusted is not None:
        (project / CONTENT_DIR).mkdir(exist_ok=True)
        (project / CONTENT_DIR / TRUSTED).write_text(trusted)
    masker = Masker(spec.secrets(), spec.mask_patterns)
    done: list[str] = []
    for kind, path in files.items():
        name = f"glodrik-job-{spec.job_id}-requirements"
        with tempfile.TemporaryFile("w+") as log:
            proc = subprocess.Popen(
                install_cmd(spec, project, kind, path, name, env, trusted is not None),
                env={**os.environ, **env},
                stdout=log,
                stderr=subprocess.STDOUT,
                text=True,
            )
            stopped = _wait(proc, name, deadline, canceled)
            log.seek(0)
            output = log.read()
        if stopped == "canceled":
            return done
        if stopped == "timeout":
            limit = "the job's timeout" if spec.timeout and deadline == started + spec.timeout else f"{TIMEOUT} s"
            raise RequirementsError(f"installing {path} took longer than {limit}")
        if proc.returncode != 0:
            raise RequirementsError(masker.text(f"installing {path} failed: {containers.message(output)}"))
        done.append(kind)
    return done


def _wait(proc: subprocess.Popen, name: str, deadline: float, canceled: Callable[[], bool] | None) -> str | None:
    """Waits for ansible-galaxy; stops its container past the deadline or when the job is canceled (asked at most
    once a second). None, "timeout" or "canceled"."""
    from .containers import podman

    last_check = float("-inf")
    try:
        while proc.poll() is None:
            now = time.monotonic()
            stopped = None
            if now > deadline:
                stopped = "timeout"
            elif canceled is not None and now - last_check >= 1:
                last_check = now
                try:
                    stopped = "canceled" if canceled() else None
                except Exception:  # noqa: BLE001, S110 - Valkey away: asked again in a second
                    pass
            if stopped:
                subprocess.run([podman(), "rm", "-f", "-t", "5", name], capture_output=True)
                try:
                    proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    pass  # killed below
                return stopped
            time.sleep(POLL)
        return None
    finally:
        if proc.poll() is None:
            proc.kill()
