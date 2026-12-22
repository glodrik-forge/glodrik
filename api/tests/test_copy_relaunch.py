# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Copies of templates and inventories, and relaunches on the hosts that failed."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from glodrik_api import models as m
from test_access import world  # noqa: F401 - fixture
from test_inventory_sources import NETBOX, add_source, export, sync
from test_resources import api  # noqa: F401 - fixture
from test_surveys import SURVEY


@pytest.fixture
def db(database_url):
    engine = create_engine(database_url)
    with Session(engine) as session:
        yield session
    engine.dispose()


def finish(db, job_id, results: dict[str, dict], status="failed"):
    """Ends a job with these results per host, as its summaries."""
    job = db.get(m.Job, uuid.UUID(job_id))
    now = datetime.now(UTC)
    job.status, job.started_at, job.finished_at, job.summarized_at = status, now, now, now
    for host, counts in results.items():
        db.add(m.JobHostSummary(job_id=job.id, host=host, **counts))
    db.commit()


# --- relaunch on failed hosts ----------------------------------------------------------------------


def test_relaunch_on_the_failed_and_unreachable_hosts(world, api, db):
    t = world["t_top"]  # doesn't prompt for the limit: a relaunch on failed hosts needs no prompt
    job = api.post(f"/templates/{t}/launch", {})
    api.post(f"/jobs/{job['id']}/relaunch", {"hosts": "failed"}, expect=409)  # not finished yet
    finish(db, job["id"], {"web1": {"ok": 2}, "web3": {"failed": 1}, "web2": {"unreachable": 1}, "db1": {"ok": 1}})
    again = api.post(f"/jobs/{job['id']}/relaunch", {"hosts": "failed"})
    assert (again["limit"], again["trigger"]) == ("web2,web3", "relaunch")
    assert api.post(f"/jobs/{job['id']}/relaunch", {})["limit"] == "all"  # all hosts, as before

    ok = api.post(f"/templates/{t}/launch", {})
    finish(db, ok["id"], {"web1": {"ok": 2, "rescued": 1}}, status="successful")
    out = api.post(f"/jobs/{ok['id']}/relaunch", {"hosts": "failed"}, expect=409)
    assert "no host failed" in out["detail"]
    api.post(f"/jobs/{job['id']}/relaunch", {"hosts": "some"}, expect=422)


def test_only_a_templates_job_runs_again_on_failed_hosts(world, api, db):
    project = api.get(f"/projects/{world['linux_proj']}")
    sync_job = m.Job(
        id=uuid.uuid4(),
        kind="project_sync",
        project_id=project["id"],
        organization_id=project["organization_id"],
        team_id=project["team_id"],
        template_name=project["name"],
        status="failed",
        trigger="manual",
        launched_by="admin",
    )
    db.add(sync_job)
    db.commit()
    out = api.post(f"/jobs/{sync_job.id}/relaunch", {"hosts": "failed"}, expect=409)
    assert "only a template's job" in out["detail"]


def test_relaunch_on_failed_hosts_needs_run(world, api, db):
    job = api.post(f"/templates/{world['t_top']}/launch", {})
    finish(db, job["id"], {"web1": {"failed": 1}})
    assert world["as"]["ro"]("POST", f"/jobs/{job['id']}/relaunch", {"hosts": "failed"})[0] == 403
    code, again = world["as"]["op"]("POST", f"/jobs/{job['id']}/relaunch", {"hosts": "failed"})
    assert code == 201 and again["limit"] == "web1"


# --- copy a template --------------------------------------------------------------------------------


def test_copy_a_template(world, api):
    t = world["t_top"]
    vault = api.post(
        "/credentials",
        {"name": "vault", "kind": "vault", "username": "prod", "password": "pw", "team_id": world["linux"]},
    )
    api.post("/schedules", {"name": "nightly", "template_id": t, "timezone": "UTC", "rule": DAILY})
    original = api.patch(
        f"/templates/{t}",
        {
            "description": "Patches",
            "prompts": ["limit", "job_tags"],
            "extra_vars": {"reboot": True},
            "survey": SURVEY,
            "job_tags": "web",
            "credential_id": world["linux_cred"],
            "vault_credential_ids": [vault["id"]],
        },
    )
    copy = api.post(f"/templates/{t}/copy", {"name": "Top (copy)", "folder_id": world["patching"]})
    assert (copy["name"], copy["folder_id"], copy["team_id"]) == ("Top (copy)", world["patching"], world["linux"])
    assert copy["id"] != t
    same = ("description", "prompts", "extra_vars", "survey", "job_tags", "credential_id", "vault_credential_ids")
    assert {k: copy[k] for k in same} == {k: original[k] for k in same}
    assert not api.get(f"/schedules?template={copy['id']}")  # schedules stay the original's
    top = api.post(f"/templates/{t}/copy", {"name": "Top 2"})
    assert top["folder_id"] is None and top["team_id"] == world["linux"]
    entries = api.get(f"/audit?object={copy['id']}")["items"]
    assert [e["action"] for e in entries] == ["template.created"]


def test_copying_a_template_needs_edit_where_it_goes(world, api):
    t = world["t_patch"]
    api.post(f"/templates/{t}/copy", {"name": "Top"}, expect=409)  # the team's top level has one already
    api.post(f"/templates/{t}/copy", {"name": "x", "folder_id": str(uuid.uuid4())}, expect=422)
    rw, op = world["as"]["rw"], world["as"]["op"]  # editor and operator of the team
    code, out = rw("POST", f"/templates/{t}/copy", {"name": "Patch 2"})
    assert code == 201 and out["folder_id"] is None, out
    assert op("POST", f"/templates/{t}/copy", {"name": "Patch 3", "folder_id": world["patching"]})[0] == 403
    assert world["as"]["netrw"]("POST", f"/templates/{t}/copy", {"name": "Patch 5"})[0] == 404


def test_a_template_copies_only_into_its_team(world, api):
    network_folder = api.post("/folders", {"name": "Core", "team_id": world["network"]})
    out = api.post(f"/templates/{world['t_top']}/copy", {"name": "x", "folder_id": network_folder["id"]}, expect=422)
    assert "another team" in out["detail"]


# --- copy an inventory ------------------------------------------------------------------------------


def test_copy_an_inventory_with_its_sources(world, api, db, tmp_path):
    team = world["linux"]
    project = api.post("/projects", {"name": "src", "path": str(tmp_path), "team_id": team})
    inv = api.post(
        "/inventories",
        {"name": "dc", "team_id": team, "vars": {"ntp": "1"}, "gateway_id": world["shared_gw"]},
    )
    i = inv["id"]
    src = add_source(api, {"id": i, "project": project}, "netbox")
    second = add_source(api, {"id": i, "project": project}, "extra", path="more.yml")
    sync(db, src["id"], NETBOX)
    sync(db, second["id"], export({"web1.example.com": {"rack": "a1"}}, {"web": {"hosts": ["web1.example.com"]}}))
    hand = api.post(f"/inventories/{i}/hosts", {"name": "jump", "address": "192.0.2.5", "vars": {"x": 1}})
    group = api.post(f"/inventories/{i}/groups", {"name": "ops", "hosts": ["jump", "db1.example.com"]})
    hosts = {h["name"]: h for h in api.get(f"/inventories/{i}/hosts")}
    api.patch(f"/inventories/{i}/hosts/{hosts['web1.example.com']['id']}", {"credential_id": world["linux_cred"]})
    api.patch(f"/inventories/{i}/groups/{group['id']}", {"gateway_id": world["shared_gw"]})

    copy = api.post(f"/inventories/{i}/copy", {"name": "dc (copy)"})
    c = copy["id"]
    assert (copy["name"], copy["team_id"], copy["vars"]) == ("dc (copy)", team, {"ntp": "1"})
    assert copy["gateway_id"] == world["shared_gw"]
    original = api.get(f"/inventories/{i}")
    assert (copy["host_count"], copy["group_count"]) == (original["host_count"], original["group_count"])

    def shown(inv_id, path):
        """What the API shows of each, without ids."""
        out = {}
        for x in api.get(f"/inventories/{inv_id}/{path}"):
            x = {k: v for k, v in x.items() if k not in ("id", "inventory_id")}
            x["sources"] = sorted(s["name"] for s in x.get("sources", []))
            out[x["name"]] = x
        return out

    for path in ("hosts", "groups"):
        assert shown(c, path) == shown(i, path), path
    assert shown(c, "hosts")["web1.example.com"]["credential_id"] == world["linux_cred"]
    assert hand["name"] in shown(c, "hosts")

    sources = api.get(f"/inventories/{c}/sources")
    assert [s["name"] for s in sources] == ["netbox", "extra"]
    assert all(s["sync_status"] is None and s["sync_job_id"] is None for s in sources)
    assert {s["id"] for s in sources}.isdisjoint({src["id"], second["id"]})
    assert api.get(f"/inventories/{c}")["vars_in_effect"] == api.get(f"/inventories/{i}")["vars_in_effect"]

    # The copy is its own: a sync of its source changes it, not the original.
    copied = db.scalar(select(m.InventorySource).where(m.InventorySource.id == uuid.UUID(sources[0]["id"])))
    assert copied is not None
    sync(db, sources[0]["id"], export({"new.example.com": {}}))
    assert "new.example.com" in shown(c, "hosts") and "new.example.com" not in shown(i, "hosts")
    assert "db1.example.com" in shown(i, "hosts")

    entries = api.get(f"/audit?object={c}")["items"]
    copied_entry = next(e for e in entries if e["action"] == "inventory.copied")
    counts = {"hosts": original["host_count"], "groups": original["group_count"], "sources": 2}
    assert copied_entry["changes"] == {"from": "dc", **counts}
    assert not any(e["action"].startswith("host.") for e in entries)


def test_copying_an_inventory_needs_edit_on_its_owner(world, api):
    inv = world["linux_inv"]
    code, out = world["as"]["rw"]("POST", f"/inventories/{inv}/copy", {"name": "inv 2"})
    assert code == 201 and out["host_count"] == 1
    assert world["as"]["ro"]("POST", f"/inventories/{inv}/copy", {"name": "inv 3"})[0] == 403
    assert world["as"]["netrw"]("POST", f"/inventories/{inv}/copy", {"name": "inv 4"})[0] == 404
    api.post(f"/inventories/{inv}/copy", {"name": "inv 2"}, expect=409)  # the team has one of that name


# --- copy a project, gateway, execution environment or notifier ----------------------------------------------


def test_copy_a_project_gateway_and_environment(world, api):
    team, org = world["linux"], world["org"]
    project = api.post(
        "/projects",
        {
            "name": "git",
            "url": "https://git.example.com/playbooks.git",
            "branch": "main",
            "description": "Playbooks",
            "update_on_launch": True,
            "lfs": True,
            "team_id": team,
        },
    )
    copy = api.post(f"/projects/{project['id']}/copy", {"name": "git (copy)"})
    same = ("kind", "url", "branch", "description", "update_on_launch", "lfs", "team_id")
    assert {k: copy[k] for k in same} == {k: project[k] for k in same}
    assert copy["id"] != project["id"] and copy["revision"] is None and copy["sync_status"] is None

    a = api.post("/gateways", {"name": "a", "address": "192.0.2.1", "team_id": team})
    b = api.post("/gateways", {"name": "b", "address": "192.0.2.2", "port": 22, "via_id": a["id"], "team_id": team})
    group = api.post("/gateways", {"name": "pool", "kind": "group", "member_ids": [a["id"], b["id"]], "team_id": team})
    gw = api.post(f"/gateways/{b['id']}/copy", {"name": "b (copy)"})
    assert (gw["address"], gw["port"], gw["via_id"], gw["team_id"]) == ("192.0.2.2", 22, a["id"], team)
    pool = api.post(f"/gateways/{group['id']}/copy", {"name": "pool (copy)"})
    assert pool["kind"] == "group" and sorted(pool["member_ids"]) == sorted([a["id"], b["id"]])

    ee = api.post(f"/execution-environments/{world['ee']}/copy", {"name": "ee (copy)"})
    original = api.get(f"/execution-environments/{world['ee']}")
    assert (ee["image"], ee["pull"], ee["organization_id"], ee["team_id"]) == (
        original["image"],
        original["pull"],
        org,
        None,
    )
    api.post(f"/execution-environments/{world['ee']}/copy", {"name": "ee (copy)"}, expect=409)
    # Viewers see them but can't make one there.
    ro = world["as"]["ro"]
    assert ro("POST", f"/projects/{project['id']}/copy", {"name": "proj 2"})[0] == 403
    assert ro("POST", f"/gateways/{a['id']}/copy", {"name": "a 2"})[0] == 403


def test_copy_a_notifier_with_its_webhook_url(world, api, client):
    from glodrik_api import crypto
    from glodrik_api import models as m

    url = "https://hooks.slack.com/services/T0001/B0002/abcdefSECRET"
    n = api.post(
        "/notifiers",
        {"name": "chat", "kind": "slack", "webhook_url": url, "team_id": world["linux"], "include_output": False},
    )
    copy = api.post(f"/notifiers/{n['id']}/copy", {"name": "chat (copy)"})
    assert (copy["kind"], copy["has_webhook_url"], copy["include_output"]) == ("slack", True, False)
    with client.app.state.sessions() as session:
        row = session.get(m.Notifier, uuid.UUID(copy["id"]))
        assert crypto.decrypt_value(client.app.state.settings.secret_key, "notifier", row.id, row.secret) == url
    code, _ = world["as"]["op"]("POST", f"/notifiers/{n['id']}/copy", {"name": "chat 2"})
    assert code in (403, 404)  # an operator can't edit it: its webhook URL doesn't go along


DAILY = {"frequency": "days", "start": "2030-01-01T03:00"}
