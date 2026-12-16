# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ansible Vault in jobs (docs: design/vault.md): what a project's vaulted content decrypts to, for masking.

A playbook can print a vaulted variable (`debug: var=db_password`); Ansible doesn't hide it. So before the
playbook, if the project holds vaulted content, scripts/vault_scan.py decrypts it in the job's EE with
Ansible's own code, the job's vault passwords and those the project's ansible.cfg names, and every value it
decrypts to is masked in the job's output like a credential's secret (mask.py).

As all masking, a safety net: a playbook that transforms a value (reverses it, splits it) still shows it, and
values shorter than MIN_VALUE aren't masked (they'd hide other text everywhere).

An inventory sync scans the same way before ansible-inventory runs, and afterwards seals what it wrote: the values
of whole encrypted vars files, which ansible-inventory writes in plain text, are encrypted again (seal).
"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass, field, replace
from importlib import resources
from pathlib import Path

from . import containers
from .containers import Container
from .jobdir import CONTENT_DIR, EE_ROOT
from .spec import InventorySyncSpec, JobSpec

SCAN = resources.files(__package__).joinpath("scripts", "vault_scan.py")
MARKER = b"$ANSIBLE_VAULT;"
MIN_VALUE = 6  # shorter decrypted values aren't masked
MAX_FILE = 10 * 1024 * 1024  # larger files aren't read for vaulted content
SKIP_DIRS = {".git"}
# In the collections and roles installed from the requirements files: what no playbook loads (their test data has
# vaulted values of its own).
SKIP_INSTALLED = {"tests", "docs", "molecule"}
# Inline values count only in the files Ansible reads them from: YAML and JSON (vars files may have no extension).
# Elsewhere ($ANSIBLE_VAULT in a plugin's docs, a README) they're examples Ansible never decrypts.
INLINE_SUFFIXES = {"", ".yml", ".yaml", ".json"}
INVENTORY = "../inventory/hosts.json"  # the job's inventory, as a path the scan reads
LISTED = 5  # files named in the warning
TIMEOUT = 300


class VaultScanError(Exception):
    pass


@dataclass
class Scan:
    values: list[str] = field(default_factory=list)
    failed: int = 0  # vaulted values no password opened
    files: int = 0  # files with vaulted content
    unopened: dict[str, int] = field(default_factory=dict)  # those values by file


def unopened_warning(found: Scan, whose: str) -> str | None:
    """The warning for vaulted values no vault password of the job or sync (whose: "job's", "sync's") opens, naming
    their files; None if there are none."""
    if not found.failed:
        return None
    names = [
        ("the inventory" if name == INVENTORY else name) + (f" ({n})" if n > 1 else "")
        for name, n in sorted(found.unopened.items())
    ]
    where = ", ".join(names[:LISTED]) + (f" and {len(names) - LISTED} more files" if len(names) > LISTED else "")
    return (
        f"{found.failed} vaulted value(s) don't open with the {whose} vault credentials"
        + (f", in {where}" if where else "")
        + ": Ansible fails where it needs one of them"
    )


def vaulted_files(project: Path) -> list[str]:
    """The project's files (relative paths) with vaulted content: whole encrypted files of any kind, inline values
    in YAML and JSON files. In the installed collections and roles, not their tests and docs."""
    out = []
    installed = project / CONTENT_DIR
    for dirpath, dirnames, filenames in os.walk(project):
        skip = SKIP_DIRS | (SKIP_INSTALLED if Path(dirpath).is_relative_to(installed) else set())
        dirnames[:] = sorted(d for d in dirnames if d not in skip)
        for name in sorted(filenames):
            path = Path(dirpath) / name
            try:
                if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_FILE:
                    continue
                data = path.read_bytes()
                whole = data.lstrip().startswith(MARKER)
                if whole or (path.suffix.lower() in INLINE_SUFFIXES and MARKER in data):
                    out.append(path.relative_to(project).as_posix())
            except OSError:
                continue
    return sorted(out)


def with_ansible_python(ee: Container, script: str) -> Container:
    """script in the EE (ee: with stdin, without a command), with Ansible's Python (ansible-playbook's
    interpreter: an EE's python3 may be another one)."""
    return replace(ee, command=("sh", "-c", f'exec $(sed -n "1s/^#!//p" "$(command -v ansible-playbook)") {script}'))


def scan_cmd(ee: Container) -> Container:
    """The scan in the EE."""
    return with_ansible_python(ee, f"{EE_ROOT}/bin/glodrik-vault-scan")


def scan(
    spec: JobSpec | InventorySyncSpec, eedir: Path, ee: Container, session: containers.Session = containers.session
) -> Scan:
    """What the vaulted content of the project and of a playbook job's inventory (inline values of inventory sources,
    encrypted again by their syncs) decrypts to; nothing (and no container) without any. ee: as for scan_cmd, with
    the EE directory mounted at EE_ROOT and the project as the working directory; session: where it runs."""
    files = vaulted_files(eedir / "project")
    inventory = eedir / "inventory" / "hosts.json"
    if inventory.is_file() and MARKER in inventory.read_bytes():
        files.append(INVENTORY)
    if not files:
        return Scan()
    out = _run(spec, eedir, ee, {"files": files}, "the vaulted content couldn't be read in the EE to mask it", session)
    values = [v for v in out["values"] if isinstance(v, str) and len(v) >= MIN_VALUE]
    unopened = out.get("unopened")
    if not isinstance(unopened, dict):
        unopened = {}
    return Scan(
        values=values,
        failed=int(out.get("failed") or 0),
        files=len(files),
        unopened={str(k): int(v) for k, v in unopened.items()},
    )


def seal(spec: InventorySyncSpec, eedir: Path, ee: Container, inventory: str) -> int:
    """Encrypts again the variables of the inventory ansible-inventory wrote (inventory: its path in the EE) that
    came from whole encrypted files (scripts/vault_scan.py); how many. Nothing without vaulted content."""
    files = vaulted_files(eedir / "project")
    if not files:
        return 0
    out = _run(
        spec,
        eedir,
        ee,
        {"files": files, "seal": inventory},
        "the vaulted variables couldn't be encrypted again in the EE",
    )
    return int(out.get("sealed") or 0)


def _run(
    spec: JobSpec | InventorySyncSpec,
    eedir: Path,
    ee: Container,
    request: dict,
    failure: str,
    session: containers.Session = containers.session,
) -> dict:
    (eedir / "bin" / "glodrik-vault-scan").write_bytes(SCAN.read_bytes())
    request = {"ids": [[v.id, f"{EE_ROOT}/vault/{i}"] for i, v in enumerate(spec.vaults)], **request}
    try:
        with session(scan_cmd(ee)) as cmd:
            r = subprocess.run(cmd, input=json.dumps(request), capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        raise VaultScanError(f"reading the vaulted content took longer than {TIMEOUT} seconds") from None
    try:
        out = json.loads(r.stdout.strip().splitlines()[-1]) if r.returncode == 0 else None
    except ValueError, IndexError:
        out = None
    if not isinstance(out, dict) or not isinstance(out.get("values"), list):
        raise VaultScanError(f"{failure}: {containers.message(r.stderr or r.stdout)}")
    return out
