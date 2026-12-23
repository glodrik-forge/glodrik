# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Inventory source syncs: the spec, what the EE directory holds, the result."""

from __future__ import annotations

import json
import os

import pytest

from glodrik_worker import containers, inventory
from glodrik_worker.spec import InventorySyncSpec, SpecError, parse_any

REV = "a" * 40
PEM = "-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n"


def spec(**kw) -> dict:
    return {
        "version": 1,
        "kind": "inventory_sync",
        "job_id": "11111111-2222-3333-4444-555555555555",
        "path": "inventory/netbox_inventory.yml",
        "project_id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
        "project_revision": REV,
        "environment": {"NETBOX_API": "https://nb", "NETBOX_TOKEN": "tok3n"},
        "files": {"KUBECONFIG": "apiVersion: v1\n"},
        **kw,
    }


def test_parse():
    s = parse_any(
        spec(
            proxy={"url": "http://proxy:3128", "username": "u", "password": "ppw"},
            ca_certificates=PEM,
            timeout=60,
            ee_image="quay.io/x/ee:1",
        )
    )
    assert isinstance(s, InventorySyncSpec)
    assert (s.path, s.project_revision, s.timeout, s.ee_image) == (
        "inventory/netbox_inventory.yml",
        REV,
        60,
        "quay.io/x/ee:1",
    )
    assert set(s.secrets()) == {"https://nb", "tok3n", "apiVersion: v1\n", "ppw"}


@pytest.mark.parametrize(
    "bad",
    [
        {"path": "../x.yml"},
        {"path": "/etc/hosts"},
        {"path": "a//b"},
        {"path": ""},
        {"environment": {"ANSIBLE_INVENTORY_UNPARSED_FAILED": "False"}},
        {"environment": {"PATH": "/x"}},
        {"environment": {"LD_PRELOAD": "/x.so"}},
        {"environment": {"GLODRIK_JOB": ""}},
        {"environment": {"GLODRIK_URL_X": "x"}},
        {"files": {"NETBOX_API": "x"}},
        {"environment": {"A": 1}},
        {"project_revision": "main"},
        {"project_id": None},
        {"ca_certificates": "nope"},
        {"proxy": {"url": "ftp://x"}},
        {"limit": "web\nall"},
        {"verbosity": 6},
        {"verbosity": True},
    ],
)
def test_bad_specs_rejected(bad):
    with pytest.raises(SpecError):
        parse_any(spec(**bad))


def test_the_platform_collections_connection_is_allowed():
    given = {"GLODRIK_URL": "https://glodrik.example.com", "GLODRIK_TOKEN": "t"}
    assert parse_any(spec(environment=given)).environment == given


def test_limit_and_verbosity_reach_ansible_inventory(tmp_path):
    s = parse_any(spec(limit="!web", verbosity=3))

    def fill(dest):
        (dest / "inventory").mkdir(parents=True)
        (dest / "inventory" / "netbox_inventory.yml").write_text("plugin: netbox.netbox.nb_inventory\n")

    inventory.render(s, tmp_path / "ee", fill)
    argv = json.loads((tmp_path / "ee" / "env" / "extravars").read_text())["glodrik_inventory_argv"]
    # One argument each: a pattern that starts with "!" or "-" stays the limit's value.
    assert argv[-2:] == ["--limit=!web", "-vvv"]
    assert parse_any(spec()).limit is None and parse_any(spec()).verbosity == 0


def test_render_keeps_secrets_to_the_task(tmp_path, monkeypatch):
    monkeypatch.setenv("GLODRIK_MANAGEMENT_EE", "localhost/sync-ee:latest")
    s = parse_any(spec(proxy={"url": "http://proxy:3128"}, ca_certificates=PEM))

    def fill(dest):
        (dest / "inventory").mkdir(parents=True)
        (dest / "inventory" / "netbox_inventory.yml").write_text("plugin: netbox.netbox.nb_inventory\n")
        (dest / ".glodrik" / "collections").mkdir(parents=True)

    eedir = tmp_path / "ee"
    inventory.render(s, eedir, fill)
    env = json.loads((eedir / "secrets" / "environment.json").read_text())
    assert env["NETBOX_TOKEN"] == "tok3n" and env["KUBECONFIG"] == "/runner/secrets/file-KUBECONFIG"
    assert (eedir / "secrets" / "file-KUBECONFIG").read_text() == "apiVersion: v1\n"
    assert env["ANSIBLE_INVENTORY_UNPARSED_FAILED"] == "True" and "ANSIBLE_INVENTORY_ANY_UNPARSED_IS_FAILED" not in env
    assert env["https_proxy"] == "http://proxy:3128" and env["SSL_CERT_FILE"] == "/runner/files/ca-bundle.pem"
    assert env["ANSIBLE_COLLECTIONS_PATH"].startswith("/runner/project/.glodrik/collections:")
    assert (eedir / "files" / "source-ca.pem").read_text() == PEM
    # Nothing secret in what ansible-runner and the playbook get.
    for f in ("env/envvars", "env/extravars", f"bin/{inventory.PLAYBOOK_NAME}"):
        text = (eedir / f).read_text()
        assert "tok3n" not in text and "apiVersion" not in text
    assert json.loads((eedir / "env" / "extravars").read_text())["glodrik_inventory_argv"][:3] == [
        "ansible-inventory",
        "-i",
        "inventory/netbox_inventory.yml",
    ]
    addresses = json.loads((eedir / "env" / "extravars").read_text())["glodrik_addresses"]
    assert addresses == {
        "script": f"/runner/bin/{inventory.ADDRESSES_NAME}",
        "request": {"inventory": inventory.OUTPUT, "source": "inventory/netbox_inventory.yml", "ids": []},
    }
    assert (eedir / "bin" / inventory.ADDRESSES_NAME).read_text() == inventory.ADDRESSES.read_text()
    assert oct(os.stat(eedir / "secrets" / "environment.json").st_mode & 0o777) == "0o600"
    cmd = containers.run_args(inventory.command(s, eedir, 1000))
    assert "tok3n" not in " ".join(cmd) and cmd[-1] == f"/runner/bin/{inventory.PLAYBOOK_NAME}"


def test_render_needs_the_path(tmp_path):
    with pytest.raises(FileNotFoundError):
        inventory.render(parse_any(spec()), tmp_path / "ee", lambda dest: dest.mkdir())


def test_local_project_and_default_ee(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    (project / "hosts.ini").write_text("web1\n")
    s = parse_any({**spec(path="hosts.ini", project_dir=str(project)), "project_id": None, "project_revision": None})
    assert s.project_dir == str(project)
    inventory.render(s, tmp_path / "ee", lambda dest: None)
    assert (tmp_path / "ee" / "project" / "hosts.ini").read_text() == "web1\n"
    monkeypatch.setenv("GLODRIK_MANAGEMENT_EE", "localhost/sync-ee:latest")
    assert inventory.ee_image(s) == "localhost/sync-ee:latest"


def test_read_result(tmp_path, monkeypatch):
    path = tmp_path / "inventory.json"
    assert inventory.read_result(path) == (None, "The sync didn't write an inventory")
    path.write_text("[1]")
    assert inventory.read_result(path)[1] == "The inventory isn't a JSON object"
    path.write_text("{nope")
    assert inventory.read_result(path)[1].startswith("The inventory isn't JSON")
    path.write_text('{"_meta": {"hostvars": {}}}')
    assert inventory.read_result(path) == ({"_meta": {"hostvars": {}}}, None)
    monkeypatch.setattr(inventory, "MAX_INVENTORY", 5)
    assert "larger than" in inventory.read_result(path)[1]


@pytest.mark.parametrize(
    "text,reason",
    [
        (
            "[WARNING]: Failed to load inventory plugin, skipping netbox.netbox.nb_inventory",
            "Plugin or Python library missing in the EE",
        ),
        ("ModuleNotFoundError: No module named 'pynetbox'", "Plugin or Python library missing in the EE"),
        ("HTTP Error 403: Forbidden", "Authentication failed"),
        ("certificate verify failed: unable to get local issuer certificate", "Certificate not trusted"),
        ("Failed to resolve 'netbox' ([Errno -2] Name or service not known)", "Host not found"),
        ("Max retries exceeded with url: /api/", "Connection failed"),
        (
            "Failed to parse x with auto plugin: No setting was provided for required configuration plugin_type: "
            "inventory setting: api_endpoint\nERROR! Completely failed to parse x",
            "A required plugin setting is missing (a credential?)",
        ),
        ("ERROR! Completely failed to parse inventory source /runner/project/hosts.yml", "The inventory didn't parse"),
        ("something else", "Failed at: Read the inventory"),
    ],
)
def test_failure_reasons(text, reason):
    ev = {"event": "runner_on_failed", "event_data": {"task": "Read the inventory", "res": {"stderr": text}}}
    assert inventory.failure_reason([ev]) == reason


def test_skipped_files():
    def ok(stderr, task="Read the inventory", event="runner_on_ok"):
        return [{"event": event, "event_data": {"task": task, "res": {"stderr": stderr}}}]

    one = "[WARNING]: Unable to parse /runner/project/LICENSE as an inventory source\n"
    wrapped = "[WARNING]: Unable to parse /runner/project/a/very_lo\nng_name.yml as an inventory\nsource\n"
    assert inventory.skipped_files(ok(one + wrapped + one)) == ["LICENSE", "a/very_long_name.yml"]
    assert inventory.skipped_files(ok(one, task="Warnings")) == []
    assert inventory.skipped_files(ok("[WARNING]: something else")) == []
    text = inventory.skipped_warning([f"f{i}" for i in range(12)])
    assert text.startswith("Not read as an inventory: f0, ") and "f9 and 2 more" in text
    assert len(inventory.skipped_warning(["x" * 5000] * 50)) < 2000


def test_source_without_a_project(tmp_path):
    def sync(**kw):
        return parse_any(
            {
                "version": 1,
                "kind": "inventory_sync",
                "job_id": "j1",
                "path": "foreman.yml",
                "source_file": {"name": "foreman.yml", "content": '{"plugin": "theforeman.foreman.foreman"}'},
                "environment": {"FOREMAN_USER": "admin", "FOREMAN_PASSWORD": "pw123456"},
                "environment_public": ["FOREMAN_USER"],
                **kw,
            }
        )

    s = sync()
    assert s.secrets() == ["pw123456"]
    inventory.render(s, tmp_path / "ee", lambda dest: pytest.fail("no project to fetch"))
    assert [p.name for p in (tmp_path / "ee" / "project").iterdir()] == ["foreman.yml"]
    assert "pw123456" not in (tmp_path / "ee" / "project" / "foreman.yml").read_text()
    for bad in (
        {"source_file": {"name": "../x.yml", "content": ""}, "path": "../x.yml"},
        {"path": "other.yml"},
        {"project_dir": "/srv/x"},
        {"environment_public": ["OTHER"]},
    ):
        with pytest.raises(SpecError):
            sync(**bad)


def test_templated_addresses(tmp_path, monkeypatch, capsys):
    """scripts/inventory_addresses.py: only addresses and ports that are templates go to Ansible (render, replaced
    here; the system tests run the real one in an EE); what it renders is written back, the rest stays."""
    import runpy

    script = runpy.run_path(str(inventory.ADDRESSES))
    out = tmp_path / "inventory.json"
    hostvars = {
        "vm1": {"ansible_host": "{{ qemu_vm_ip }}", "ansible_port": "{{ 2222 }}", "qemu_vm_ip": "192.0.2.10"},
        "vm2": {"ansible_host": "{{ missing_ip }}"},
        "plain": {"ansible_host": "192.0.2.30"},
        "marked": {"ansible_host": {"__ansible_unsafe": "{{ x }}"}},  # what a plugin reported: no template
    }
    out.write_text(json.dumps({"_meta": {"hostvars": hostvars}}))
    asked = []

    def render(request, hv, todo):
        asked.append(todo)
        return {"vm1": {"ansible_host": "192.0.2.10", "ansible_port": 2222}}, {"vm2": "ansible_host: undefined"}

    script["main"].__globals__["render"] = render
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(json.dumps({"inventory": str(out), "source": "x"})))
    assert script["main"]() == {"resolved": 2, "unresolved": {"vm2": "ansible_host: undefined"}}
    assert asked == [{"vm1": ["ansible_host", "ansible_port"], "vm2": ["ansible_host"]}]
    written = json.loads(out.read_text())["_meta"]["hostvars"]
    assert written["vm1"] == {"ansible_host": "192.0.2.10", "ansible_port": 2222, "qemu_vm_ip": "192.0.2.10"}
    assert written["vm2"] == hostvars["vm2"] and written["plain"] == hostvars["plain"]

    # Without templates nothing is loaded again and the file stays as it is.
    out.write_text(json.dumps({"_meta": {"hostvars": {"plain": {"ansible_host": "192.0.2.30"}}}}))
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(json.dumps({"inventory": str(out), "source": "x"})))
    assert script["main"]() == {"resolved": 0, "unresolved": {}} and len(asked) == 1
