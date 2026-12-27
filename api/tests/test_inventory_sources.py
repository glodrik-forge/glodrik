# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Inventory sources: their claims, layers in source order, read-only sourced entries.
Syncs are applied directly here, as the API will apply a sync job's result."""

from __future__ import annotations

import json
import uuid

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from glodrik_api import inventories
from glodrik_api import models as m
from test_resources import api, ee_for, uid  # noqa: F401  (fixture)


@pytest.fixture
def db(database_url):
    engine = create_engine(database_url)
    with Session(engine) as session:
        yield session
    engine.dispose()


@pytest.fixture
def inv(api, tmp_path):
    (tmp_path / "site.yml").write_text("- hosts: all\n")
    project = api.post("/projects", {"name": f"proj-{uid()}", "path": str(tmp_path)})
    inventory = api.post("/inventories", {"name": f"inv-{uid()}"})
    return dict(id=inventory["id"], project=project)


def add_source(api, inv, name, path="hosts.yml", expect=201, **kw):
    return api.post(
        f"/inventories/{inv['id']}/sources",
        {"name": name, "project_id": inv["project"]["id"], "path": path, **kw},
        expect=expect,
    )


def sync(db, source_id, data):
    src = db.get(m.InventorySource, uuid.UUID(source_id))
    changes = inventories.apply(db, src, data)
    db.commit()
    return changes


def export(hosts: dict, groups: dict | None = None, all_vars: dict | None = None) -> dict:
    """What ansible-inventory --list --export prints."""
    groups = groups or {}
    out = {"_meta": {"hostvars": hosts}, "all": {"children": ["ungrouped", *groups]}}
    if all_vars:
        out["all"]["vars"] = all_vars
    grouped = {h for g in groups.values() for h in g.get("hosts", [])}
    out["ungrouped"] = {"hosts": [h for h in hosts if h not in grouped]}
    out.update(groups)
    return out


def hosts_by_name(api, inv):
    return {h["name"]: h for h in api.get(f"/inventories/{inv['id']}/hosts")}


def groups_by_name(api, inv):
    return {g["name"]: g for g in api.get(f"/inventories/{inv['id']}/groups")}


NETBOX = export(
    {
        "web1.example.com": {
            "ansible_host": "10.0.0.11",
            "ansible_port": 2222,
            "role": "web",
            "ansible_user": "root",
            "ansible_connection": "ssh",
        },
        "db1.example.com": {"ansible_host": "10.0.0.21", "role": "db"},
    },
    {
        "site_vienna-dc1": {
            "hosts": ["web1.example.com", "db1.example.com"],
            "children": ["web"],
            "vars": {"ntp": "10.0.0.1", "ansible_group_priority": 3},
        },
        "web": {"hosts": ["web1.example.com"]},
    },
    all_vars={"dns": "10.0.0.53"},
)


WEB_VARS = {"role": "web", "ansible_connection": "ssh"}


def test_sync_adds_hosts_and_groups(api, inv, db):
    src = add_source(api, inv, "netbox")
    changes = sync(db, src["id"], NETBOX)
    assert (changes.hosts_added, changes.groups_added) == (2, 2)
    assert any("web1.example.com: ignored ansible_user; Glodrik sets connections" in w for w in changes.warnings)

    hosts = hosts_by_name(api, inv)
    web = hosts["web1.example.com"]
    assert (web["address"], web["port"], web["vars"]) == ("10.0.0.11", 2222, WEB_VARS)
    assert web["manual"] is False and [s["name"] for s in web["sources"]] == ["netbox"]
    groups = groups_by_name(api, inv)
    dc = groups["site_vienna-dc1"]
    assert dc["priority"] == 3 and dc["vars"] == {"ntp": "10.0.0.1"} and dc["children"] == ["web"]
    assert dc["sourced_hosts"] == ["db1.example.com", "web1.example.com"]

    out = api.get(f"/inventories/{inv['id']}/sources/{src['id']}")
    assert out["host_count"] == 2 and out["exclusive_host_count"] == 2

    # The same result again changes nothing.
    again = sync(db, src["id"], NETBOX)
    assert (again.hosts_added, again.hosts_changed, again.hosts_removed, again.groups_changed) == (0, 0, 0, 0)


def test_sync_removes_what_it_no_longer_reports(api, inv, db):
    src = add_source(api, inv, "netbox")
    sync(db, src["id"], NETBOX)
    changes = sync(db, src["id"], export({"db1.example.com": {"ansible_host": "10.0.0.22"}}))
    assert (changes.hosts_removed, changes.hosts_changed, changes.groups_removed) == (1, 1, 2)
    hosts = hosts_by_name(api, inv)
    assert list(hosts) == ["db1.example.com"] and hosts["db1.example.com"]["address"] == "10.0.0.22"
    assert groups_by_name(api, inv) == {}


def test_values_marked_as_no_templates(api, inv, db):
    """ansible-core marks what plugins report. Glodrik reads addresses and ports through the mark; variables keep it."""
    src = add_source(api, inv, "plugin")

    def mark(v):
        return {"__ansible_unsafe": v}

    sync(
        db,
        src["id"],
        export({"h1": {"ansible_host": mark("192.0.2.7"), "ansible_port": mark("2222"), "note": mark("{{ x }}")}}),
    )
    host = hosts_by_name(api, inv)["h1"]
    assert (host["address"], host["port"], host["vars"]) == ("192.0.2.7", 2222, {"note": mark("{{ x }}")})


def test_sync_with_files_left_out(api, client, worker, inv):
    """It removes what it no longer reports, unless the source says to keep it."""
    src = add_source(api, inv, "netbox", keep_if_unread=True)

    def synced(data, **body):
        job = api.post(f"/inventories/{inv['id']}/sources/{src['id']}/sync", {})
        _start(client, worker, job)
        _finish(client, worker, job, inventory=data, **body)
        done = api.get(f"/jobs/{job['id']}")
        assert done["status"] == "successful"
        return done

    synced(NETBOX)
    hosts, groups = set(hosts_by_name(api, inv)), groups_by_name(api, inv)
    part = export({"db1.example.com": {"ansible_host": "10.0.0.22"}, "new1": {}})
    done = synced(part, inventory_partial=True, warnings=["Not read as an inventory: x.yml"])
    assert done["warnings"] == ["Not read as an inventory: x.yml"]
    now = hosts_by_name(api, inv)
    assert set(now) == hosts | {"new1"} and now["db1.example.com"]["address"] == "10.0.0.22"
    assert groups_by_name(api, inv) == groups
    synced(part)  # complete again: what's missing goes
    assert len(hosts_by_name(api, inv)) == 2
    synced(NETBOX)
    api.patch(f"/inventories/{inv['id']}/sources/{src['id']}", {"keep_if_unread": False})
    synced(part, inventory_partial=True)
    assert set(hosts_by_name(api, inv)) == {"db1.example.com", "new1"} and groups_by_name(api, inv) == {}


def test_hand_made_hosts_stay(api, inv, db):
    api.post(
        f"/inventories/{inv['id']}/hosts",
        {"name": "db1.example.com", "address": "192.0.2.1", "vars": {"role": "old", "owner": "ops"}},
    )
    src = add_source(api, inv, "netbox")
    sync(db, src["id"], NETBOX)
    db1 = hosts_by_name(api, inv)["db1.example.com"]
    # The hand-made layer first, the source above it.
    assert db1["manual"] is True and db1["address"] == "10.0.0.21"
    assert db1["vars"] == {"role": "db", "owner": "ops"}

    sync(db, src["id"], export({}))
    db1 = hosts_by_name(api, inv)["db1.example.com"]
    assert db1["address"] == "192.0.2.1" and db1["vars"] == {"role": "old", "owner": "ops"} and db1["sources"] == []


def test_later_sources_win_and_order_can_change(api, inv, db):
    a = add_source(api, inv, "a")
    b = add_source(api, inv, "b")
    sync(db, a["id"], export({"h1": {"color": "red", "size": 1}}, all_vars={"x": "a"}))
    sync(db, b["id"], export({"h1": {"color": "blue"}}, all_vars={"x": "b"}))
    h1 = hosts_by_name(api, inv)["h1"]
    assert h1["vars"] == {"color": "blue", "size": 1} and [s["name"] for s in h1["sources"]] == ["a", "b"]

    api.post(f"/inventories/{inv['id']}/sources/order", {"ids": [b["id"], a["id"]]}, expect=200)
    assert hosts_by_name(api, inv)["h1"]["vars"] == {"color": "red", "size": 1}
    assert inventories.inventory_vars(db, uuid.UUID(inv["id"])) == {"x": "a"}
    api.post(f"/inventories/{inv['id']}/sources/order", {"ids": [a["id"]]}, expect=422)

    # A host both report stays while either does.
    sync(db, a["id"], export({}))
    h1 = hosts_by_name(api, inv)["h1"]
    assert h1["vars"] == {"color": "blue"} and [s["name"] for s in h1["sources"]] == ["b"]


def test_sourced_entries_are_read_only(api, inv, db):
    cred = api.post("/credentials", {"name": f"deploy-{uid()}", "username": "deploy", "password": "pw"})
    src = add_source(api, inv, "netbox")
    sync(db, src["id"], NETBOX)
    i = inv["id"]
    web = hosts_by_name(api, inv)["web1.example.com"]
    api.patch(f"/inventories/{i}/hosts/{web['id']}", {"vars": {"role": "x"}}, expect=409)
    api.patch(f"/inventories/{i}/hosts/{web['id']}", {"address": "10.9.9.9"}, expect=409)
    out = api.patch(f"/inventories/{i}/hosts/{web['id']}", {"credential_id": cred["id"]})
    assert out["credential_id"] == cred["id"]
    api.delete(f"/inventories/{i}/hosts/{web['id']}", expect=409)

    dc = groups_by_name(api, inv)["site_vienna-dc1"]
    api.patch(f"/inventories/{i}/groups/{dc['id']}", {"vars": {}}, expect=409)
    api.delete(f"/inventories/{i}/groups/{dc['id']}", expect=409)

    # Glodrik's own fields survive the next sync.
    sync(db, src["id"], NETBOX)
    assert hosts_by_name(api, inv)["web1.example.com"]["credential_id"] == cred["id"]


def test_hand_made_memberships_beside_sourced_ones(api, inv, db):
    src = add_source(api, inv, "netbox")
    sync(db, src["id"], NETBOX)
    i = inv["id"]
    api.post(f"/inventories/{i}/hosts", {"name": "extra", "address": "192.0.2.9"})
    # A hand-made group holding a sourced host.
    wave = api.post(f"/inventories/{i}/groups", {"name": "patch_wave_1", "hosts": ["web1.example.com"]})
    assert wave["hosts"] == ["web1.example.com"] and wave["sourced_hosts"] == []
    # A hand-made host in a sourced group; the sourced members stay whatever the body says.
    dc = groups_by_name(api, inv)["site_vienna-dc1"]
    out = api.patch(f"/inventories/{i}/groups/{dc['id']}", {"hosts": ["extra"]})
    assert out["hosts"] == ["db1.example.com", "extra", "web1.example.com"]

    # The source dropping a host it shares with a hand-made membership keeps the membership.
    sync(
        db,
        src["id"],
        export({"web1.example.com": {}, "db1.example.com": {}}, {"site_vienna-dc1": {"hosts": ["db1.example.com"]}}),
    )
    dc = groups_by_name(api, inv)["site_vienna-dc1"]
    assert dc["hosts"] == ["db1.example.com", "extra"] and dc["sourced_hosts"] == ["db1.example.com"]
    out = api.patch(f"/inventories/{i}/groups/{dc['id']}", {"hosts": []})
    assert out["hosts"] == ["db1.example.com"]
    assert groups_by_name(api, inv)["patch_wave_1"]["hosts"] == ["web1.example.com"]


def test_names_glodrik_cant_use_are_left_out(api, inv, db):
    src = add_source(api, inv, "files")
    long = "a" * 60 + ".very-long-subdomain.example.com"
    changes = sync(
        db,
        src["id"],
        export(
            {long: {}, "bad name": {}, "glodrik-gw-x": {}, "h2": {"ansible_port": "nope"}},
            {"has space": {"hosts": [long]}},
        ),
    )
    assert set(hosts_by_name(api, inv)) == {long, "h2"}
    assert hosts_by_name(api, inv)["h2"]["port"] is None
    assert sum("left out" in w for w in changes.warnings) == 3
    assert any("ignored port" in w for w in changes.warnings)


def test_a_cycle_changes_nothing(api, inv, db):
    src = add_source(api, inv, "files")
    sync(db, src["id"], export({"h1": {}}, {"a": {"hosts": ["h1"], "children": ["b"]}, "b": {}}))
    i = inv["id"]
    b = groups_by_name(api, inv)["b"]
    api.patch(f"/inventories/{i}/groups/{b['id']}", {"children": []})  # nothing hand-made yet
    other = add_source(api, inv, "other")
    with pytest.raises(inventories.SyncError, match="contain each other"):
        sync(db, other["id"], export({}, {"b": {"children": ["a"]}, "a": {}}))
    db.rollback()
    assert groups_by_name(api, inv)["a"]["children"] == ["b"] and groups_by_name(api, inv)["b"]["children"] == []


def test_removing_a_source_removes_what_only_it_holds(api, inv, db):
    a = add_source(api, inv, "a")
    b = add_source(api, inv, "b")
    sync(db, a["id"], export({"h1": {}, "h2": {}}))
    sync(db, b["id"], export({"h2": {}}))
    assert api.get(f"/inventories/{inv['id']}/sources/{a['id']}")["exclusive_host_count"] == 1
    api.delete(f"/inventories/{inv['id']}/sources/{a['id']}")
    assert list(hosts_by_name(api, inv)) == ["h2"]
    assert [x["name"] for x in api.get(f"/inventories/{inv['id']}/sources")] == ["b"]


def test_whole_project_as_a_source(api, client, worker, inv):
    """The path "/" reaches the worker as ".", which ansible-inventory takes."""
    src = add_source(api, inv, "whole", path="/")
    job = api.post(f"/inventories/{inv['id']}/sources/{src['id']}/sync", {})
    _start(client, worker, job)
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert spec["path"] == "."


def test_source_validation(api, inv):
    add_source(api, inv, "ok", path="inventory/netbox_inventory.yml")
    add_source(api, inv, "ok", expect=409)
    add_source(api, inv, "up", path="../outside.yml", expect=422)
    add_source(api, inv, "abs", path="/etc/hosts", expect=422)
    bad = add_source(api, inv, "bad", path="/etc/hosts", expect=422)
    assert "path must be relative to the project" in str(bad) and "playbook" not in str(bad)
    for i, (path, stored) in enumerate(
        [("/", "/"), (".", "/"), ("./", "/"), ("inventory/", "inventory"), ("./a//b", "a/b")]
    ):
        x = add_source(api, inv, f"path{i}", path=path)
        assert x["path"] == stored
        assert api.patch(f"/inventories/{inv['id']}/sources/{x['id']}", {"path": path})["path"] == stored
    ssh = api.post("/credentials", {"name": f"ssh-{uid()}", "username": "u", "password": "pw"})
    add_source(api, inv, "creds", credential_ids=[ssh["id"]], expect=422)
    add_source(api, inv, "proxy", proxy_credential_id=ssh["id"], expect=422)
    src = api.get(f"/inventories/{inv['id']}/sources")[0]
    out = api.patch(
        f"/inventories/{inv['id']}/sources/{src['id']}",
        {"update_on_launch": True, "update_cache_seconds": 600, "sync_after_project": True},
    )
    assert out["update_on_launch"] and out["update_cache_seconds"] == 600 and out["sync_after_project"]
    api.patch(f"/inventories/{inv['id']}/sources/{src['id']}", {"path": None}, expect=422)


def test_netbox_credentials(api, inv, settings):
    nb = api.post(
        "/credentials",
        {"name": f"nb-{uid()}", "kind": "netbox", "url": "https://netbox.example.com", "password": "tok3n"},
    )
    assert nb["url"] == "https://netbox.example.com" and nb["has_password"] and nb["environment"] is None
    api.post("/credentials", {"name": f"nb-{uid()}", "kind": "netbox", "password": "t"}, expect=422)  # no url
    api.post("/credentials", {"name": f"nb-{uid()}", "kind": "netbox", "url": "https://nb"}, expect=422)  # no token
    api.post(
        "/credentials",
        {"name": f"nb-{uid()}", "kind": "netbox", "url": "https://nb", "password": "t", "username": "u"},
        expect=422,
    )
    api.patch(f"/credentials/{nb['id']}", {"password": None}, expect=422)
    src = add_source(api, inv, "netbox", path="netbox_inventory.yml", credential_ids=[nb["id"]])
    assert src["credential_ids"] == [nb["id"]]
    # Two NetBox credentials would both set NETBOX_API.
    nb2 = api.post("/credentials", {"name": f"nb-{uid()}", "kind": "netbox", "url": "https://nb2", "password": "t"})
    add_source(api, inv, "two", credential_ids=[nb["id"], nb2["id"]], expect=422)


def test_environment_credentials(api, inv, settings):
    from glodrik_api import crypto

    entries = [
        {"name": "AWS_ACCESS_KEY_ID", "value": "AKIA"},
        {"name": "AWS_SECRET_ACCESS_KEY", "value": "s3cret"},
        {"name": "GCP_SERVICE_ACCOUNT_FILE", "file": True, "value": '{"type": "service_account"}'},
    ]
    env = api.post("/credentials", {"name": f"env-{uid()}", "kind": "environment", "environment": entries})
    assert env["environment"] == [
        {"name": "AWS_ACCESS_KEY_ID", "file": False},
        {"name": "AWS_SECRET_ACCESS_KEY", "file": False},
        {"name": "GCP_SERVICE_ACCOUNT_FILE", "file": True},
    ]
    assert "s3cret" not in str(env)

    def stored(cid):
        from sqlalchemy import create_engine

        engine = create_engine(settings.database_url)
        with Session(engine) as session:
            c = session.get(m.Credential, uuid.UUID(cid))
            out = crypto.decrypt(settings.secret_key, c.id, c.secret)
        engine.dispose()
        return out["environment"]

    assert stored(env["id"])["AWS_SECRET_ACCESS_KEY"] == "s3cret"
    # A change without a value keeps the stored one; a new entry needs one; left out entries go.
    out = api.patch(
        f"/credentials/{env['id']}",
        {"environment": [{"name": "AWS_ACCESS_KEY_ID", "value": "AKIB"}, {"name": "AWS_SECRET_ACCESS_KEY"}]},
    )
    assert [e["name"] for e in out["environment"]] == ["AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"]
    assert stored(env["id"]) == {"AWS_ACCESS_KEY_ID": "AKIB", "AWS_SECRET_ACCESS_KEY": "s3cret"}
    api.patch(f"/credentials/{env['id']}", {"environment": [{"name": "NEW_ONE"}]}, expect=422)
    api.patch(f"/credentials/{env['id']}", {"environment": []}, expect=422)
    api.patch(f"/credentials/{env['id']}", {"environment": None}, expect=422)
    # Names: shell-like, once each, not Glodrik's own or Ansible's.
    for bad in (
        "1X",
        "A-B",
        "ANSIBLE_INVENTORY_UNPARSED_FAILED",
        "PATH",
        "LD_PRELOAD",
        "NETBOX_TOKEN",
        "PYTHONPATH",
        "https_proxy",
        "GLODRIK_JOB",
        "GLODRIK_REPORT_TOKEN",
        "GLODRIK_URL_X",
    ):
        api.post(
            "/credentials",
            {"name": f"env-{uid()}", "kind": "environment", "environment": [{"name": bad, "value": "x"}]},
            expect=422,
        )
    api.post(
        "/credentials",
        {
            "name": f"env-{uid()}",
            "kind": "environment",
            "environment": [{"name": "A", "value": "x"}, {"name": "A", "value": "y"}],
        },
        expect=422,
    )
    api.post(
        "/credentials",
        {"name": f"env-{uid()}", "kind": "environment", "password": "x", "environment": [{"name": "A", "value": "x"}]},
        expect=422,
    )
    # Only environment credentials have entries.
    api.post(
        "/credentials",
        {"name": f"ssh-{uid()}", "username": "u", "password": "pw", "environment": [{"name": "A", "value": "x"}]},
        expect=422,
    )
    add_source(api, inv, "aws", path="aws_ec2.yml", credential_ids=[env["id"]])
    # Two credentials setting the same variable can't be used together.
    other = api.post(
        "/credentials",
        {"name": f"env-{uid()}", "kind": "environment", "environment": [{"name": "AWS_ACCESS_KEY_ID", "value": "x"}]},
    )
    add_source(api, inv, "both", credential_ids=[env["id"], other["id"]], expect=422)


def test_launch_gets_the_layers(api, inv, db, client, worker):
    src = add_source(api, inv, "netbox")
    sync(db, src["id"], NETBOX)
    template = api.post(
        "/templates",
        {
            "name": f"tmpl-{uid()}",
            "project_id": inv["project"]["id"],
            "playbook": "site.yml",
            "limit": "all",
            "inventory_id": inv["id"],
            "execution_environment_id": ee_for(api, inv["id"]),
        },
    )
    job = api.post(f"/templates/{template['id']}/launch", {})
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    web = spec["inventory"]["hosts"]["web1.example.com"]
    assert (web["address"], web["port"], web["vars"]) == ("10.0.0.11", 2222, WEB_VARS)
    assert spec["inventory"]["groups"]["site_vienna-dc1"]["priority"] == 3
    assert spec["inventory"]["vars"] == {"dns": "10.0.0.53"}

    import sys

    from test_resources import WORKER_SRC

    sys.path.insert(0, str(WORKER_SRC))
    try:
        from glodrik_worker.jobdir import inventory
        from glodrik_worker.spec import parse
    finally:
        sys.path.remove(str(WORKER_SRC))
    rendered = inventory(parse(spec))
    assert rendered["all"]["vars"]["dns"] == "10.0.0.53"
    assert rendered["all"]["children"]["site_vienna-dc1"]["vars"]["ansible_group_priority"] == 3


def test_certificate_for_sourced_hosts_behind_a_gateway(api, inv, db, client, worker, tmp_path):
    """A sourced host's address and port are the source's (as the job's spec has them), also for the gateway
    certificate: the worker asks for those, and the API allows them."""
    import subprocess

    src = add_source(api, inv, "netbox")
    sync(db, src["id"], NETBOX)
    gw = api.post("/gateways", {"name": f"gw-{uid()}", "address": "192.0.2.50"})
    web = hosts_by_name(api, inv)["web1.example.com"]
    api.patch(f"/inventories/{inv['id']}/hosts/{web['id']}", {"gateway_id": gw["id"]})
    template = api.post(
        "/templates",
        {
            "name": f"tmpl-{uid()}",
            "project_id": inv["project"]["id"],
            "playbook": "site.yml",
            "limit": "all",
            "inventory_id": inv["id"],
            "execution_environment_id": ee_for(api, inv["id"]),
        },
    )
    job = api.post(f"/templates/{template['id']}/launch", {})
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    host = spec["inventory"]["hosts"]["web1.example.com"]
    assert (host["address"], host["port"], host["gateway"]) == ("10.0.0.11", 2222, gw["id"])
    _start(client, worker, job)
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(tmp_path / "k")], check=True)
    r = client.post(
        f"/api/internal/jobs/{job['id']}/certificate",
        headers=worker,
        json={"public_key": (tmp_path / "k.pub").read_text(), "destinations": ["10.0.0.11:2222"]},
    )
    assert r.status_code == 200, r.text


def _start(client, worker, job):
    """Acts as the worker "w", which the job was dispatched to."""
    r = client.post(f"/api/internal/jobs/{job['id']}/start", json={"worker": "w"}, headers=worker)
    assert r.status_code == 200, r.text


def _finish(client, worker, job, **body):
    r = client.post(
        f"/api/internal/jobs/{job['id']}/finish", json={"status": "successful", "rc": 0, **body}, headers=worker
    )
    assert r.status_code == 200, r.text
    return r.json()


def _worker_spec():
    import sys

    from test_resources import WORKER_SRC

    sys.path.insert(0, str(WORKER_SRC))
    try:
        from glodrik_worker import spec as worker_spec
    finally:
        sys.path.remove(str(WORKER_SRC))
    return worker_spec


def test_sync_job(api, inv, db, client, worker):
    nb = api.post(
        "/credentials",
        {"name": f"nb-{uid()}", "kind": "netbox", "url": "https://netbox.example.com", "password": "tok3n"},
    )
    env = api.post(
        "/credentials",
        {
            "name": f"env-{uid()}",
            "kind": "environment",
            "environment": [
                {"name": "VMWARE_PASSWORD", "value": "vpw"},
                {"name": "KUBECONFIG", "file": True, "value": "apiVersion: v1\n"},
            ],
        },
    )
    src = add_source(
        api, inv, "netbox", path="netbox_inventory.yml", credential_ids=[nb["id"], env["id"]], timeout_seconds=120
    )
    job = api.post(f"/inventories/{inv['id']}/sources/{src['id']}/sync", {})
    assert (job["kind"], job["inventory_source_id"], job["inventory_id"]) == ("inventory_sync", src["id"], inv["id"])
    assert job["status"] == "pending" and job["timeout_seconds"] == 120 and job["project_revision"] is None
    api.post(f"/inventories/{inv['id']}/sources/{src['id']}/sync", {}, expect=409)  # one at a time
    assert api.get(f"/inventories/{inv['id']}/sources/{src['id']}")["sync_status"] == "pending"

    _start(client, worker, job)
    assert api.get(f"/inventories/{inv['id']}/sources/{src['id']}")["sync_status"] == "running"
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert spec["kind"] == "inventory_sync" and spec["path"] == "netbox_inventory.yml"
    assert spec["project_dir"] == inv["project"]["path"]
    assert spec["environment"] == {
        "NETBOX_API": "https://netbox.example.com",
        "NETBOX_TOKEN": "tok3n",
        "VMWARE_PASSWORD": "vpw",
    }
    assert spec["files"] == {"KUBECONFIG": "apiVersion: v1\n"}
    parsed = _worker_spec().parse_any(spec)
    assert parsed.path == "netbox_inventory.yml" and "tok3n" in parsed.secrets()

    data = export(
        {"web1": {"ansible_host": "10.0.0.1", "ansible_user": "root"}, "db1": {}}, {"web": {"hosts": ["web1"]}}
    )
    done = _finish(client, worker, job, inventory=data)
    assert done["status"] == "successful"
    assert done["inventory_changes"]["hosts_added"] == 2 and done["inventory_changes"]["groups_added"] == 1
    assert any("ansible_user" in w for w in done["warnings"])
    assert set(hosts_by_name(api, inv)) == {"web1", "db1"}
    out = api.get(f"/inventories/{inv['id']}/sources/{src['id']}")
    assert out["sync_status"] == "successful" and out["synced_at"] and out["sync_job_id"] == job["id"]

    # Relaunching syncs again; a result that can't be applied fails the sync and changes nothing.
    again = api.post(f"/jobs/{job['id']}/relaunch", {})
    assert again["kind"] == "inventory_sync" and again["trigger"] == "relaunch"
    _start(client, worker, again)
    cycle = export({"web1": {}}, {"a": {"children": ["b"]}, "b": {"children": ["a"]}})
    done = _finish(client, worker, again, inventory=cycle)
    assert done["status"] == "failed" and "can't be used" in done["error"]
    assert set(hosts_by_name(api, inv)) == {"web1", "db1"}
    out = api.get(f"/inventories/{inv['id']}/sources/{src['id']}")
    assert out["sync_status"] == "failed" and "can't be used" in out["sync_error"]

    # A failed sync leaves the inventory alone; a canceled pending one never runs.
    third = api.post(f"/inventories/{inv['id']}/sources/{src['id']}/sync", {})
    _start(client, worker, third)
    done = _finish(client, worker, third, status="failed", rc=2, error="Authentication failed")
    assert done["status"] == "failed" and set(hosts_by_name(api, inv)) == {"web1", "db1"}
    fourth = api.post(f"/inventories/{inv['id']}/sources/{src['id']}/sync", {})
    assert api.post(f"/jobs/{fourth['id']}/cancel", {}, expect=200)["status"] == "canceled"
    assert api.get(f"/inventories/{inv['id']}/sources/{src['id']}")["sync_status"] == "canceled"

    # Listed with the syncs.
    listed = api.get(f"/jobs?template=sync&inventory={inv['id']}")
    rows = listed["items"] if isinstance(listed, dict) else listed
    assert {j["id"] for j in rows} >= {job["id"], again["id"], third["id"], fourth["id"]}


def test_sync_needs_a_synced_project(api, inv):
    project = api.post("/projects", {"name": f"git-{uid()}", "url": "https://git.example.com/inv.git"})
    src = api.post(
        f"/inventories/{inv['id']}/sources", {"name": "git", "project_id": project["id"], "path": "hosts.yml"}
    )
    api.post(f"/inventories/{inv['id']}/sources/{src['id']}/sync", {}, expect=409)


C1, C2 = "1" * 40, "2" * 40


def _sync_project(api, client, worker, project, revision):
    job = api.post(f"/projects/{project['id']}/sync", {})
    _start(client, worker, job)
    _finish(client, worker, job, event_count=0, project_revision=revision, playbooks=["site.yml"])
    return job


def _cancel(api, *jobs):
    """Jobs of commits no test worker has stay pending for the rest of the session: tidy up."""
    for j in jobs:
        api.post(f"/jobs/{j['id']}/cancel", {}, expect=200)


def _source_syncs(api, inv, src):
    rows = api.get(f"/jobs?template=sync&inventory={inv['id']}")
    rows = rows["items"] if isinstance(rows, dict) else rows
    return [j for j in rows if j.get("inventory_source_id") == src["id"]]


def test_sync_after_the_project(api, inv, client, worker):
    project = api.post("/projects", {"name": f"git-{uid()}", "url": "https://git.example.com/inv.git"})
    after = api.post(
        f"/inventories/{inv['id']}/sources",
        {"name": "after", "project_id": project["id"], "path": "hosts.yml", "sync_after_project": True},
    )
    alone = api.post(
        f"/inventories/{inv['id']}/sources", {"name": "alone", "project_id": project["id"], "path": "hosts.yml"}
    )
    # A new commit syncs the source, with the project sync's commit; the same commit doesn't.
    _sync_project(api, client, worker, project, C1)
    out = api.get(f"/inventories/{inv['id']}/sources/{after['id']}")
    assert out["sync_status"] == "pending"
    first = api.get(f"/jobs/{out['sync_job_id']}")
    assert (first["trigger"], first["project_revision"]) == ("project", C1)
    assert api.get(f"/inventories/{inv['id']}/sources/{alone['id']}")["sync_job_id"] is None
    _start(client, worker, first)
    _finish(client, worker, first, inventory=export({"web1": {}}))
    _sync_project(api, client, worker, project, C1)
    assert len(_source_syncs(api, inv, after)) == 1

    # A new commit while the source syncs: it syncs again with that commit when the running sync ends.
    second = api.post(f"/inventories/{inv['id']}/sources/{after['id']}/sync", {})
    _start(client, worker, second)
    _sync_project(api, client, worker, project, C2)
    assert len(_source_syncs(api, inv, after)) == 2
    _finish(client, worker, second, status="failed", rc=1, error="Host not found")
    out = api.get(f"/inventories/{inv['id']}/sources/{after['id']}")
    third = api.get(f"/jobs/{out['sync_job_id']}")
    assert third["id"] not in (first["id"], second["id"])
    assert (third["trigger"], third["project_revision"], third["status"]) == ("project", C2, "pending")
    _cancel(api, third)  # no worker has C2


def test_branch_limit_and_verbosity(api, inv, client, worker):
    project = api.post("/projects", {"name": f"git-{uid()}", "url": "https://git.example.com/inv.git"})
    body = {"name": "feature", "project_id": project["id"], "path": "hosts.yml", "branch": "feature"}
    out = api.post(f"/inventories/{inv['id']}/sources", body, expect=422)
    assert out["detail"] == "branch: needs a git project that allows a branch per template"
    api.patch(f"/projects/{project['id']}", {"allow_branch_override": True})
    out = api.post(f"/inventories/{inv['id']}/sources", {**body, "sync_after_project": True}, expect=422)
    assert out["detail"].startswith("sync_after_project:")
    src = api.post(f"/inventories/{inv['id']}/sources", {**body, "limit": " !web ", "verbosity": 2})
    assert (src["branch"], src["limit"], src["verbosity"]) == ("feature", "!web", 2)
    api.patch(f"/inventories/{inv['id']}/sources/{src['id']}", {"verbosity": 6}, expect=422)
    api.patch(f"/inventories/{inv['id']}/sources/{src['id']}", {"limit": None}, expect=422)

    # The project was never synced: the source's branch is, first; the source's sync waits for it.
    job = api.post(f"/inventories/{inv['id']}/sources/{src['id']}/sync", {})
    assert (job["status"], job["project_branch"], job["limit"], job["verbosity"]) == ("waiting", "feature", "!web", 2)
    branch_sync = api.get(f"/jobs/{job['sync_job_id']}")
    assert (branch_sync["kind"], branch_sync["project_branch"]) == ("project_sync", "feature")
    _start(client, worker, branch_sync)
    _finish(client, worker, branch_sync, event_count=0, project_revision=C1, playbooks=["site.yml"])
    job = api.get(f"/jobs/{job['id']}")
    assert (job["status"], job["project_revision"]) == ("pending", C1)
    assert api.get(f"/projects/{project['id']}")["revision"] is None  # a branch's sync leaves the project alone
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert (spec["project_revision"], spec["limit"], spec["verbosity"]) == (C1, "!web", 2)
    assert _worker_spec().parse_any(spec).limit == "!web"
    _cancel(api, job)  # no worker has C1

    # The branch's sync fails: so does the source's, and the source says so.
    job = api.post(f"/inventories/{inv['id']}/sources/{src['id']}/sync", {})
    branch_sync = api.get(f"/jobs/{job['sync_job_id']}")
    _start(client, worker, branch_sync)
    _finish(client, worker, branch_sync, status="failed", rc=128, error="Remote branch feature not found")
    job = api.get(f"/jobs/{job['id']}")
    assert job["status"] == "error" and job["error"].startswith("the project sync before this job ended failed")
    out = api.get(f"/inventories/{inv['id']}/sources/{src['id']}")
    assert out["sync_status"] == "error" and out["sync_job_id"] == job["id"]

    # The project stops allowing branches: the source's next sync is refused.
    api.patch(f"/projects/{project['id']}", {"allow_branch_override": False})
    out = api.post(f"/inventories/{inv['id']}/sources/{src['id']}/sync", {}, expect=409)
    assert "doesn't allow a branch per template any more" in out["detail"]


def test_update_on_launch(api, inv, client, worker):
    src = add_source(api, inv, "onlaunch", update_on_launch=True)
    add_source(api, inv, "manual-only")
    template = api.post(
        "/templates",
        {
            "name": f"tmpl-{uid()}",
            "project_id": inv["project"]["id"],
            "playbook": "site.yml",
            "limit": "all",
            "inventory_id": inv["id"],
            "execution_environment_id": ee_for(api, inv["id"]),
        },
    )
    # A launch waits for a new sync; a second launch waits for the same one.
    job = api.post(f"/templates/{template['id']}/launch", {})
    assert job["status"] == "waiting" and job["sync_job_id"] is None and len(job["inventory_sync_ids"]) == 1
    sync_job = api.get(f"/jobs/{job['inventory_sync_ids'][0]}")
    assert (sync_job["inventory_source_id"], sync_job["trigger"]) == (src["id"], "launch")
    other = api.post(f"/templates/{template['id']}/launch", {})
    assert other["inventory_sync_ids"] == job["inventory_sync_ids"]
    _start(client, worker, sync_job)
    _finish(client, worker, sync_job, inventory=export({"web1": {"ansible_host": "10.0.0.1"}}))
    assert api.get(f"/jobs/{job['id']}")["status"] == "pending"
    assert api.get(f"/jobs/{other['id']}")["status"] == "pending"
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert spec["inventory"]["hosts"]["web1"]["address"] == "10.0.0.1"

    # Within the cache time, no sync.
    api.patch(f"/inventories/{inv['id']}/sources/{src['id']}", {"update_cache_seconds": 3600})
    cached = api.post(f"/templates/{template['id']}/launch", {})
    assert cached["status"] == "pending" and cached["inventory_sync_ids"] == []

    # A failed sync fails the waiting job with its reason; a canceled one cancels it.
    api.patch(f"/inventories/{inv['id']}/sources/{src['id']}", {"update_cache_seconds": 0})
    job = api.post(f"/templates/{template['id']}/launch", {})
    sync_job = api.get(f"/jobs/{job['inventory_sync_ids'][0]}")
    _start(client, worker, sync_job)
    _finish(client, worker, sync_job, status="failed", rc=1, error="Authentication failed")
    failed = api.get(f"/jobs/{job['id']}")
    assert failed["status"] == "error"
    assert "inventory source onlaunch" in failed["error"] and "Authentication failed" in failed["error"]
    job = api.post(f"/templates/{template['id']}/launch", {})
    api.post(f"/jobs/{job['inventory_sync_ids'][0]}/cancel", {}, expect=200)
    assert api.get(f"/jobs/{job['id']}")["status"] == "canceled"


def test_update_on_launch_with_a_project_sync(api, inv, client, worker):
    project = api.post(
        "/projects", {"name": f"git-{uid()}", "url": "https://git.example.com/infra.git", "update_on_launch": True}
    )
    _sync_project(api, client, worker, project, C1)
    src = api.post(
        f"/inventories/{inv['id']}/sources",
        {"name": "git", "project_id": project["id"], "path": "hosts.yml", "update_on_launch": True},
    )
    template = api.post(
        "/templates",
        {
            "name": f"tmpl-{uid()}",
            "project_id": project["id"],
            "playbook": "site.yml",
            "limit": "all",
            "inventory_id": inv["id"],
            "execution_environment_id": ee_for(api, inv["id"]),
        },
    )
    # Both syncs run; the job goes on when the last one succeeds, whichever that is.
    job = api.post(f"/templates/{template['id']}/launch", {})
    assert job["status"] == "waiting" and job["sync_job_id"] and len(job["inventory_sync_ids"]) == 1
    inv_sync = api.get(f"/jobs/{job['inventory_sync_ids'][0]}")
    assert inv_sync["project_revision"] == C1  # the commit as it was when the source sync started
    _start(client, worker, inv_sync)
    _finish(client, worker, inv_sync, inventory=export({"web1": {}}))
    assert api.get(f"/jobs/{job['id']}")["status"] == "waiting"
    project_sync = api.get(f"/jobs/{job['sync_job_id']}")
    _start(client, worker, project_sync)
    _finish(client, worker, project_sync, event_count=0, project_revision=C2, playbooks=["site.yml"])
    done = api.get(f"/jobs/{job['id']}")
    assert (done["status"], done["project_revision"]) == ("pending", C2)

    # Launching again with the same commit doesn't sync the inventory.
    again = api.post(f"/jobs/{job['id']}/relaunch", {"revision": "same"})
    assert again["status"] == "pending" and again["inventory_sync_ids"] == []
    assert api.get(f"/inventories/{inv['id']}/sources/{src['id']}")["sync_job_id"] == inv_sync["id"]
    _cancel(api, done, again)


def test_inventories_list_shows_sources(api, inv, client, worker):
    api.post(f"/inventories/{inv['id']}/hosts", {"name": "hand", "address": "10.0.0.5"})
    src = add_source(api, inv, "static")
    job = api.post(f"/inventories/{inv['id']}/sources/{src['id']}/sync", {})
    out = api.get(f"/inventories/{inv['id']}")
    assert out["manual_host_count"] == 1
    assert [(x["name"], x["sync_status"], x["sync_job_id"]) for x in out["sources"]] == [
        ("static", "pending", job["id"])
    ]
    assert out["sources"][0]["sync_started_at"]
    _start(client, worker, job)
    _finish(client, worker, job, status="failed", rc=1, error="Host not found")
    listed = next(i for i in api.get("/inventories") if i["id"] == inv["id"])
    assert (listed["sources"][0]["sync_status"], listed["sources"][0]["sync_error"]) == ("failed", "Host not found")

    from datetime import UTC, datetime, timedelta

    now = datetime.now(UTC)
    q = {"start": (now - timedelta(days=1)).isoformat(), "end": (now + timedelta(minutes=1)).isoformat()}
    from urllib.parse import urlencode

    days = api.get(f"/inventories/sync-activity?{urlencode(q)}")
    assert sum(d["failed"] for d in days) >= 1 and sum(d["runs"] for d in days) >= 1
    by_inventory = api.get(f"/inventories/sync-activity?{urlencode(q)}&by_inventory=true")
    assert sum(d["failed"] for d in by_inventory if d["object_id"] == inv["id"]) == 1
    assert sum(d["runs"] for d in by_inventory) == sum(d["runs"] for d in days)


def test_inventory_vars_come_first(api, inv, db, client, worker):
    api.patch(f"/inventories/{inv['id']}", {"vars": {"dns": "10.0.0.1", "ntp": "pool.ntp.org"}})
    api.patch(f"/inventories/{inv['id']}", {"vars": {"ansible_user": "root"}}, expect=422)
    out = api.get(f"/inventories/{inv['id']}")
    assert out["vars"] == out["vars_in_effect"] == {"dns": "10.0.0.1", "ntp": "pool.ntp.org"}
    src = add_source(api, inv, "netbox")
    sync(db, src["id"], export({"web1": {}}, all_vars={"dns": "10.0.0.53"}))
    out = api.get(f"/inventories/{inv['id']}")
    assert out["vars"]["dns"] == "10.0.0.1" and out["vars_in_effect"] == {"dns": "10.0.0.53", "ntp": "pool.ntp.org"}
    # Each source's group_vars/all as its layer, in order; a source without any isn't listed.
    add_source(api, inv, "empty")
    assert api.get(f"/inventories/{inv['id']}")["source_vars"] == [
        {"id": src["id"], "name": "netbox", "position": 1, "vars": {"dns": "10.0.0.53"}}
    ]
    assert "source_vars" not in api.get("/inventories")[0] or api.get("/inventories")[0]["source_vars"] is None
    template = api.post(
        "/templates",
        {
            "name": f"tmpl-{uid()}",
            "project_id": inv["project"]["id"],
            "playbook": "site.yml",
            "limit": "all",
            "inventory_id": inv["id"],
            "execution_environment_id": ee_for(api, inv["id"]),
        },
    )
    job = api.post(f"/templates/{template['id']}/launch", {})
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert spec["inventory"]["vars"] == {"dns": "10.0.0.53", "ntp": "pool.ntp.org"}
    # Encrypted values are kept as Ansible's JSON writes them (the UI shows them as !vault).
    vaulted = {"__ansible_vault": "$ANSIBLE_VAULT;1.1;AES256\n6162\n"}
    assert api.patch(f"/inventories/{inv['id']}", {"vars": {"secret": vaulted}})["vars"] == {"secret": vaulted}


def test_reserved_variables_are_listed(api):
    reserved = api.get("/variables/reserved")
    names = reserved["names"]
    assert "ansible_user" in names and "ansible_connection" in names and names == sorted(names)
    assert "ansible_port" in names and reserved["allowed"] == {"ansible_connection": ["local"]}
    inventory = api.get("/variables/reserved?of=inventory")
    assert "ansible_port" not in inventory["names"] and "ansible_user" in inventory["names"]
    assert inventory["allowed"] == {"ansible_connection": ["ssh", "local", "psrp", "winrm"]}
    assert "ansible_port" in api.get("/variables/reserved?of=host")["names"]  # it has a field
    assert "glodrik_gateway" in inventory["names"] and "glodrik_gateway" not in names  # sources set it by name


def test_sync_keeps_a_local_connection(api, inv, db):
    """A source's ansible_connection: local stays (as ansible-core 2.19 and later mark it, too); no warning."""
    src = add_source(api, inv, "local")
    changes = sync(db, src["id"], export({"localhost": {"ansible_connection": {"__ansible_unsafe": "local"}}}, {}))
    assert changes.warnings == []
    assert hosts_by_name(api, inv)["localhost"]["vars"] == {"ansible_connection": {"__ansible_unsafe": "local"}}


def test_connection_variables(api, inv, db):
    """Hosts, groups and inventories may say how hosts are connected to, not with whose login; jobs only "local"."""
    here = f"/inventories/{inv['id']}"
    winrm = {"ansible_connection": "ansible.builtin.winrm", "ansible_winrm_transport": "ntlm"}
    host = api.post(f"{here}/hosts", {"name": "win", "address": "10.0.0.5", "vars": winrm})
    assert host["vars"] == winrm and host["port"] is None
    group = api.post(f"{here}/groups", {"name": "windows", "vars": {**winrm, "ansible_port": 5985}})
    assert group["vars"]["ansible_port"] == 5985
    api.patch(here, {"vars": {"ansible_psrp_cert_validation": "ignore"}})
    for of, variables, why in (
        ("hosts", {"ansible_connection": "docker"}, "ansible_connection only as ssh, local, psrp, winrm"),
        ("hosts", {"ansible_port": 5985}, "ansible_port"),  # its field
        ("hosts", {"ansible_winrm_password": "x"}, "ansible_winrm_password"),
        ("groups", {"ansible_psrp_certificate_pem": "/x"}, "ansible_psrp_certificate_pem"),
        ("groups", {"ansible_winrm_transport": "{{ t }}"}, "templates can't be used for connections"),
    ):
        body = {"name": f"x-{len(variables)}" if of == "hosts" else "x", "vars": variables}
        r = api.post(f"{here}/{of}", {**body, **({"address": "10.0.0.6"} if of == "hosts" else {})}, expect=422)
        assert why in str(r)

    src = add_source(api, inv, "windows")
    changes = sync(
        db,
        src["id"],
        export(
            {"w1": {"ansible_port": 5985}},
            {"dc": {"hosts": ["w1"], "vars": {**winrm, "ansible_port": 5986, "ansible_password": "x"}}},
        ),
    )
    assert [w.split(";")[0] for w in changes.warnings] == ["group dc: ignored ansible_password"]
    assert hosts_by_name(api, inv)["w1"]["port"] == 5985
    assert groups_by_name(api, inv)["dc"]["vars"] == {**winrm, "ansible_port": 5986}


LOGINS = {
    "netbox": {"url": "https://netbox.example.com", "password": "tok3n-netbox"},
    "foreman": {"url": "https://satellite.example.com/", "username": "admin", "password": "pw-foreman"},
    "aws": {"username": "AKIAEXAMPLE", "password": "aws-secret"},
    "checkmk": {"url": "https://cmk.example.com/prod", "username": "automation", "password": "cmk-secret"},
}


@pytest.mark.parametrize(
    "kind,file,options,environment,public",
    [
        (
            "netbox",
            "netbox_inventory.yml",
            {"group_by": ["site"]},
            {"NETBOX_API": "https://netbox.example.com", "NETBOX_TOKEN": "tok3n-netbox"},
            [],
        ),
        (
            "foreman",
            "foreman.yml",
            {"want_facts": True, "compose": {"ansible_host": "foreman_ip"}},
            {
                "FOREMAN_SERVER": "https://satellite.example.com",
                "FOREMAN_USER": "admin",
                "FOREMAN_PASSWORD": "pw-foreman",
            },
            ["FOREMAN_SERVER", "FOREMAN_USER"],
        ),
        (
            "aws",
            "aws_ec2.yml",
            {"regions": ["eu-central-1"]},
            {"AWS_ACCESS_KEY_ID": "AKIAEXAMPLE", "AWS_SECRET_ACCESS_KEY": "aws-secret"},
            [],
        ),
        (
            "checkmk",
            "checkmk.yml",
            {"folder": "/linux"},
            {
                "CHECKMK_VAR_SERVER_URL": "https://cmk.example.com",
                "CHECKMK_VAR_SITE": "prod",
                "CHECKMK_VAR_API_USER": "automation",
                "CHECKMK_VAR_API_SECRET": "cmk-secret",
            },
            ["CHECKMK_VAR_SERVER_URL", "CHECKMK_VAR_SITE", "CHECKMK_VAR_API_USER"],
        ),
    ],
)
def test_source_without_a_project(api, client, worker, inv, kind, file, options, environment, public):
    cred = api.post("/credentials", {"name": f"{kind}-{uid()}", "kind": kind, **LOGINS[kind]})
    path = f"/inventories/{inv['id']}/sources"
    body = {"name": kind, "kind": kind, "options": options, "credential_ids": [cred["id"]]}
    src = api.post(path, body)
    assert (src["kind"], src["options"], src["project_id"], src["path"]) == (kind, options, None, "")
    job = api.post(f"{path}/{src['id']}/sync", {})
    assert job["project_id"] is None
    _start(client, worker, job)
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert spec["path"] == spec["source_file"]["name"] == file
    content = json.loads(spec["source_file"]["content"])
    assert content.pop("plugin") and {k: content[k] for k in options} == options
    assert content.get("use_deprecated_tags") == (False if kind == "aws" else None)
    assert spec["environment"] == environment and spec["environment_public"] == public and spec["vaults"] == []
    parsed = _worker_spec().parse_any(spec)
    assert not set(parsed.secrets()) & {environment[p] for p in public}
    _finish(client, worker, job, inventory=NETBOX)
    assert api.get(f"{path}/{src['id']}")["sync_status"] == "successful" and len(hosts_by_name(api, inv)) == 2


def test_source_without_a_project_validation(api, inv):
    cred = {k: api.post("/credentials", {"name": f"{k}-{uid()}", "kind": k, **v}) for k, v in LOGINS.items()}
    path = f"/inventories/{inv['id']}/sources"

    def add(kind, expect=422, **kw):
        body = {"name": f"x-{uid()}", "kind": kind, "credential_ids": [cred[kind]["id"]], **kw}
        return api.post(path, body, expect=expect)

    # No server, login or file among the options: the credential's secret stays with its server.
    add("netbox", options={"api_endpoint": "https://evil.example.com"})
    add("foreman", options={"url": "https://evil.example.com"})
    add("foreman", options={"foreman": {"url": "https://evil.example.com"}})
    add("aws", options={"endpoint_url": "https://evil.example.com"})
    add("aws", options={"endpoint": "https://evil.example.com"})
    add("checkmk", options={"server_url": "https://evil.example.com"})
    add("checkmk", options={"plugin": "ansible.builtin.script"})
    add("netbox", options={"cache_connection": "/etc"})
    # Its own credential, once, and no project.
    add("foreman", credential_ids=[])
    add("foreman", credential_ids=[cred["netbox"]["id"]])
    add("foreman", project_id=inv["project"]["id"], path="x.yml")
    add("foreman", sync_after_project=True)
    api.post(path, {"name": "x", "kind": "vmware"}, expect=422)
    src = add("foreman", expect=201)
    api.patch(f"{path}/{src['id']}", {"kind": "aws"}, expect=422)
    api.patch(f"{path}/{src['id']}", {"options": {"url": "https://evil.example.com"}}, expect=422)
    assert api.patch(f"{path}/{src['id']}", {"options": {"want_facts": True}})["options"] == {"want_facts": True}
    # A project's source takes no options and needs its project.
    api.post(path, {"name": "p", "path": "x.yml"}, expect=422)
    add_source(api, inv, "p", options={"a": 1}, expect=422)


def test_application_credentials_validation(api):
    def add(kind, expect=422, **kw):
        api.post("/credentials", {"name": f"c-{uid()}", "kind": kind, **LOGINS[kind], **kw}, expect=expect)

    add("foreman", url=None)
    add("foreman", username="")
    add("foreman", password=None)
    add("aws", url="https://aws.example.com")
    add("aws", username="")
    add("checkmk", url="https://cmk.example.com")
    add("checkmk", url="https://cmk.example.com/")
    add("checkmk", url="https://cmk.example.com/a/site", expect=201)


def _machine(api, name):
    return api.post("/credentials", {"name": name, "kind": "ssh", "username": "u", "password": "p"})


def _template(api, inv):
    return api.post(
        "/templates",
        {
            "name": f"tmpl-{uid()}",
            "project_id": inv["project"]["id"],
            "playbook": "site.yml",
            "limit": "all",
            "inventory_id": inv["id"],
            "execution_environment_id": ee_for(api, inv["id"]),
        },
    )


def test_credentials_and_gateways_by_name(api, inv, db, client, worker):
    """glodrik_credential and glodrik_gateway name Glodrik's objects: fields, not variables. A source's beat the ones
    set by hand, which come back when it no longer sets them; "all" is the whole inventory's."""
    tag = uid()
    cred, other = _machine(api, f"linux-{tag}"), _machine(api, f"admin-{tag}")
    dmz = api.post("/gateways", {"name": f"dmz-{tag}", "address": "192.0.2.60"})
    site = api.post("/gateways", {"name": f"site-{tag}", "address": "192.0.2.61"})
    src = add_source(api, inv, "git")
    data = export(
        {
            "web1": {"glodrik_gateway": f"dmz-{tag}", "role": "web"},
            "db1": {"role": "db"},
            "lone": {"glodrik_credential": "missing"},
        },
        {"dbs": {"hosts": ["db1"], "vars": {"glodrik_credential": f"admin-{tag}"}}},
        {"glodrik_gateway": f"site-{tag}", "glodrik_credential": f"linux-{tag}"},
    )
    changes = sync(db, src["id"], data)
    assert any("glodrik_credential 'missing'" in w and "host lone" in w for w in changes.warnings), changes.warnings
    hosts = hosts_by_name(api, inv)
    assert hosts["web1"]["vars"] == {"role": "web"}
    assert hosts["web1"]["sourced_gateway"] == {"id": dmz["id"], "source": {"id": src["id"], "name": "git"}}
    assert hosts["lone"]["sourced_credential"] is None
    assert groups_by_name(api, inv)["dbs"]["sourced_credential"]["id"] == other["id"]
    whole = api.get(f"/inventories/{inv['id']}")
    assert (whole["sourced_gateway"]["id"], whole["sourced_credential"]["id"]) == (site["id"], cred["id"])
    assert "glodrik_gateway" not in whole["vars_in_effect"]
    assert sync(db, src["id"], data).hosts_changed == 0

    # Set by hand too: the source's wins.
    api.patch(f"/inventories/{inv['id']}/hosts/{hosts['web1']['id']}", {"gateway_id": site["id"]})
    spec = client.get(
        f"/api/internal/jobs/{api.post(f'/templates/{_template(api, inv)["id"]}/launch', {})['id']}/spec",
        headers=worker,
    ).json()
    web, db1 = spec["inventory"]["hosts"]["web1"], spec["inventory"]["hosts"]["db1"]
    assert (web["gateway"], web["gateway_from"]) == (dmz["id"], "source git")
    assert db1["gateway"] is None and db1["credential"] is None
    assert spec["inventory"]["groups"]["dbs"]["credential"] == other["id"]
    assert (spec["inventory"]["gateway"], spec["inventory"]["gateway_from"]) == (site["id"], "source git")
    assert (spec["default_credential"], spec["default_credential_from"]) == (cred["id"], "inventory")
    parsed = _worker_spec().parse(spec)
    assert (parsed.hosts["web1"].gateway_from, parsed.inventory_gateway_from) == ("source git", "source git")

    # The variable gone: the hand-set gateway is back.
    sync(db, src["id"], export({"web1": {"role": "web"}}))
    web = hosts_by_name(api, inv)["web1"]
    assert web["sourced_gateway"] is None and web["gateway_id"] == site["id"]
    assert api.get(f"/inventories/{inv['id']}")["sourced_gateway"] is None


def test_source_defaults(api, inv, db, client, worker):
    """A source's credential and gateway fields: for its hosts that get none from themselves or their groups."""
    tag = uid()
    cred = _machine(api, f"m-{tag}")
    gw = api.post("/gateways", {"name": f"gw-{tag}", "address": "192.0.2.70"})
    group_gw = api.post("/gateways", {"name": f"g-{tag}", "address": "192.0.2.71"})
    src = add_source(api, inv, "netbox", credential_id=cred["id"], gateway_id=gw["id"])
    assert (src["credential_id"], src["gateway_id"]) == (cred["id"], gw["id"])
    sync(db, src["id"], export({"a": {}, "b": {}}, {"parent": {"children": ["kids"]}, "kids": {"hosts": ["b"]}}))
    parent = groups_by_name(api, inv)["parent"]
    api.patch(f"/inventories/{inv['id']}/groups/{parent['id']}", {"gateway_id": group_gw["id"]})
    spec = client.get(
        f"/api/internal/jobs/{api.post(f'/templates/{_template(api, inv)["id"]}/launch', {})['id']}/spec",
        headers=worker,
    ).json()
    a, b = spec["inventory"]["hosts"]["a"], spec["inventory"]["hosts"]["b"]
    assert (a["gateway"], a["gateway_from"], a["credential"]) == (gw["id"], "default of source netbox", cred["id"])
    assert b["gateway"] is None and b["credential"] == cred["id"]  # its parent group's gateway beats the default

    gateway = api.get(f"/credentials/{cred['id']}/usage")
    assert any(u["role"] == "default machine credential" for u in gateway["uses"]), gateway
    api.delete(f"/gateways/{gw['id']}", expect=409)

    machine = api.post("/credentials", {"name": f"scm-{tag}", "kind": "scm", "username": "u", "password": "p"})
    api.patch(f"/inventories/{inv['id']}/sources/{src['id']}", {"credential_id": machine["id"]}, expect=422)


def test_connection_names_only_from_sources(api, inv):
    host = {"name": f"h{uid()}", "address": "10.0.0.5", "vars": {"glodrik_gateway": "dmz"}}
    r = api.post(f"/inventories/{inv['id']}/hosts", host, expect=422)
    assert "only for inventory sources" in json.dumps(r)
    api.patch(f"/inventories/{inv['id']}", {"vars": {"glodrik_credential": "x"}}, expect=422)


def test_names_resolve_for_the_inventorys_owner(api, inv, db, client, admin):
    """Only what the inventory's owner may use: another team's credential isn't found unless shared."""
    tag = uid()
    org = api.get(f"/inventories/{inv['id']}")["organization_id"]
    r = client.post("/api/teams", json={"name": f"other-{tag}", "organization_id": org}, headers=admin)
    assert r.status_code == 201, r.text
    other = r.json()
    r = client.post(
        "/api/credentials",
        json={
            "name": f"theirs-{tag}",
            "kind": "ssh",
            "username": "u",
            "password": "p",
            "team_id": other["id"],
            "organization_id": org,
        },
        headers=admin,
    )
    assert r.status_code == 201, r.text
    src = add_source(api, inv, "git")
    changes = sync(db, src["id"], export({"x": {"glodrik_credential": f"theirs-{tag}"}}))
    assert any(f"theirs-{tag}" in w for w in changes.warnings)
    assert hosts_by_name(api, inv)["x"]["sourced_credential"] is None
