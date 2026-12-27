# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Variable previews: what a template's playbook gives
one host's plays, worked out by Ansible in the template's EE, without network and without running a task.

The EE directory is the job's (jobdir.render_ee: the template's commit, its inventory, extra variables and vault
passwords; no SSH keys or passwords: no connection is made), then scripts/vars_preview.py runs in it with
Ansible's Python. Its answer is masked like a job's output (mask.py): the credentials' secrets and the
installation's masking patterns.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from importlib import resources
from pathlib import Path
from typing import Callable

from . import containers, runner
from . import images as images_mod
from . import vault as vault_mod
from .containers import Container
from .jobdir import EE_ROOT, render_ee
from .mask import MASK, NOT_SECRET, SECRET_NAME, Masker
from .spec import JobSpec, host_groups

SCRIPT = resources.files(__package__).joinpath("scripts", "vars_preview.py")
TIMEOUT = 300
MAX_RESULT = 5 * 1024 * 1024  # bytes of the script's answer


class PreviewError(Exception):
    pass


def preview_cmd(ee: Container) -> Container:
    """The script in the EE (ee: with stdin), with ansible-playbook's interpreter, as the vault scan."""
    return vault_mod.with_ansible_python(ee, f"{EE_ROOT}/bin/glodrik-vars-preview")


def _masked(v, masker: Masker, secret: bool):
    """A variable's value masked: whole strings if its name is a secret's (as in a job's output), the credentials'
    secrets and the masking patterns anywhere; vault ciphertext stays (it's what the project holds)."""
    if isinstance(v, dict) and set(v) == {"__ansible_vault"}:
        return v
    if isinstance(v, str):
        return MASK if secret and v.strip().lower() not in NOT_SECRET and set(v) != {"*"} else masker.text(v)
    if isinstance(v, list):
        return [_masked(x, masker, secret) for x in v]
    if isinstance(v, dict):
        return {
            masker.text(str(k)): _masked(x, masker, secret or bool(SECRET_NAME.match(str(k)))) for k, x in v.items()
        }
    return v


def mask(out: dict, masker: Masker) -> dict:
    """The script's answer masked (_masked), each variable by its name."""
    for play in out.get("plays") or []:
        for name, var in (play.get("vars") or {}).items():
            secret = bool(SECRET_NAME.match(name))
            var["value"] = _masked(var.get("value"), masker, secret)
            for r in var.get("replaced") or []:
                r["value"] = _masked(r.get("value"), masker, secret)
        play["name"] = masker.text(play.get("name") or "")
        if play.get("error"):
            play["error"] = masker.text(play["error"])
    if out.get("error"):
        out["error"] = masker.text(out["error"])
    return out


def _with_source(where: str, source: str | None) -> str:
    return f"{where} ({source})" if source else where


def connection(spec: JobSpec, host: str) -> dict:
    """The credential and gateway jobs give the host (spec.resolve), by id, and where they come from: "host",
    "group <name>", for a gateway the inventory's ("inventory"), for a credential the job's default ("inventory",
    "template", "team", "organization"); an inventory source's adds it: "host (source <name>)"."""
    out: dict = {"credential": None, "gateway": None}
    h = spec.hosts.get(host)
    if h is None:
        return out
    for kind in ("credential", "gateway"):
        if getattr(h, kind):
            out[kind] = {"id": getattr(h, kind), "from": _with_source("host", getattr(h, f"{kind}_from"))}
            continue
        for g in reversed(host_groups(spec, host)):  # the last in Ansible's order wins
            if getattr(g, kind):
                out[kind] = {
                    "id": getattr(g, kind),
                    "from": _with_source(f"group {g.name}", getattr(g, f"{kind}_from")),
                }
                break
    if out["gateway"] is None and spec.inventory_gateway:
        out["gateway"] = {"id": spec.inventory_gateway, "from": _with_source("inventory", spec.inventory_gateway_from)}
    if out["credential"] is None and spec.default_credential:
        out["credential"] = {"id": spec.default_credential, "from": spec.default_credential_from or "template"}
    return out


def run_preview(
    spec: JobSpec, host: str, on_copy: Callable[..., None] | None = None, archive: runner.Archive | None = None
) -> dict:
    """The script's answer for host (vars_preview.py's format), masked; PreviewError when there's none."""
    workdir = runner.job_root() / f"preview-{spec.job_id}"
    workdir.mkdir(mode=0o700, parents=True)
    eedir = workdir / "ee"
    try:
        images_mod.ensure(spec.ee_image, spec.ee_pull, spec.ee_registry, workdir)
        images_mod.prepare(spec.ee_image, runner.EE_UID)
        warnings: list[str] = []
        fill = None
        if spec.project_dir is None:

            def fill(dest: Path) -> None:
                runner.fetch_commit(spec, dest, on_copy, warnings, archive=archive)

        render_ee(spec, eedir, fill)
        (eedir / "bin" / "glodrik-vars-preview").write_bytes(SCRIPT.read_bytes())
        request = {
            "root": EE_ROOT,
            "playbook": spec.playbook,
            "host": host,
            "limit": spec.limit,
            "ids": [[v.id, f"{EE_ROOT}/vault/{i}"] for i, v in enumerate(spec.vaults)],
        }
        try:
            with containers.session(preview_cmd(runner._in_ee(spec, eedir, stdin=True))) as cmd:
                r = subprocess.run(cmd, input=json.dumps(request), capture_output=True, text=True, timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            raise PreviewError(f"Ansible took longer than {TIMEOUT} seconds") from None
        masker = Masker(spec.secrets(), spec.mask_patterns)
        lines = r.stdout.strip().splitlines()
        try:
            out = json.loads(lines[-1]) if r.returncode == 0 and lines and len(lines[-1]) <= MAX_RESULT else None
        except ValueError:
            out = None
        if not isinstance(out, dict) or not isinstance(out.get("plays"), list):
            why = containers.message(r.stderr or r.stdout)
            raise PreviewError(masker.text(f"Ansible's variables couldn't be worked out in the EE: {why}"))
        out = mask(out, masker)
        out["warnings"] = [masker.text(w) for w in warnings]
        out["connection"] = connection(spec, host)
        return out
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
