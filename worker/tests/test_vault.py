# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Vault passwords in jobs and the vault scan (docs: design/vault.md), without an EE: the scan's result is faked
here; deploy/tests/system/test_vault.py runs it in a real one."""

from __future__ import annotations

import json
import stat
import subprocess

import pytest

from glodrik_worker import jobdir, runner, vault
from glodrik_worker.mask import Masker
from glodrik_worker.spec import SpecError
from test_spec_and_jobdir import project, spec

VAULTS = [{"id": "prod", "password": "pw-prod-123"}, {"id": "default", "password": "pw-default-456"}]
BLOB = "$ANSIBLE_VAULT;1.1;AES256\n6162636465\n3031323334\n"


def with_vaults(tmp_path, vaults=VAULTS):
    return spec(lambda d: d.update(project_dir=str(project(tmp_path)), vaults=vaults))


def test_spec_vaults(tmp_path):
    s = with_vaults(tmp_path)
    assert [(v.id, v.password) for v in s.vaults] == [("prod", "pw-prod-123"), ("default", "pw-default-456")]
    assert {"pw-prod-123", "pw-default-456"} <= set(s.secrets())  # the passwords themselves are masked
    assert spec().vaults == []


@pytest.mark.parametrize("vaults", [
    {"id": "x"},
    [{"id": "prod"}],
    [{"id": "prod", "password": ""}],
    [{"id": "a@b", "password": "x"}],  # would split --vault-id
    [{"id": "a b", "password": "x"}],
    [{"id": "prod", "password": "x"}, {"id": "prod", "password": "y"}],
])
def test_bad_vaults(tmp_path, vaults):
    with pytest.raises(SpecError, match="vault"):
        with_vaults(tmp_path, vaults)


def test_vault_passwords_in_the_ee_directory(tmp_path):
    s = with_vaults(tmp_path)
    out = tmp_path / "ee"
    jobdir.render_ee(s, out)
    assert (out / "vault/0").read_text() == "pw-prod-123" and (out / "vault/1").read_text() == "pw-default-456"
    assert stat.S_IMODE((out / "vault/0").stat().st_mode) == 0o600
    assert stat.S_IMODE((out / "vault").stat().st_mode) == 0o700
    # ansible-runner passes env/cmdline to ansible-playbook; the scope's --list-hosts gets them too.
    assert (out / "env/cmdline").read_text() == \
        "--vault-id prod@/runner/vault/0 --vault-id default@/runner/vault/1"
    cmd = runner.list_hosts_cmd(s, out)
    assert cmd[cmd.index("--vault-id") + 1] == "prod@/runner/vault/0"
    assert "pw-prod-123" not in json.dumps(cmd)


def test_no_vaults_no_files(tmp_path):
    s = spec(lambda d: d.update(project_dir=str(project(tmp_path))))
    out = tmp_path / "ee"
    jobdir.render_ee(s, out)
    assert not (out / "vault").exists() and not (out / "env/cmdline").exists()
    assert "--vault-id" not in runner.list_hosts_cmd(s, out)


def test_vaulted_files(tmp_path):
    p = tmp_path / "p"
    (p / "group_vars/all").mkdir(parents=True)
    (p / "group_vars/all/vault.yml").write_text(BLOB)
    (p / "vars.yml").write_text(f"plain: 1\nsecret: !vault |\n  {BLOB.replace(chr(10), chr(10) + '  ')}")
    (p / "plain.yml").write_text("x: 1\n")
    (p / ".git").mkdir()
    (p / ".git/objects").write_text(BLOB)
    (p / "link.yml").symlink_to(p / "vars.yml")
    assert vault.vaulted_files(p) == ["group_vars/all/vault.yml", "vars.yml"]


def fake_scan(monkeypatch, stdout="", rc=0, stderr=""):
    calls = []

    def run(cmd, **kw):
        calls.append((cmd, json.loads(kw["input"])))
        return subprocess.CompletedProcess(cmd, rc, stdout, stderr)
    monkeypatch.setattr(vault.subprocess, "run", run)
    return calls


def test_scan(tmp_path, monkeypatch):
    s = with_vaults(tmp_path)
    out = tmp_path / "ee"
    jobdir.render_ee(s, out)
    (out / "project/secrets.yml").write_text(BLOB)
    calls = fake_scan(monkeypatch, 'a warning\n{"values": ["s3cr3t-db-pass", "5432", "tok-abcdef"], "failed": 2}\n')
    found = vault.scan(s, out, runner._in_ee(s, out, stdin=True))
    assert found.values == ["s3cr3t-db-pass", "tok-abcdef"]  # 5432: too short to mask
    assert (found.failed, found.files) == (2, 1)
    cmd, request = calls[0]
    assert cmd[:4] == [runner.podman(), "run", "--rm", "-i"] and "--network" in cmd and cmd[-3:-1] == ["sh", "-c"]
    assert "ansible-playbook" in cmd[-1] and cmd[-1].endswith("/runner/bin/glodrik-vault-scan")
    assert request == {"ids": [["prod", "/runner/vault/0"], ["default", "/runner/vault/1"]], "files": ["secrets.yml"]}
    assert (out / "bin/glodrik-vault-scan").read_bytes() == vault.SCAN.read_bytes()
    masker = Masker(s.secrets() + found.values)
    assert masker.text("db: s3cr3t-db-pass") == "db: $masked$"


def test_scan_without_vaulted_content(tmp_path, monkeypatch):
    s = with_vaults(tmp_path)
    out = tmp_path / "ee"
    jobdir.render_ee(s, out)
    calls = fake_scan(monkeypatch)
    assert vault.scan(s, out, ["ee"]) == vault.Scan() and calls == []


def test_scan_that_fails(tmp_path, monkeypatch):
    s = with_vaults(tmp_path)
    out = tmp_path / "ee"
    jobdir.render_ee(s, out)
    (out / "project/secrets.yml").write_text(BLOB)
    fake_scan(monkeypatch, "", rc=1, stderr="Traceback\nModuleNotFoundError: No module named 'ansible'")
    with pytest.raises(vault.VaultScanError, match="No module named 'ansible'"):
        vault.scan(s, out, ["ee"])


def test_scan_script_compiles():
    compile(vault.SCAN.read_text(), "vault_scan.py", "exec")
