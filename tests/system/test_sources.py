# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Inventory sources without a project: the real plugins in the management EE, against small servers that answer as
Foreman and Checkmk do. The syncs run in containers, which reach this machine as host.containers.internal."""

from __future__ import annotations

import base64
import json
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import pytest

from conftest import EE

LOGIN = ("prod", "s3cret-of-the-server")  # the user's name is part of a host's: it must not be masked


def foreman(path):
    hosts = [
        {
            "id": 1,
            "name": "web1.prod.example.com",
            "ip": "192.0.2.11",
            "hostgroup_title": "web",
            "location_name": "Vienna",
        },
        {
            "id": 2,
            "name": "db1.prod.example.com",
            "ip": "192.0.2.12",
            "hostgroup_title": "db",
            "location_name": "Vienna",
        },
    ]
    if path == "/api/v2/hosts":
        return {"results": hosts, "subtotal": 2, "total": 2, "page": 1, "per_page": 250}
    if path.startswith("/api/v2/hosts/"):
        return next((h for h in hosts if str(h["id"]) == path.rsplit("/", 1)[1]), None)
    return None


def checkmk(path):
    api = "/mysite/check_mk/api/1.0/domain-types"

    def host(name, address):
        return {
            "id": name,
            "extensions": {
                "folder": "/linux",
                "attributes": {"ipaddress": address},
                "effective_attributes": {"site": "mysite", "tag_agent": "cmk-agent"},
            },
        }

    return {
        f"{api}/host_config/collections/all": {"value": [host("cmk1", "192.0.2.21"), host("cmk2", "192.0.2.22")]},
        f"{api}/host_tag_group/collections/all": {
            "value": [{"id": "agent", "extensions": {"tags": [{"id": "cmk-agent"}, {"id": "no-agent"}]}}]
        },
        f"{api}/site_connection/collections/all": {"value": [{"id": "mysite", "extensions": {"customer": "x"}}]},
    }.get(path)


@pytest.fixture(scope="module")
def server():
    """Answers as Foreman and as Checkmk, only with the right login."""
    basic = "Basic " + base64.b64encode(":".join(LOGIN).encode()).decode()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = urlsplit(self.path).path
            ok = self.headers.get("Authorization") in (basic, "Bearer " + " ".join(LOGIN))
            found = (foreman(path) or checkmk(path)) if ok else None
            self.send_response(200 if found else 404 if ok else 401)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(found or {"error": "no"}).encode())

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("0.0.0.0", 0), Handler)  # noqa: S104 - containers connect to it
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://host.containers.internal:{httpd.server_port}"
    httpd.shutdown()


def sync(api, kind, url, options, password=LOGIN[1]):
    n = uuid.uuid4().hex[:6]
    cred = api.call(
        "POST",
        "/credentials",
        {"name": f"{kind}-{n}", "kind": kind, "url": url, "username": LOGIN[0], "password": password},
    )
    inv = api.call("POST", "/inventories", {"name": f"{kind}-{n}"})
    src = api.call(
        "POST",
        f"/inventories/{inv['id']}/sources",
        {"name": kind, "kind": kind, "options": options, "credential_ids": [cred["id"]]},
    )
    job = api.wait_finished(api.call("POST", f"/inventories/{inv['id']}/sources/{src['id']}/sync", {})["id"])
    hosts = {h["name"]: h["address"] for h in api.call("GET", f"/inventories/{inv['id']}/hosts")}
    groups = {g["name"]: sorted(g["hosts"]) for g in api.call("GET", f"/inventories/{inv['id']}/groups")}
    output = "\n".join(e.get("stdout") or "" for e in api.call("GET", f"/jobs/{job['id']}/events"))
    return job, hosts, groups, output


def test_foreman(api, server):
    job, hosts, groups, output = sync(
        api, "foreman", server, {"use_reports_api": False, "compose": {"ansible_host": "foreman_ip"}}
    )
    assert job["status"] == "successful", output
    assert hosts == {"web1.prod.example.com": "192.0.2.11", "db1.prod.example.com": "192.0.2.12"}
    assert groups["foreman_web"] == ["web1.prod.example.com"]
    assert LOGIN[1] not in output and "deprecat" not in output.lower()


def test_checkmk(api, server):
    job, hosts, groups, output = sync(
        api, "checkmk", f"{server}/mysite", {"want_ipv4": True, "groupsources": ["hosttags", "sites"]}
    )
    assert job["status"] == "successful", output
    assert hosts == {"cmk1": "192.0.2.21", "cmk2": "192.0.2.22"}
    assert groups["site_mysite"] == ["cmk1", "cmk2"]
    assert LOGIN[1] not in output and "deprecat" not in output.lower()


def test_wrong_password(api, server):
    job, hosts, _, output = sync(api, "foreman", server, {"use_reports_api": False}, password="wrong-password")
    assert (job["status"], job["error"], hosts) == ("failed", "Authentication failed", {})
    assert "wrong-password" not in output


def test_templated_addresses_and_a_local_host(api, tmp_path):
    """A project's inventory as written for the CLI: an address and a port that are templates of the host's own
    variables (host_vars/vm1/*.yml) are rendered in the sync, the variable stays one; an undefined one is left out
    with a warning. A host with ansible_connection: local keeps it, and a job runs it in the EE."""
    d = tmp_path / "kvm"
    (d / "host_vars" / "vm1").mkdir(parents=True)
    (d / "hosts.yml").write_text(
        "all:\n  hosts:\n    localhost:\n      ansible_connection: local\n    vm1: {}\n"
        "    vm2:\n      ansible_host: '{{ missing_ip }}'\n"
    )
    (d / "host_vars" / "vm1" / "connection.yml").write_text(
        'ansible_host: "{{ qemu_vm_ip }}"\nansible_port: "{{ 2200 + 22 }}"\n'
    )
    (d / "host_vars" / "vm1" / "libvirt.yml").write_text("qemu_vm_ip: 192.0.2.10\n")
    (d / "local.yml").write_text(
        "- hosts: localhost\n  gather_facts: false\n  tasks:\n    - ansible.builtin.command: id -un\n"
    )
    n = uuid.uuid4().hex[:6]
    project = api.call("POST", "/projects", {"name": f"kvm-{n}", "path": str(d)})
    inv = api.call("POST", "/inventories", {"name": f"kvm-{n}"})
    src = api.call(
        "POST", f"/inventories/{inv['id']}/sources", {"name": "kvm", "project_id": project["id"], "path": "hosts.yml"}
    )
    job = api.wait_finished(api.call("POST", f"/inventories/{inv['id']}/sources/{src['id']}/sync", {})["id"])
    assert job["status"] == "successful", job
    hosts = {h["name"]: h for h in api.call("GET", f"/inventories/{inv['id']}/hosts")}
    vm1 = hosts["vm1"]
    assert (vm1["address"], vm1["port"], vm1["vars"]) == ("192.0.2.10", 2222, {"qemu_vm_ip": "192.0.2.10"}), vm1
    assert hosts["vm2"]["address"] == "vm2"  # its name, as for a host without an address
    assert job["warnings"] == ["host vm2: ignored address '{{ missing_ip }}'"], job["warnings"]
    assert hosts["localhost"]["vars"] in (
        {"ansible_connection": "local"},
        {"ansible_connection": {"__ansible_unsafe": "local"}},
    )

    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"local-{n}",
            "project_id": project["id"],
            "playbook": "local.yml",
            "limit": "all",
            "inventory_id": inv["id"],
            "execution_environment_id": api.ee(EE),
        },
    )
    run = api.wait_finished(api.call("POST", f"/templates/{t['id']}/launch", {})["id"])
    assert run["status"] == "successful", run
