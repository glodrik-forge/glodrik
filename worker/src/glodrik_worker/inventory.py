# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Inventory source syncs.

A sync runs Glodrik's own playbook (playbooks/inventory.yml) with ansible-runner in the source's EE
(GLODRIK_MANAGEMENT_EE unless the source names another), with network but without a broker: it talks to APIs,
not hosts. The playbook runs `ansible-inventory -i <path> --list --export` in the project's commit. That
runs code from the repository (inventory scripts, plugins of the project's own), as a playbook job of the
same project would.

The source credentials' variables, their files, the proxy and the CAs reach ansible-inventory only: they're
written to the job's tmpfs directory and set on that one task. So do the vault passwords, one --vault-id each:
as for a playbook job, the project's vaulted content is scanned first and what it
decrypts to masked, and the values of whole encrypted vars files, which ansible-inventory writes in plain text,
are encrypted again before anything leaves the EE directory (vault.seal). The result goes to the API as JSON,
which applies it; a sync that fails changes nothing.
"""

from __future__ import annotations

import json
import re
import shutil
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

from . import containers, images, projects
from . import vault as vault_mod
from .containers import Container, Mount
from .jobdir import EE_ROOT, callbacks_env, content_paths, vault_args, write_vaults
from .mask import Masker
from .projects import _write, proxy_url
from .spec import InventorySyncSpec

PLAYBOOK = resources.files(__package__).joinpath("playbooks", "inventory.yml")
PLAYBOOK_NAME = "glodrik-inventory.yml"  # in /runner/bin, outside the project
# Renders the addresses and ports that are templates, after ansible-inventory (the playbook runs it).
ADDRESSES = resources.files(__package__).joinpath("scripts", "inventory_addresses.py")
ADDRESSES_NAME = "glodrik-addresses"
MAX_INVENTORY = 64 * 1024 * 1024  # bytes of JSON
OUTPUT = f"{EE_ROOT}/out/inventory.json"


# Messages of ansible-inventory and the plugins, first match wins: the reason a failed sync shows in lists.
# Only these fixed phrases are reported, never output text.
FAILURE_REASONS = [
    (
        re.compile(
            r"Failed to load inventory plugin|Invalid plugin name|couldn't resolve module|"
            r"No module named|unknown plugin",
            re.I,
        ),
        "Plugin or Python library missing in the EE",
    ),
    (
        re.compile(r"\b401\b|\b403\b|Unauthorized|Forbidden|Invalid token|Authentication failed", re.I),
        "Authentication failed",
    ),
    (re.compile(r"Proxy Authentication Required|\b407\b"), "Proxy authentication failed"),
    (
        re.compile(
            r"SSL certificate problem|certificate verify failed|CERTIFICATE_VERIFY_FAILED|"
            r"unable to get local issuer certificate",
            re.I,
        ),
        "Certificate not trusted",
    ),
    (
        re.compile(
            r"Could not resolve|Name or service not known|Temporary failure in name resolution|"
            r"nodename nor servname"
        ),
        "Host not found",
    ),
    (
        re.compile(
            r"Connection refused|Connection timed out|Failed to connect|No route to host|"
            r"Network is unreachable|Connection reset|Max retries exceeded",
            re.I,
        ),
        "Connection failed",
    ),
    (
        re.compile(r"No setting was provided for required configuration"),
        "A required plugin setting is missing (a credential?)",
    ),
    (
        re.compile(r"failed to parse|Unable to parse|declined parsing|Completely failed", re.I),
        "The inventory didn't parse",
    ),
]


def failure_reason(events: list[dict]) -> str | None:
    """A short reason for a failed sync from its failed task."""
    for ev in events:
        if ev.get("event") not in ("runner_on_failed", "runner_on_unreachable"):
            continue
        data = ev.get("event_data") or {}
        res = data.get("res") or {}
        text = "\n".join(str(res.get(k) or "") for k in ("msg", "stderr", "stdout", "module_stderr"))
        for pattern, reason in FAILURE_REASONS:
            if pattern.search(text):
                return reason
        task = str(data.get("task") or "")
        return f"Failed at: {task[:200]}" if task else None
    return None


SKIPPED = re.compile(r"Unable to parse\s+(\S.*?)\s+as an inventory\s+source", re.S)
MAX_SKIPPED_SHOWN = 10


def skipped_files(events: list[dict]) -> list[str]:
    """The project's files ansible-inventory couldn't read and left out, from the warnings of its task."""
    found: dict[str, None] = {}
    for ev in events:
        data = ev.get("event_data") or {}
        if ev.get("event") == "runner_on_ok" and data.get("task") == "Read the inventory":
            for path in SKIPPED.findall(str((data.get("res") or {}).get("stderr") or "")):
                # Older Ansible wraps the line, also inside a path.
                found[re.sub(r"\s*\n\s*", "", path).removeprefix(f"{EE_ROOT}/project/")] = None
    return list(found)


def skipped_warning(files: list[str]) -> str:
    names = ", ".join(f[:100] for f in files[:MAX_SKIPPED_SHOWN])
    more = f" and {len(files) - MAX_SKIPPED_SHOWN} more" if len(files) > MAX_SKIPPED_SHOWN else ""
    return f"Not read as an inventory: {names}{more}"


@dataclass
class InventorySyncResult:
    rc: int
    status: str
    ee_digest: str | None
    inventory: dict | None = None
    error: str | None = None
    warnings: list[str] = field(default_factory=list)
    partial: bool = False  # files were left out


def ee_image(spec: InventorySyncSpec) -> str:
    return spec.ee_image or projects.management_ee()


def environment(spec: InventorySyncSpec, project: Path) -> dict[str, str]:
    """ansible-inventory's environment: the credentials' variables and files, the proxy, the CAs, where
    the project's installed collections are, and failing if nothing parses."""
    env = {**content_paths(project), **spec.environment}
    for name in spec.files:
        env[name] = f"{EE_ROOT}/secrets/file-{name}"
    if spec.proxy is not None:
        env["https_proxy"] = env["http_proxy"] = env["HTTPS_PROXY"] = env["HTTP_PROXY"] = proxy_url(spec.proxy)
    if spec.ca_certificates is not None:
        env["SSL_CERT_FILE"] = env["REQUESTS_CA_BUNDLE"] = f"{EE_ROOT}/files/ca-bundle.pem"
    env["ANSIBLE_INVENTORY_UNPARSED_FAILED"] = "True"
    # One of several files not parsing is a warning (skipped_files).
    env["ANSIBLE_FORCE_COLOR"] = "0"
    return env


def render(spec: InventorySyncSpec, eedir: Path, fill_project: Callable[[Path], None]) -> None:
    """ansible-runner's private data dir: the project, the playbook, extra vars and the secrets."""
    eedir.mkdir(mode=0o700)
    for sub in ("env", "bin", "secrets", "files", "out"):
        (eedir / sub).mkdir(mode=0o700)
    if spec.source_file is not None:
        (eedir / "project").mkdir(mode=0o700)
        _write(eedir / "project" / spec.source_file["name"], spec.source_file["content"])
    elif spec.project_dir is not None:
        shutil.copytree(spec.project_dir, eedir / "project", symlinks=True)
    else:
        fill_project(eedir / "project")
    if not (eedir / "project" / spec.path).exists():
        where = f"commit {spec.project_revision[:12]}" if spec.project_revision else "the project"
        raise FileNotFoundError(f"{spec.path} isn't in {where}")
    _write(eedir / "bin" / PLAYBOOK_NAME, PLAYBOOK.read_text())
    _write(eedir / "bin" / ADDRESSES_NAME, ADDRESSES.read_text())
    for name, content in spec.files.items():
        _write(eedir / "secrets" / f"file-{name}", content)
    if spec.ca_certificates is not None:
        _write(eedir / "files" / "source-ca.pem", spec.ca_certificates)
    _write(eedir / "secrets" / "environment.json", json.dumps(environment(spec, eedir / "project")))
    write_vaults(eedir, spec.vaults)
    argv = [
        "ansible-inventory",
        "-i",
        spec.path,
        "--list",
        "--export",
        "--output",
        OUTPUT,
        *vault_args(spec.vaults),
        # One argument: a pattern such as "!web" or "-x" stays the value.
        *([f"--limit={spec.limit}"] if spec.limit else []),
        *([f"-{'v' * spec.verbosity}"] if spec.verbosity else []),
    ]
    _write(
        eedir / "env" / "extravars",
        json.dumps(
            {
                "glodrik_inventory_argv": argv,
                "glodrik_addresses": {
                    "script": f"{EE_ROOT}/bin/{ADDRESSES_NAME}",
                    "request": {"inventory": OUTPUT, "source": spec.path, "ids": vault_args(spec.vaults)[1::2]},
                },
                "glodrik_ca": spec.ca_certificates is not None,
                "glodrik_job_id": spec.job_id,
            }
        ),
    )
    _write(
        eedir / "env" / "envvars",
        json.dumps(
            {"ANSIBLE_FORCE_COLOR": "0", "ANSIBLE_LOCALHOST_WARNING": "False", **callbacks_env(eedir / "project")}
        ),
    )


def own_image(spec: InventorySyncSpec) -> bool:
    """The source's EE was pulled as its policy says (runner.run_inventory_sync); the management EE comes back when
    missing."""
    return not spec.ee_image


def command(spec: InventorySyncSpec, eedir: Path, ee_uid: int) -> Container:
    return Container(
        ee_image(spec),
        ("ansible-runner", "run", EE_ROOT, "--ident", spec.job_id, "--playbook", f"{EE_ROOT}/bin/{PLAYBOOK_NAME}"),
        name=f"glodrik-job-{spec.job_id}-inventory",
        uid=ee_uid,
        own_image=own_image(spec),
        pull=spec.ee_pull,
        registry=spec.ee_registry,
        mounts=(Mount(eedir, EE_ROOT),),
        follow=(f"{EE_ROOT}/artifacts",),
    )


def ee_cmd(spec: InventorySyncSpec, eedir: Path, ee_uid: int) -> Container:
    """A short run in the source's EE, as vault.scan_cmd needs it: no network, the project as the working directory."""
    return Container(
        ee_image(spec),
        uid=ee_uid,
        stdin=True,
        network=containers.NO_NETWORK,
        own_image=own_image(spec),
        pull=spec.ee_pull,
        registry=spec.ee_registry,
        mounts=(Mount(eedir, EE_ROOT),),
        workdir=f"{EE_ROOT}/project",
    )


def read_result(path: Path) -> tuple[dict | None, str | None]:
    """The inventory ansible-inventory wrote, or why there's none."""
    try:
        size = path.stat().st_size
    except OSError:
        return None, "The sync didn't write an inventory"
    if size > MAX_INVENTORY:
        return None, f"The inventory is larger than {MAX_INVENTORY // 1024 // 1024} MiB"
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError) as e:
        return None, f"The inventory isn't JSON: {e}"[:500]
    if not isinstance(data, dict):
        return None, "The inventory isn't a JSON object"
    return data, None


def run(
    spec: InventorySyncSpec,
    jobdir: Path,
    ee_uid: int,
    fill_project: Callable[[Path], None],
    stream=None,
    on_event: Callable[[dict], None] | None = None,
    canceled: Callable[[], bool] | None = None,
) -> InventorySyncResult:
    from .runner import EventFollower, Stopper, _copy_masked

    eedir = jobdir / "ee"
    render(spec, eedir, fill_project)
    vaulted = vault_mod.scan(spec, eedir, ee_cmd(spec, eedir, ee_uid))
    warnings = []
    if spec.vaults and (unopened := vault_mod.unopened_warning(vaulted, "sync's")):
        warnings.append(unopened)
    masker = Masker(spec.secrets() + vaulted.values, spec.mask_patterns)
    follower = EventFollower(eedir / "artifacts" / spec.job_id / "job_events", on_event, masker)
    stopper = Stopper(f"glodrik-job-{spec.job_id}-inventory", spec.timeout, canceled, grace=5)
    if stopper.asked():
        return InventorySyncResult(rc=1, status="canceled", ee_digest=None)
    proc = containers.start(command(spec, eedir, ee_uid), jobdir, stream)
    copier = None
    if stream is not None:
        copier = threading.Thread(target=_copy_masked, args=(proc.stdout, stream, masker), daemon=True)
        copier.start()
    try:
        while proc.poll() is None:
            follower.poll()
            stopper.check()
            projects.proc_wait(proc)
    finally:
        if proc.poll() is None:
            proc.kill()
    follower.poll()
    if copier is not None:
        copier.join(timeout=5)

    artifacts = eedir / "artifacts" / spec.job_id
    status_file, rc_file = artifacts / "status", artifacts / "rc"
    status = status_file.read_text().strip() if status_file.exists() else "error"
    rc = int(rc_file.read_text().strip()) if rc_file.exists() else proc.returncode or 1
    digest = images.digest(ee_image(spec))
    if stopper.reason is not None:
        status, rc = stopper.status(status, rc)
        return InventorySyncResult(rc=rc, status=status, ee_digest=digest, error=stopper.error(spec.timeout))
    if status != "successful":
        why = (
            failure_reason(follower.events)
            if status_file.exists()
            else containers.failure(jobdir, proc.returncode, masker)
        )
        return InventorySyncResult(rc=rc, status=status, ee_digest=digest, error=why, warnings=warnings)
    if (eedir / "out" / "inventory.json").exists():
        vault_mod.seal(spec, eedir, ee_cmd(spec, eedir, ee_uid), OUTPUT)
    data, error = read_result(eedir / "out" / "inventory.json")
    if data is None:
        return InventorySyncResult(rc=rc or 1, status="failed", ee_digest=digest, error=error, warnings=warnings)
    # Variables from the source may hold secrets of the credentials (a plugin echoing its token), or values derived
    # from vaulted ones; sealed values are ciphertext.
    if skipped := skipped_files(follower.events):
        warnings.append(skipped_warning(skipped))
    return InventorySyncResult(
        rc=rc,
        status=status,
        ee_digest=digest,
        inventory=masker.value(data),
        warnings=warnings,
        partial=bool(skipped),
    )
