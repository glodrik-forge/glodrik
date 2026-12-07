# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Vault credentials in a real EE (docs: design/vault.md): a test run whose playbook prints vaulted variables (a
whole encrypted vars file and an inline !vault value) gets them decrypted with the run's vault credential, and
its output shows them masked, in the terminal and in the stored events; content no credential opens is a
warning; without the credential Ansible can't decrypt and nothing shows. No lab needed: localhost only."""

from __future__ import annotations

import base64
import json
import re
import subprocess
import uuid

import pytest

from conftest import EE
from test_cli import cli, inventory  # noqa: F401 - fixtures

DB_PASSWORD = "s3cr3t-db-pass-4711"
API_TOKEN = "tok-abcdef-123456"
INLINE = "inline-secret-0815"
B64 = base64.b64encode(DB_PASSWORD.encode()).decode()  # the playbook prints it encoded too
OTHER = "never-decrypted-value"


def encrypt(plain: str, vault_id: str, password: str, name: str | None = None) -> str:
    """ansible-vault in the EE: a whole file's content, or with name an inline `name: !vault |` value."""
    what = f"encrypt_string --stdin-name {name}" if name else "encrypt --output - -"
    r = subprocess.run(
        [
            "podman",
            "run",
            "--rm",
            "-i",
            "--network",
            "none",
            "-e",
            "PW",
            "-e",
            "HOME=/tmp",
            EE,
            "sh",
            "-c",
            f'printf %s "$PW" > /tmp/pw && ansible-vault {what} --vault-id {vault_id}@/tmp/pw',
        ],
        input=plain,
        env={"PW": password, "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert r.returncode == 0, r.stderr
    return r.stdout


@pytest.fixture(scope="module")
def vault_credential(api):
    cred = api.call(
        "POST",
        "/credentials",
        {
            "name": f"vault-{uuid.uuid4().hex[:6]}",
            "kind": "vault",
            "username": "prod",
            "password": "pw-prod-123",
            "team_id": api.team["id"],
        },
    )
    yield cred
    api.call("DELETE", f"/credentials/{cred['id']}")


@pytest.fixture(scope="module")
def working_copy(tmp_path_factory, inventory):  # noqa: F811
    d = tmp_path_factory.mktemp("vaulted")
    (d / "secrets.yml").write_text(
        encrypt(f"db_password: {DB_PASSWORD}\napi:\n  token: {API_TOKEN}\n", "prod", "pw-prod-123")
    )
    (d / "other.yml").write_text(encrypt(f"x: {OTHER}\n", "other", "another-password"))  # not opened
    inline = encrypt(INLINE, "prod", "pw-prod-123", name="inline_secret")
    (d / "site.yml").write_text(
        "- hosts: localhost\n  gather_facts: false\n  vars_files: [secrets.yml]\n  vars:\n"
        + "".join(f"    {line}\n" for line in inline.splitlines())
        + "  tasks:\n"
        "    - ansible.builtin.debug:\n        var: db_password\n"
        '    - ansible.builtin.debug:\n        msg: "token {{ api.token }}, inline {{ inline_secret }}"\n'
        '    - ansible.builtin.debug:\n        msg: "{{ db_password | b64encode }}"\n'
    )
    (d / ".glodrik.toml").write_text(f'[run]\ninventory = "{inventory["name"]}"\nee = "{EE}"\n')
    return d


def test_vaulted_values_are_masked(cli, api, working_copy, vault_credential):  # noqa: F811
    r = cli("run", "site.yml", "--vault-credential", vault_credential["name"], cwd=working_copy)
    assert r.returncode == 0, r.stdout + r.stderr
    out = r.stdout + r.stderr
    assert "$masked$" in out and '"db_password": "$masked$"' in out
    # Glodrik masks what the vault credential decrypts to; ansible-core 2.22 already redacts vaulted values in
    # templated strings itself.
    assert re.search(r"token \$(masked|REDACTED)\$, inline \$(masked|REDACTED)\$", out), out
    for secret in (DB_PASSWORD, API_TOKEN, INLINE, B64, "pw-prod-123"):
        assert secret not in out
    job_id = r.stderr.strip().rsplit("/jobs/", 1)[1]
    events = json.dumps(api.call("GET", f"/jobs/{job_id}/events"))
    assert "$masked$" in events
    for secret in (DB_PASSWORD, API_TOKEN, INLINE, B64, "pw-prod-123"):
        assert secret not in events
    job = api.call("GET", f"/jobs/{job_id}")
    assert job["status"] == "successful"
    assert any("1 vaulted value(s) don't open" in w and "in other.yml:" in w for w in job["warnings"]), job["warnings"]


def test_without_the_vault_credential(cli, working_copy):  # noqa: F811
    r = cli("run", "site.yml", cwd=working_copy)
    assert r.returncode != 0
    out = r.stdout + r.stderr
    assert "vault" in out.lower()
    for secret in (DB_PASSWORD, API_TOKEN, INLINE):
        assert secret not in out


def test_inventory_source_with_vaulted_variables(cli, api, tmp_path, vault_credential):  # noqa: F811
    """A source's vault credential opens its vaulted group_vars and inline values in the sync, in the management
    EE. Glodrik stores only ciphertext (the vars file's values encrypted again with its vault ID), nothing in plain
    text reaches the sync's output either, and a playbook job decrypts them with its own vault credential and masks
    them. Without the credential the sync fails, as ansible-inventory does."""
    d = tmp_path / "inventory-project"
    (d / "group_vars/web").mkdir(parents=True)
    inline = encrypt(INLINE, "prod", "pw-prod-123", name="inline_secret")
    (d / "hosts.yml").write_text(
        "web:\n  hosts:\n    target1:\n" + "".join(f"      {line}\n" for line in inline.splitlines())
    )
    (d / "group_vars/web/vault.yml").write_text(
        encrypt(f"db_password: {DB_PASSWORD}\napi:\n  token: {API_TOKEN}\n", "prod", "pw-prod-123")
    )
    n = uuid.uuid4().hex[:6]
    project = api.call("POST", "/projects", {"name": f"vaulted-inventory-{n}", "path": str(d)})
    made = []

    def synced(vault_ids):
        inv = api.call("POST", "/inventories", {"name": f"vaulted-{uuid.uuid4().hex[:6]}"})
        made.append(inv)
        src = api.call(
            "POST",
            f"/inventories/{inv['id']}/sources",
            {"name": "vaulted", "project_id": project["id"], "path": "hosts.yml", "vault_credential_ids": vault_ids},
        )
        job = api.call("POST", f"/inventories/{inv['id']}/sources/{src['id']}/sync", {})
        return inv, api.wait_finished(job["id"])

    inv, job = synced([vault_credential["id"]])
    assert job["status"] == "successful", job
    stored = json.dumps(
        [
            api.call("GET", f"/inventories/{inv['id']}/hosts"),
            api.call("GET", f"/inventories/{inv['id']}/groups"),
            api.call("GET", f"/jobs/{job['id']}/events"),
        ]
    )
    assert stored.count("$ANSIBLE_VAULT;1.2;AES256;prod") >= 3, stored  # db_password, api.token, inline_secret
    for secret in (DB_PASSWORD, API_TOKEN, INLINE, "pw-prod-123"):
        assert secret not in stored

    api.ee()
    wc = tmp_path / "wc"
    wc.mkdir()
    (wc / "site.yml").write_text(
        "- hosts: localhost\n  gather_facts: false\n  tasks:\n    - ansible.builtin.debug:\n"
        "        msg: \"{{ hostvars['target1'].db_password }} {{ hostvars['target1'].api.token }} "
        "{{ hostvars['target1'].inline_secret }}\"\n"
    )
    (wc / ".glodrik.toml").write_text(f'[run]\ninventory = "{inv["name"]}"\nee = "{EE}"\n')
    r = cli("run", "site.yml", "--vault-credential", vault_credential["name"], cwd=wc)
    out = r.stdout + r.stderr
    assert r.returncode == 0, out
    assert re.search(r"(\$(masked|REDACTED)\$ ?){3}", out), out  # Glodrik's mask, or ansible-core 2.22's own
    for secret in (DB_PASSWORD, API_TOKEN, INLINE):
        assert secret not in out

    _inv, job = synced([])
    assert job["status"] == "failed", job
    for x in made:  # the module's vault credential goes after this test
        api.call("DELETE", f"/inventories/{x['id']}")
