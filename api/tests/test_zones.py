# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Worker zones: limits, each host's zone, where jobs go, and the zones' endpoints."""

from __future__ import annotations

import uuid

import pytest

from conftest import sign_in
from glodrik_api import zones
from test_inventory_sources import add_source, db, export, hosts_by_name, inv, sync  # noqa: F401 - fixtures
from test_resources import api, setup, uid  # noqa: F401 - fixtures
from test_workers import _own_template, beat


@pytest.fixture(autouse=True)
def _only_w_afterwards(api):  # noqa: F811
    yield
    for x in api.get("/workers"):
        if x["name"] != "w":
            api.delete(f"/workers/{x['id']}")


TREE = zones.Tree(
    hosts={"web1", "web2", "db1", "lone"},
    groups={"web": {"web1", "web2"}, "db": {"db1"}, "servers": {"web1", "web2", "db1"}, "ungrouped": {"lone"}},
)


@pytest.mark.parametrize(
    ("limit", "hosts"),
    [
        (None, {"web1", "web2", "db1", "lone"}),
        ("all", {"web1", "web2", "db1", "lone"}),
        ("web", {"web1", "web2"}),
        ("web:db", {"web1", "web2", "db1"}),
        ("web,db1", {"web1", "web2", "db1"}),
        ("servers:!db", {"web1", "web2"}),
        ("servers:&web", {"web1", "web2"}),
        ("!web", {"db1", "lone"}),
        ("web*", {"web1", "web2"}),
        ("~^w.b1$", {"web1"}),
        ("ungrouped", {"lone"}),
        ("nothing", set()),
    ],
)
def test_limits(limit, hosts):
    assert zones.limit_hosts(TREE, limit) == hosts


def test_limits_it_cant_tell():
    with pytest.raises(zones.LimitError, match="ranges"):
        zones.limit_hosts(TREE, "web[0]")
    with pytest.raises(zones.LimitError, match="regular expression"):
        zones.limit_hosts(TREE, "~(")


def _launch(api, template):
    return api.post(f"/templates/{template['id']}/launch", {})


def _dispatch(client):
    from glodrik_api import dispatch

    st = client.app.state
    dispatch.dispatch(st.sessions, st.valkey, st.keys, st.settings.worker_offline_seconds)


def _cancel(client, jobs):
    from glodrik_api import models as m

    with client.app.state.sessions() as s:
        for j in jobs:
            job = s.get(m.Job, uuid.UUID(j["id"]))
            if job.status in ("pending", "running"):
                job.status = "canceled"
        s.commit()


def test_zones_endpoints(api, client, worker):  # noqa: F811
    """Admins make, rename and delete zones; a worker's heartbeat makes its zone; a zone in use stays."""
    tag = uid()
    zone = api.post("/zones", {"name": f"dmz-{tag}", "description": "the DMZ"})
    api.post("/zones", {"name": f"dmz-{tag}"}, expect=409)
    api.post("/zones", {"name": "bad name"}, expect=422)
    beat(client, worker, f"dz-{tag}", role="all", zone=f"dmz-{tag}")
    beat(client, worker, f"new-{tag}", role="all", zone=f"branch-{tag}")
    listed = {z["name"]: z for z in api.get("/zones")}
    assert listed[f"dmz-{tag}"]["workers"] == [f"dz-{tag}"]
    assert listed[f"branch-{tag}"]["workers"] == [f"new-{tag}"]
    workers = {w["name"]: w for w in api.get("/workers")}
    assert workers[f"dz-{tag}"]["zone_id"] == zone["id"] and workers["w"]["zone_id"] is None
    api.delete(f"/zones/{zone['id']}", expect=409)  # a worker is in it
    renamed = api.patch(f"/zones/{zone['id']}", {"description": "renamed"})
    assert renamed["description"] == "renamed"

    inv = api.post("/inventories", {"name": f"zoned-{tag}", "zone_id": zone["id"]})
    assert inv["zone_id"] == zone["id"]
    api.post("/inventories", {"name": f"bad-{tag}", "zone_id": str(uuid.uuid4())}, expect=422)
    api.delete(f"/workers/{workers[f'dz-{tag}']['id']}")
    api.delete(f"/zones/{zone['id']}", expect=409)  # an inventory is set to it
    api.patch(f"/inventories/{inv['id']}", {"zone_id": None})
    assert api.get("/zones") and api.delete(f"/zones/{zone['id']}") is None

    n = uuid.uuid4().hex[:6]
    api.post("/users", {"username": f"plain-{n}", "password": "correct horse battery"})
    plain = sign_in(client, f"plain-{n}", "correct horse battery")
    assert client.get("/api/zones", headers=plain).status_code == 200
    assert client.post("/api/zones", json={"name": f"x-{tag}"}, headers=plain).status_code == 403


def test_jobs_go_to_their_zones_workers(api, client, worker, setup):  # noqa: F811
    """A host's zone is its own, else its groups' (the last in Ansible's order), else the inventory's; a job goes to
    a worker of its hosts' zone, waits for one, or ends when its hosts are in several zones."""
    tag = uid()
    dmz = api.post("/zones", {"name": f"dmz-{tag}"})
    inv_id = setup["inv"]["id"]
    hosts = {h["name"]: h for h in api.get(f"/inventories/{inv_id}/hosts")}
    groups = {g["name"]: g for g in api.get(f"/inventories/{inv_id}/groups")}
    # target8 and target9 are in backend through its child group targets.
    api.patch(f"/inventories/{inv_id}/groups/{groups['backend']['id']}", {"zone_id": dmz["id"]})
    jobs = []
    try:
        delegate = _own_template(api, setup, limit="delegate", allow_simultaneous=True)
        jobs.append(_launch(api, delegate))
        _dispatch(client)
        job = api.get(f"/jobs/{jobs[-1]['id']}")
        assert job["assigned_worker"] is None and job["pending_reason"] == f"no online worker in zone dmz-{tag}"

        beat(client, worker, f"dz-{tag}", role="all", zone=f"dmz-{tag}")
        _dispatch(client)
        assert api.get(f"/jobs/{jobs[-1]['id']}")["assigned_worker"] == f"dz-{tag}"

        # The main zone's jobs don't go to the zone's worker.
        main = api.post("/zones", {"name": f"site-{tag}"})
        api.patch(f"/inventories/{inv_id}/hosts/{hosts['target8']['id']}", {"zone_id": main["id"]})
        mixed = _own_template(api, setup, limit="all", allow_simultaneous=True)
        jobs.append(_launch(api, mixed))
        _dispatch(client)
        job = api.get(f"/jobs/{jobs[-1]['id']}")
        assert job["status"] == "error" and "several worker zones" in job["error"], job
        assert f"dmz-{tag}: delegate, target9" in job["error"] and f"site-{tag}: target8" in job["error"]

        api.patch(f"/inventories/{inv_id}/hosts/{hosts['target8']['id']}", {"zone_id": None})
        api.patch(f"/inventories/{inv_id}/groups/{groups['backend']['id']}", {"zone_id": None})
        api.patch(f"/inventories/{inv_id}", {"zone_id": dmz["id"]})
        jobs.append(_launch(api, mixed))
        _dispatch(client)
        assert api.get(f"/jobs/{jobs[-1]['id']}")["assigned_worker"] == f"dz-{tag}"

        api.patch(f"/inventories/{inv_id}", {"zone_id": None})
        jobs.append(_launch(api, mixed))
        _dispatch(client)
        assert api.get(f"/jobs/{jobs[-1]['id']}")["assigned_worker"] == "w"
    finally:
        _cancel(client, jobs)
        api.patch(f"/inventories/{inv_id}", {"zone_id": None})


def test_zone_from_a_source(api, inv, db):  # noqa: F811
    """glodrik_zone names a zone, like glodrik_gateway; on a host, a group or "all"."""
    tag = uid()
    dmz = api.post("/zones", {"name": f"dmz-{tag}"})
    src = add_source(api, inv, "git")
    data = export(
        {"web1": {"glodrik_zone": f"dmz-{tag}"}, "db1": {}, "lone": {"glodrik_zone": "missing"}},
        {"dbs": {"hosts": ["db1"], "vars": {"glodrik_zone": f"dmz-{tag}"}}},
        {"glodrik_zone": f"dmz-{tag}"},
    )
    changes = sync(db, src["id"], data)
    assert any("glodrik_zone 'missing': no worker zone" in w for w in changes.warnings), changes.warnings
    hosts = hosts_by_name(api, inv)
    assert hosts["web1"]["sourced_zone"] == {"id": dmz["id"], "source": {"id": src["id"], "name": "git"}}
    assert hosts["lone"]["sourced_zone"] is None and "glodrik_zone" not in hosts["web1"]["vars"]
    assert api.get(f"/inventories/{inv['id']}")["sourced_zone"]["id"] == dmz["id"]
    assert sync(db, src["id"], data).hosts_changed == 0
    api.delete(f"/zones/{dmz['id']}", expect=409)


def test_source_syncs_run_in_the_sources_zone(api, inv, client):  # noqa: F811
    """An inventory source's and a Library remote source's syncs run in their zone; project syncs in the main one."""
    from glodrik_api import dispatch
    from glodrik_api import models as m

    dmz = api.post("/zones", {"name": f"dmz-{uid()}"})
    src = add_source(api, inv, "git", zone_id=dmz["id"])
    assert src["zone_id"] == dmz["id"]
    add_source(api, inv, "bad", zone_id=str(uuid.uuid4()), expect=422)
    remote = api.post(
        "/remote-sources",
        {"name": f"hub-{uid()}", "url": "https://galaxy.example.com/", "zone_id": dmz["id"]},
    )
    assert remote["zone_id"] == dmz["id"]
    with client.app.state.sessions() as s:
        sync_job = m.Job(kind="inventory_sync", inventory_source_id=uuid.UUID(src["id"]))
        library_job = m.Job(kind="library_sync", library_remote_source_id=uuid.UUID(remote["id"]))
        project_job = m.Job(kind="project_sync")
        assert dispatch._zone(s, sync_job, {}) == uuid.UUID(dmz["id"])
        assert dispatch._zone(s, library_job, {}) == uuid.UUID(dmz["id"])
        assert dispatch._zone(s, project_job, {}) is None
