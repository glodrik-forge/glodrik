# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Vault passwords in jobs and the vault scan (docs: design/vault.md), without an EE: the scan's result is faked
here; tests/system/test_vault.py runs it in a real one."""

from __future__ import annotations

import json
import shutil
import stat
import subprocess

import pytest
from test_spec_and_jobdir import project, spec

from glodrik_worker import jobdir, runner, vault
from glodrik_worker.mask import Masker
from glodrik_worker.spec import SpecError

VAULTS = [{"id": "prod", "password": "pw-prod-123"}, {"id": "default", "password": "pw-default-456"}]
BLOB = "$ANSIBLE_VAULT;1.1;AES256\n6162636465\n3031323334\n"


def with_vaults(tmp_path, vaults=VAULTS):
    return spec(lambda d: d.update(project_dir=str(project(tmp_path)), vaults=vaults))


def test_spec_vaults(tmp_path):
    s = with_vaults(tmp_path)
    assert [(v.id, v.password) for v in s.vaults] == [("prod", "pw-prod-123"), ("default", "pw-default-456")]
    assert {"pw-prod-123", "pw-default-456"} <= set(s.secrets())  # the passwords themselves are masked
    assert spec().vaults == []


@pytest.mark.parametrize(
    "vaults",
    [
        {"id": "x"},
        [{"id": "prod"}],
        [{"id": "prod", "password": ""}],
        [{"id": "a@b", "password": "x"}],  # would split --vault-id
        [{"id": "a b", "password": "x"}],
        [{"id": "prod", "password": "x"}, {"id": "prod", "password": "y"}],
    ],
)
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
    assert (out / "env/cmdline").read_text() == "--vault-id prod@/runner/vault/0 --vault-id default@/runner/vault/1"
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


def test_scan_reads_the_inventory(tmp_path, monkeypatch):
    """Inventory sources' vaulted values are stored encrypted and reach the job in its inventory: scanned too."""
    s = with_vaults(tmp_path)
    out = tmp_path / "ee"
    jobdir.render_ee(s, out)
    calls = fake_scan(monkeypatch, '{"values": ["s3cr3t-db-pass"], "failed": 0}\n')
    assert vault.scan(s, out, ["ee"]) == vault.Scan() and calls == []  # nothing encrypted in it
    inv = json.loads((out / "inventory/hosts.json").read_text())
    inv["all"]["vars"]["db_password"] = {"__ansible_vault": BLOB}
    (out / "inventory/hosts.json").write_text(json.dumps(inv, indent=2))
    assert vault.scan(s, out, ["ee"]).values == ["s3cr3t-db-pass"]
    assert calls[0][1]["files"] == ["../inventory/hosts.json"]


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


# --- inventory syncs ----------------------------------------------------------------------------------------------


def sync_spec(tmp_path, vaults=VAULTS):
    from test_inventory import spec as inventory_spec

    from glodrik_worker.spec import parse_any

    return parse_any(inventory_spec(vaults=vaults))


def test_sync_vault_passwords(tmp_path, monkeypatch):
    """A sync gets its vault passwords as files, and ansible-inventory a --vault-id each; nothing else sees them."""
    from glodrik_worker import inventory

    monkeypatch.setenv("GLODRIK_MANAGEMENT_EE", "localhost/sync-ee:latest")
    s = sync_spec(tmp_path)
    assert {"pw-prod-123", "pw-default-456"} <= set(s.secrets())
    eedir = tmp_path / "ee"
    inventory.render(
        s,
        eedir,
        lambda dest: (
            (dest / "inventory").mkdir(parents=True)
            or (dest / "inventory/netbox_inventory.yml").write_text("plugin: x\n")
        ),
    )
    assert (eedir / "vault/0").read_text() == "pw-prod-123"
    assert stat.S_IMODE((eedir / "vault/0").stat().st_mode) == 0o600
    argv = json.loads((eedir / "env/extravars").read_text())["glodrik_inventory_argv"]
    assert argv[-4:] == ["--vault-id", "prod@/runner/vault/0", "--vault-id", "default@/runner/vault/1"]
    for f in ("env/envvars", "env/extravars", "secrets/environment.json"):
        assert "pw-prod-123" not in (eedir / f).read_text()
    assert not (eedir / "env/cmdline").exists()  # not for Glodrik's own playbook
    with pytest.raises(SpecError, match="vault"):
        sync_spec(tmp_path, [{"id": "prod", "password": "x"}, {"id": "prod", "password": "y"}])


def test_seal_request(tmp_path, monkeypatch):
    """After ansible-inventory, the same script in the source's EE, told to seal what it wrote."""
    from glodrik_worker import inventory

    s = sync_spec(tmp_path)
    eedir = tmp_path / "ee"
    (eedir / "bin").mkdir(parents=True)
    (eedir / "project").mkdir()
    calls = fake_scan(monkeypatch, '{"values": [], "failed": 0, "sealed": 3}\n')
    assert vault.seal(s, eedir, ["ee"], inventory.OUTPUT) == 0 and calls == []  # no vaulted content: no container
    (eedir / "project/vault.yml").write_text(BLOB)
    cmd = inventory.ee_cmd(s, eedir, 1000)
    assert "--network" in cmd and cmd[cmd.index("--network") + 1] == "none"
    assert vault.seal(s, eedir, cmd, inventory.OUTPUT) == 3
    assert calls[0][1] == {
        "ids": [["prod", "/runner/vault/0"], ["default", "/runner/vault/1"]],
        "files": ["vault.yml"],
        "seal": "/runner/out/inventory.json",
    }


ANSIBLE_PYTHON = None
if (_playbook := shutil.which("ansible-playbook")) is not None:
    ANSIBLE_PYTHON = (open(_playbook).readline()[2:].split() or [None])[0]  # "#! /usr/bin/python3 -P"


def in_ansible(code: str, *args: str) -> str:
    """Python run with Ansible's interpreter (the worker's has no Ansible)."""
    return subprocess.run(
        [
            ANSIBLE_PYTHON,
            "-c",
            "from ansible.parsing.vault import VaultLib, VaultSecret\n"
            "import sys\ns = VaultSecret(b'pw-prod-123'); lib = VaultLib([('prod', s)])\n" + code,
            *args,
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout


ENCRYPT = "print(lib.encrypt(sys.argv[1], s, vault_id='prod').decode(), end='')"
DECRYPT = "print(lib.decrypt(sys.argv[1]).decode(), end='')"


@pytest.mark.skipif(ANSIBLE_PYTHON is None, reason="needs Ansible")
def test_seal_with_ansible(tmp_path):
    """The script with Ansible's own vault code: a whole encrypted vars file's values are encrypted again in the
    inventory (strings at any depth, with the vault ID that opened it, the same at every run), inline values stay
    as they are, and the result opens with the password."""
    (tmp_path / "pw").write_text("pw-prod-123")
    (tmp_path / "vars.yml").write_text(
        in_ansible(ENCRYPT, "db_password: s3cr3t-db-pass\nport: 5432\nnested:\n  token: tok-abcdef-1\n")
    )
    inline = {"__ansible_vault": in_ansible(ENCRYPT, "inline-secret-1")}
    exported = {
        "_meta": {"hostvars": {"w1": {"db_password": "s3cr3t-db-pass", "inline": inline, "other": "x"}}},
        "web": {
            "hosts": ["w1"],
            "vars": {"nested": {"token": "tok-abcdef-1"}, "port": 5432, "db_password": "something-else"},
        },
    }

    def run(name):
        (tmp_path / name).write_text(json.dumps(exported))
        req = {"ids": [["prod", str(tmp_path / "pw")]], "files": ["vars.yml"], "seal": str(tmp_path / name)}
        r = subprocess.run(
            [ANSIBLE_PYTHON, str(vault.SCAN)],
            input=json.dumps(req),
            capture_output=True,
            text=True,
            cwd=tmp_path,
            check=True,
        )
        return json.loads(r.stdout), json.loads((tmp_path / name).read_text())

    out, got = run("a.json")
    assert out["sealed"] == 2 and "s3cr3t-db-pass" in out["values"]
    host, group = got["_meta"]["hostvars"]["w1"], got["web"]["vars"]
    assert host["inline"] == inline and host["other"] == "x"
    assert host["db_password"]["__ansible_vault"].startswith("$ANSIBLE_VAULT;1.2;AES256;prod\n")
    assert in_ansible(DECRYPT, host["db_password"]["__ansible_vault"]) == "s3cr3t-db-pass"
    assert in_ansible(DECRYPT, group["nested"]["token"]["__ansible_vault"]) == "tok-abcdef-1"
    assert group["port"] == 5432 and group["db_password"] == "something-else"  # a number; another value
    assert "s3cr3t" not in json.dumps(got)
    assert run("b.json")[1] == got  # the same ciphertext: a sync changes nothing that didn't change
