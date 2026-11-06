"""Run a job: work out its scope, start its broker, run the EE, clean up.

Each job runs two rootless containers:

- broker (UID 65532, Hummingbird's container user): holds the SSH
  credentials of the hosts in scope and the job's gateway certificate, and
  keeps one master connection per host.
- EE (UID 1000 in AAP EEs): runs ansible-runner. No SSH credentials. It
  reuses the broker's masters through the shared directory, mounted
  read-only, and joins the broker's network namespace.

An OpenSSH master only serves clients with its own kernel UID. Each container
gets its own user namespace (--userns=keep-id) that maps its user to the same
host user, so the UIDs match although they differ inside the containers. A
podman pod can't do this, because all its containers share one user
namespace. Both share one SELinux level so the EE can reach the sockets.
They share nothing else: not the PID namespace, so the EE can't see or trace
the broker's processes, and not their file systems.
"""

from __future__ import annotations

import json
import os
import random
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from . import scope as scope_mod
from .issuer import CertificateIssuer, issuer_from_env, new_key_pair
from .jobdir import (BROKER_ROOT, EE_ROOT, SHARED_ROOT, gateway_destinations, render_broker,
                     render_ee, write_scoped_inventory)
from .spec import JobSpec

EE_UID = int(os.environ.get("SINDRI_EE_UID", "1000"))
BROKER_UID = 65532
EE_USERNS = f"keep-id:uid={EE_UID},gid={EE_UID}"
BROKER_USERNS = f"keep-id:uid={BROKER_UID},gid={BROKER_UID}"
BROKER_READY_TIMEOUT = 120


def podman() -> str:
    return os.environ.get("SINDRI_PODMAN", "podman")


def broker_image() -> str:
    return os.environ.get("SINDRI_BROKER_IMAGE", "localhost/sindri-broker:latest")


def job_root() -> Path:
    if root := os.environ.get("SINDRI_JOB_ROOT"):
        return Path(root)
    # /run/user/<uid> is a tmpfs, so secrets never reach disk.
    return Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "sindri" / "jobs"


@dataclass
class JobResult:
    rc: int
    status: str
    events: list[dict]
    ee_digest: str | None
    scope: list[str]
    broker_status: dict


def _label() -> str:
    a, b = sorted(random.sample(range(1024), 2))
    return f"label=level:s0:c{a},c{b}"


def list_hosts_cmd(spec: JobSpec, eedir: Path) -> list[str]:
    cmd = [
        podman(), "run", "--rm", "--network", "none", "--pull=never", "--userns", EE_USERNS,
        "-v", f"{eedir}:{EE_ROOT}:Z", "-w", f"{EE_ROOT}/project",
        spec.ee_image, "ansible-playbook", "--list-hosts",
        "-i", f"{EE_ROOT}/inventory/hosts.json", "-e", f"@{EE_ROOT}/env/extravars",
    ]
    if spec.limit:
        cmd += ["--limit", spec.limit]
    return cmd + [spec.playbook]


def image_digest(image: str) -> str | None:
    r = subprocess.run([podman(), "image", "inspect", "--format", "{{.Digest}}", image],
                       capture_output=True, text=True)
    return (r.stdout.strip() or None) if r.returncode == 0 else None


def collect_events(eedir: Path, ident: str) -> list[dict]:
    events_dir = eedir / "artifacts" / ident / "job_events"
    if not events_dir.is_dir():
        return []
    events = [json.loads(p.read_text()) for p in events_dir.glob("*.json")]
    return sorted(events, key=lambda e: e.get("counter", 0))


def wait_for_broker(broker: str, shared: Path) -> dict:
    deadline = time.monotonic() + BROKER_READY_TIMEOUT
    status: dict = {}
    while time.monotonic() < deadline:
        try:
            status = json.loads((shared / "status.json").read_text())
        except (OSError, ValueError):
            status = {}
        if status.get("ready"):
            return status
        state = subprocess.run([podman(), "inspect", "--format", "{{.State.Running}}", broker],
                               capture_output=True, text=True).stdout.strip()
        if state != "true":
            logs = subprocess.run([podman(), "logs", broker], capture_output=True, text=True)
            raise RuntimeError(f"broker exited:\n{logs.stdout[-2000:]}{logs.stderr[-2000:]}")
        time.sleep(0.2)
    raise RuntimeError(f"broker not ready after {BROKER_READY_TIMEOUT}s: {status}")


def run(spec: JobSpec, keep_jobdir: bool = False, stream=None,
        issuer: CertificateIssuer | None = None) -> JobResult:
    root = job_root()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    jobdir = root / spec.job_id
    jobdir.mkdir(mode=0o700)
    eedir, brokerdir, shared = jobdir / "ee", jobdir / "broker", jobdir / "shared"
    broker = f"sindri-job-{spec.job_id}-broker"
    ee = f"sindri-job-{spec.job_id}-ee"
    label = _label()
    try:
        # 1. EE directory without secrets, then the scope from the EE itself.
        render_ee(spec, eedir)
        in_scope = scope_mod.compute(spec, list_hosts_cmd(spec, eedir))
        write_scoped_inventory(spec, eedir, in_scope)

        # 2. Broker directory with the credentials of hosts in scope, and the
        #    gateway certificate allowing exactly their addresses.
        gw_pub = render_broker(spec, brokerdir, in_scope)
        new_key_pair(gw_pub.with_suffix(""))
        cert = (issuer or issuer_from_env()).sign(gw_pub, spec.job_id, gateway_destinations(spec, in_scope))
        cert.chmod(0o600)
        shared.mkdir(mode=0o700)

        # 3. Broker, then the EE in the broker's network namespace.
        subprocess.run([podman(), "run", "-d", "--name", broker, "--pull=never",
                        "--userns", BROKER_USERNS, "--user", f"{BROKER_UID}:{BROKER_UID}",
                        "--security-opt", label,
                        "-v", f"{brokerdir}:{BROKER_ROOT}:Z", "-v", f"{shared}:{SHARED_ROOT}:Z",
                        broker_image()], check=True, capture_output=True)
        broker_status = wait_for_broker(broker, shared)

        proc = subprocess.run(
            [podman(), "run", "--rm", "--name", ee, "--pull=never",
             "--network", f"container:{broker}", "--userns", EE_USERNS,
             "--security-opt", label,
             "-v", f"{eedir}:{EE_ROOT}:Z", "-v", f"{shared}:{SHARED_ROOT}:ro,Z",
             "--env", "ANSIBLE_FORCE_COLOR=0",
             spec.ee_image, "ansible-runner", "run", EE_ROOT,
             "--ident", spec.job_id, "--playbook", spec.playbook,
             *(["--limit", spec.limit] if spec.limit else [])],
            stdout=stream, stderr=subprocess.STDOUT)

        artifacts = eedir / "artifacts" / spec.job_id
        status_file, rc_file = artifacts / "status", artifacts / "rc"
        status = status_file.read_text().strip() if status_file.exists() else "error"
        rc = int(rc_file.read_text().strip()) if rc_file.exists() else proc.returncode or 1
        return JobResult(rc=rc, status=status, events=collect_events(eedir, spec.job_id),
                         ee_digest=image_digest(spec.ee_image), scope=sorted(in_scope),
                         broker_status=broker_status)
    finally:
        subprocess.run([podman(), "rm", "-f", "-t", "5", ee, broker], capture_output=True)
        if not keep_jobdir:
            shutil.rmtree(jobdir, ignore_errors=True)
