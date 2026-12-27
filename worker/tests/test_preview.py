# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Variable previews (preview.py, scripts/vars_preview.py): the connection references, masking, and the script
with Ansible itself, where it's installed."""

from __future__ import annotations

import json
import subprocess

import pytest
from test_spec_and_jobdir import spec

from glodrik_worker import containers, preview
from glodrik_worker.mask import MASK, Masker
from glodrik_worker.spec import resolve
from test_vault import ANSIBLE_PYTHON, ENCRYPT, in_ansible


def test_connection_matches_the_jobs_resolution():
    s = spec()
    for host in ("a", "b"):
        cred, gw = resolve(s, host)
        got = preview.connection(s, host)
        assert got["credential"]["id"] == cred.name and got["gateway"]["id"] == gw.name
    assert preview.connection(s, "b") == {
        "credential": {"id": "host-cred", "from": "host"},
        "gateway": {"id": "outer", "from": "host"},
    }
    assert preview.connection(s, "a")["credential"]["from"] == "group child"  # deeper wins over priority
    assert preview.connection(s, "a")["gateway"]["from"] == "group parent"


def test_connection_falls_back_to_the_jobs_default():
    def mutate(d):
        d["inventory"]["groups"] = {}
        d["inventory"]["hosts"]["a"].pop("credential", None)
        d["default_credential"] = "group-cred"
        d["default_credential_from"] = "team"

    assert preview.connection(spec(mutate), "a") == {
        "credential": {"id": "group-cred", "from": "team"},
        "gateway": None,
    }


def test_connection_falls_back_to_the_inventorys_gateway():
    """A host that gets no gateway from itself or its groups gets the inventory's, in the job and the preview."""

    def mutate(d):
        d["inventory"]["groups"] = {}
        d["inventory"]["hosts"]["a"].pop("gateway", None)
        d["inventory"]["gateway"] = "inner"

    s = spec(mutate)
    assert resolve(s, "a")[1].name == "inner" and resolve(s, "b")[1].name == "outer"
    assert preview.connection(s, "a")["gateway"] == {"id": "inner", "from": "inventory"}
    assert preview.connection(s, "b")["gateway"] == {"id": "outer", "from": "host"}


def test_connection_names_the_source():
    """A credential or gateway an inventory source set says so; the inventory's credential is a default too."""

    def mutate(d):
        d["inventory"]["groups"] = {}
        d["inventory"]["hosts"]["b"]["gateway_from"] = "source netbox"
        d["inventory"]["hosts"]["a"].pop("gateway", None)
        d["inventory"]["hosts"]["a"].pop("credential", None)
        d["inventory"]["gateway"] = "inner"
        d["inventory"]["gateway_from"] = "source git"
        d["default_credential"] = "group-cred"
        d["default_credential_from"] = "inventory"

    s = spec(mutate)
    assert preview.connection(s, "b")["gateway"] == {"id": "outer", "from": "host (source netbox)"}
    assert preview.connection(s, "a") == {
        "credential": {"id": "group-cred", "from": "inventory"},
        "gateway": {"id": "inner", "from": "inventory (source git)"},
    }


def test_mask_by_name_and_secret():
    out = {
        "plays": [
            {
                "name": "p",
                "vars": {
                    "db_password": {"value": "hunter22", "replaced": [{"value": "older-pw"}]},
                    "vaulted_password": {"value": {"__ansible_vault": "$ANSIBLE_VAULT;1.1;AES256\n61"}, "replaced": []},
                    "config": {
                        "value": {"api_token": "abc123xyz", "port": 80, "note": "uses s3cret-value"},
                        "replaced": [],
                    },
                    "user": {"value": "deploy", "replaced": []},
                },
            }
        ]
    }
    got = preview.mask(out, Masker(["s3cret-value"]))["plays"][0]["vars"]
    assert got["db_password"]["value"] == MASK and got["db_password"]["replaced"][0]["value"] == MASK
    assert got["vaulted_password"]["value"]["__ansible_vault"].startswith("$ANSIBLE_VAULT")  # ciphertext stays
    assert got["config"]["value"] == {"api_token": MASK, "port": 80, "note": f"uses {MASK}"}
    assert got["user"]["value"] == "deploy"


def test_preview_cmd_uses_ansibles_python():
    cmd = containers.run_args(preview.preview_cmd(containers.Container("ee", stdin=True)))
    assert "-i" in cmd and cmd[cmd.index("ee") + 1 : -1] == ["sh", "-c"]
    assert cmd[-1].endswith("/runner/bin/glodrik-vars-preview")
    assert "ansible-playbook" in cmd[-1]


@pytest.mark.skipif(ANSIBLE_PYTHON is None, reason="needs Ansible")
def test_script_with_ansible(tmp_path):
    """The script against a project: Ansible's result per play, the layers it replaced with file and line, vault
    values never decrypted, templates not rendered, plays the host isn't in, the limit."""
    root = tmp_path
    p = root / "project"
    for d in ("group_vars/all", "host_vars", "roles/web/defaults", "roles/web/vars", "roles/web/tasks", "vars"):
        (p / d).mkdir(parents=True)
    (root / "inventory").mkdir()
    (root / "env").mkdir()
    (root / "vault").mkdir()
    (root / "vault" / "0").write_text("pw-prod-123")
    (p / "site.yml").write_text(
        "- name: Web\n  hosts: web\n  vars:\n    port: 8080\n    greeting: 'hi {{ region }}'\n"
        "  vars_files:\n    - vars/common.yml\n  roles:\n    - web\n"
        "- name: DB\n  hosts: db\n  tasks: []\n"
    )
    (p / "group_vars/all/main.yml").write_text("region: eu\nport: 80\n")
    (p / "group_vars/all/vault.yml").write_text(in_ansible(ENCRYPT, "db_password: s3cr3t-db-pass\n"))
    (p / "group_vars/web.yml").write_text("port: 81\n")
    (p / "host_vars/web1.yml").write_text("port: 82\n")
    (p / "vars/common.yml").write_text("common: true\nport: 83\n")
    (p / "roles/web/defaults/main.yml").write_text("workers: 2\nport: 70\n")
    (p / "roles/web/vars/main.yml").write_text("workers: 4\n")
    (p / "roles/web/tasks/main.yml").write_text("- debug: msg=hi\n")
    inline = in_ansible(ENCRYPT, "tok3n-inline")
    (root / "inventory" / "hosts.json").write_text(
        json.dumps(
            {
                "all": {
                    "vars": {"inv_var": "x", "port": 22, "ansible_ssh_executable": "/runner/bin/glodrik-ssh"},
                    "hosts": {"web1": {"api_token": {"__ansible_vault": inline}}, "db1": {}},
                    "children": {
                        "web": {"hosts": {"web1": None}, "vars": {"port": 60}},
                        "db": {"hosts": {"db1": None}},
                    },
                }
            }
        )
    )
    (root / "env" / "extravars").write_text(json.dumps({"deploy_env": "prod"}))
    (root / "env" / "envvars").write_text("{}")

    def run(host, limit=None):
        req = {
            "root": str(root),
            "playbook": "site.yml",
            "host": host,
            "limit": limit,
            "ids": [["prod", str(root / "vault" / "0")]],
        }
        r = subprocess.run(
            [ANSIBLE_PYTHON, str(preview.SCRIPT)],
            input=json.dumps(req),
            capture_output=True,
            text=True,
            cwd=p,
            check=True,
        )
        return json.loads(r.stdout.strip().splitlines()[-1])

    out = run("web1")
    assert out["error"] is None
    web, db = out["plays"]
    assert (web["name"], web["applies"], db["applies"]) == ("Web", True, False)
    v = web["vars"]
    assert v["port"]["value"] == 83 and v["port"]["from"] == {
        "layer": "play vars_files: vars/common.yml",
        "path": "vars/common.yml",
        "line": 2,
    }
    assert [r["value"] for r in v["port"]["replaced"]] == [8080, 82, 81, 80, 60, 22, 70]
    assert [r["from"]["path"] for r in v["port"]["replaced"][:4]] == [
        "site.yml",
        "host_vars/web1.yml",
        "group_vars/web.yml",
        "group_vars/all/main.yml",
    ]
    assert v["workers"]["value"] == 4 and v["workers"]["replaced"][0]["from"]["path"] == "roles/web/defaults/main.yml"
    assert v["common"]["from"]["path"] == "vars/common.yml"  # a boolean has no origin: the layer's file
    assert v["greeting"]["templated"] is True and v["greeting"]["value"] == "hi {{ region }}"
    assert v["api_token"]["value"] == {"__ansible_vault": inline}
    assert v["db_password"]["value"] == {"__ansible_vault": "(an encrypted file)"}
    assert v["deploy_env"]["from"]["layer"] == "extra vars"
    assert "ansible_ssh_executable" not in v and "hostvars" not in v and "inventory_hostname" not in v
    assert "s3cr3t-db-pass" not in json.dumps(out) and "tok3n-inline" not in json.dumps(out)
    assert not run("web1", limit="db")["plays"][0]["applies"]
    assert "isn't in the inventory" in run("nobody")["error"]
