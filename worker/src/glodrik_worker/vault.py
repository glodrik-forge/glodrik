# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ansible Vault in jobs (docs: design/vault.md): what a project's vaulted content decrypts to, for masking.

A playbook can print a vaulted variable (`debug: var=db_password`); Ansible doesn't hide it. So before the
playbook, if the project holds vaulted content, scripts/vault_scan.py decrypts it in the job's EE with
Ansible's own code, the job's vault passwords and those the project's ansible.cfg names, and every value it
decrypts to is masked in the job's output like a credential's secret (mask.py).

As all masking, a safety net: a playbook that transforms a value (reverses it, splits it) still shows it, and
values shorter than MIN_VALUE aren't masked (they'd hide other text everywhere).
"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

from .jobdir import EE_ROOT
from .spec import JobSpec

SCAN = resources.files(__package__).joinpath("scripts", "vault_scan.py")
MARKER = b"$ANSIBLE_VAULT;"
MIN_VALUE = 6  # shorter decrypted values aren't masked
MAX_FILE = 10 * 1024 * 1024  # larger files aren't read for vaulted content
SKIP_DIRS = {".git"}
TIMEOUT = 300


class VaultScanError(Exception):
    pass


@dataclass
class Scan:
    values: list[str] = field(default_factory=list)
    failed: int = 0  # vaulted values no password opened
    files: int = 0  # files with vaulted content


def vaulted_files(project: Path) -> list[str]:
    """The project's files (relative paths) with vaulted content: whole encrypted files and inline values."""
    out = []
    for dirpath, dirnames, filenames in os.walk(project):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            path = Path(dirpath) / name
            try:
                if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_FILE:
                    continue
                if MARKER in path.read_bytes():
                    out.append(path.relative_to(project).as_posix())
            except OSError:
                continue
    return sorted(out)


def scan_cmd(ee: list[str]) -> list[str]:
    """The scan in the EE (ee: podman run -i … image, without a command), with Ansible's Python
    (ansible-playbook's interpreter: an EE's python3 may be another one)."""
    script = f"{EE_ROOT}/bin/glodrik-vault-scan"
    return [*ee, "sh", "-c", f'exec $(sed -n "1s/^#!//p" "$(command -v ansible-playbook)") {script}']


def scan(spec: JobSpec, eedir: Path, ee: list[str]) -> Scan:
    """What the project's vaulted content decrypts to; nothing (and no container) without any. ee: as for
    scan_cmd, with the EE directory mounted at EE_ROOT and the project as the working directory."""
    files = vaulted_files(eedir / "project")
    if not files:
        return Scan()
    (eedir / "bin" / "glodrik-vault-scan").write_bytes(SCAN.read_bytes())
    request = {"ids": [[v.id, f"{EE_ROOT}/vault/{i}"] for i, v in enumerate(spec.vaults)], "files": files}
    try:
        r = subprocess.run(scan_cmd(ee), input=json.dumps(request), capture_output=True, text=True,
                           timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        raise VaultScanError(f"reading the vaulted content took longer than {TIMEOUT} seconds") from None
    try:
        out = json.loads(r.stdout.strip().splitlines()[-1]) if r.returncode == 0 else None
    except (ValueError, IndexError):
        out = None
    if not isinstance(out, dict) or not isinstance(out.get("values"), list):
        tail = (r.stderr or r.stdout).strip().splitlines()[-3:]
        raise VaultScanError("the vaulted content couldn't be read in the EE to mask it: " + " ".join(tail))
    values = [v for v in out["values"] if isinstance(v, str) and len(v) >= MIN_VALUE]
    return Scan(values=values, failed=int(out.get("failed") or 0), files=len(files))
