# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Updates from the UI: the machines the installer registers, what can be updated, and an update run from machine to
machine."""

from __future__ import annotations

import dataclasses
import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from conftest import sign_in
from glodrik_api import models as m
from glodrik_api import schemas as s
from glodrik_api import updates
from test_resources import api, uid  # noqa: F401 - fixtures
from test_workers import beat

IMAGE = "registry.example.com/glodrik/glodrik-management-ee"
GLODRIK, DATABASE, WORKERS, GATEWAYS = "glodrik", "glodrik_database", "glodrik_workers", "glodrik_gateways"


def machine(name: str, *services: str, address: str = "10.9.0.1", **more) -> dict:
    return {"name": name, "instance": name, "address": address, "port": 22, "services": list(services), **more}


@pytest.fixture
def fresh(client, worker, api):  # noqa: F811
    """No open jobs, machines or runs, and the management EE of 0.3.0 with 0.3.1 and 0.4.0 in its registry."""
    state = client.app.state
    old = state.settings
    state.settings = dataclasses.replace(old, management_ee=f"{IMAGE}:0.3.0", worker_offline_seconds=60)

    def clean():
        with state.sessions() as db:
            for run in db.scalars(select(m.UpdateRun)):
                db.delete(run)
            for x in db.scalars(select(m.Machine)):
                updates.forget(db, x)
            for job in db.scalars(select(m.Job).where(m.Job.status.in_(("pending", "waiting", "running")))):
                job.status = "canceled"
            for w in db.scalars(select(m.Worker).where(m.Worker.name != "w")):
                db.delete(w)
            for host in db.scalars(select(m.ApiHost).where(m.ApiHost.name.like("ha%"))):
                db.delete(host)
            db.commit()

    clean()
    with state.sessions() as db:
        from glodrik_api import environments

        for oid in db.scalars(select(m.Organization.id)).all():
            environments.ensure_built_in(db, state.settings.management_ee, oid)
        db.merge(m.ReleaseCheck(image=IMAGE, tags=["0.2.2", "0.3.0", "0.3.1", "0.4.0", "0.4.1rc1"]))
        db.commit()
    yield state
    clean()
    state.settings = old
    with state.sessions() as db:
        w = db.scalars(select(m.Worker).where(m.Worker.name == "w")).one()
        w.last_seen_at = datetime.now(UTC)
        db.commit()


def register(state, *machines: dict) -> bool:
    with state.sessions() as db:
        changed = updates.register(db, [s.MachineIn(**x) for x in machines])
        db.commit()
    return changed


def online(client, worker, state, name: str, version: str = "0.3.0", api_too: bool = True, **more) -> None:
    beat(client, worker, name, role="all", version=version, **more)
    if api_too:
        with state.sessions() as db:
            db.merge(m.ApiHost(name=name, version=version, seen_at=datetime.now(UTC)))
            db.commit()


@pytest.fixture
def ha(client, worker, api, fresh):  # noqa: F811
    """Two Glodrik machines, the database's, one in a zone and a gateway; the template's machine credential."""
    gw = api.post("/gateways", {"name": f"gw-{uid()}", "address": "10.9.0.9"})
    register(
        fresh,
        machine("gw1", GATEWAYS, address="10.9.0.9", gateway=gw["name"]),
        machine("ha2", GLODRIK, address="10.9.0.2", version="0.3.0"),
        machine("ha1", GLODRIK, address="10.9.0.1", version="0.3.0"),
        machine("db1", DATABASE, address="10.9.0.3", version="0.3.0"),
        machine("dmz1", WORKERS, address="10.9.0.4", version="0.3.0"),
    )
    for name in ("ha1", "ha2"):
        online(client, worker, fresh, name)
    online(client, worker, fresh, "dmz1", api_too=False, zone="dmz")
    listed = api.get("/machines")
    cred = api.post(
        "/credentials", {"name": f"root-{uid()}", "username": "root", "password": "x", "team_id": listed["team_id"]}
    )
    api.patch(f"/templates/{listed['template_id']}", {"credential_id": cred["id"]})
    return {"gateway": gw, "template": listed["template_id"], "inventory": listed["inventory_id"], "cred": cred["id"]}


def by_name(api) -> dict[str, dict]:  # noqa: F811
    return {x["name"]: x for x in api.get("/machines")["machines"]}


def finish(state, job_id: str, status: str = "successful") -> None:
    with state.sessions() as db:
        job = db.get(m.Job, uuid.UUID(job_id))
        job.status, job.finished_at = status, datetime.now(UTC)
        db.commit()


# --- versions ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "installed, minor, expected",
    [
        ("0.3.0", True, "0.3.1"),
        ("0.3.0", False, "0.4.0"),
        ("0.3.1", True, None),
        ("0.4.0", False, None),
        ("0.4.0rc1", False, "0.4.1rc1"),  # a pre-release sees the others
        ("0.4.0rc1", True, "0.4.1rc1"),
        ("latest", False, None),
    ],
)
def test_newest(installed, minor, expected):
    tags = ["latest", "main", "0.2.9", "0.3.1", "0.3.0", "0.4.0", "0.4.1rc1", "0.4.0rc2"]
    assert updates.newest(tags, installed, minor=minor) == expected


@pytest.mark.parametrize(
    "image, expected",
    [
        ("ghcr.io/x/ee:0.3.0", ("ghcr.io/x/ee", "0.3.0")),
        ("registry:5000/ee", ("registry:5000/ee", "latest")),
        ("registry:5000/ee:1", ("registry:5000/ee", "1")),
    ],
)
def test_split_image(image, expected):
    assert updates.split_image(image) == expected


def test_a_pinned_image_has_no_releases():
    with pytest.raises(HTTPException):
        updates.split_image("ghcr.io/x/ee@sha256:abc")


def test_target(fresh):
    with fresh.sessions() as db:

        def target(**answers) -> str:
            return updates.target(db, fresh.settings, answers)

        assert target() == target(update_to="minor") == "0.3.1"
        assert target(update_to="newest") == "0.4.0"
        assert target(update_to="version", update_version="0.3.7") == "0.3.7"
        for wrong in ("0.2.2", "latest", "main; rm", ""):
            with pytest.raises(HTTPException):
                target(update_to="version", update_version=wrong)
        db.get(m.ReleaseCheck, IMAGE).tags = []
        assert target(update_to="newest") == "0.3.0"  # nothing newer: the installed one again


# --- the machines --------------------------------------------------------------------------------


def test_register(client, api, fresh):  # noqa: F811
    first, second = machine("ha1", GLODRIK, version="0.3.0"), machine("ha2", GLODRIK, address="10.9.0.2")
    assert register(fresh, first, second)
    assert not register(fresh, first, second)
    found = by_name(api)
    assert found["ha1"]["address"] == "10.9.0.1" and found["ha1"]["port"] == 22
    # What an administrator sets on the host stays until the installer has something new.
    inv = api.get("/machines")["inventory_id"]
    api.patch(f"/inventories/{inv}/hosts/{found['ha1']['host_id']}", {"address": "ha1.mgmt.example.com"})
    assert not register(fresh, first, second)
    assert by_name(api)["ha1"]["address"] == "ha1.mgmt.example.com"
    assert register(fresh, {**first, "address": "10.9.0.77"}, second)
    assert by_name(api)["ha1"]["address"] == "10.9.0.77"
    # Not in the inventory any more: forgotten, with its host.
    assert register(fresh, second)
    assert set(by_name(api)) == {"ha2"}
    assert [h["name"] for h in api.get(f"/inventories/{inv}/hosts")] == ["ha2"]


def test_the_command(database_url, monkeypatch, capsys, fresh):
    from glodrik_api.__main__ import ensure_machines

    monkeypatch.setenv("GLODRIK_DATABASE_URL", database_url)
    text = json.dumps([machine("ha1", GLODRIK), machine("localhost", GATEWAYS, address="", local=True)])
    ensure_machines(text)
    assert "registered 2 machines" in capsys.readouterr().out
    ensure_machines(text)
    assert "already set up" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="services"):
        ensure_machines('[{"name": "x", "instance": "x", "services": ["web"]}]')


def test_obstacles(client, worker, api, ha, fresh):  # noqa: F811
    found = by_name(api)
    assert [x["name"] for x in api.get("/machines")["machines"]] == ["ha1", "ha2", "db1", "dmz1", "gw1"]
    assert found["ha1"]["obstacle"] is None and found["ha2"]["obstacle"] is None and found["gw1"]["obstacle"] is None
    assert "database" in found["db1"]["obstacle"]
    assert "Zone dmz has no other online worker" in found["dmz1"]["obstacle"]
    assert found["ha1"]["online"] and found["db1"]["online"] is None
    online(client, worker, fresh, "dmz2", api_too=False, zone="dmz")
    assert by_name(api)["dmz1"]["obstacle"] is None
    with fresh.sessions() as db:  # the other Glodrik machine is gone
        db.get(m.ApiHost, "ha2").seen_at = datetime.now(UTC) - timedelta(minutes=10)
        db.commit()
    found = by_name(api)
    assert "No other Glodrik machine is online" in found["ha1"]["obstacle"]
    assert not found["ha2"]["online"] and found["ha2"]["obstacle"] is None
    api.patch(f"/templates/{ha['template']}", {"credential_id": None})
    assert "no machine credential" in by_name(api)["gw1"]["obstacle"]


def test_obstacles_of_small_installations(client, worker, api, fresh):  # noqa: F811
    register(
        fresh,
        machine("one", GLODRIK),
        machine("gw", GATEWAYS, local=True),
        machine("w1", WORKERS, fixed=["glodrik_version"]),
    )
    found = by_name(api)
    assert "only machine" in found["one"]["obstacle"] and found["one"]["online"]
    assert "isn't known" in found["gw"]["obstacle"]
    assert "glodrik_version" in found["w1"]["obstacle"]
    r = client_error(api, {"machine_ids": [found["one"]["id"]]})
    assert "only machine" in r


def client_error(api, body: dict) -> str:  # noqa: F811
    return api.post("/machines/update", body, expect=409)["detail"]


# --- a run ---------------------------------------------------------------------------------------


def test_a_run(client, worker, api, ha, fresh):  # noqa: F811
    run = api.post("/machines/update", {})
    assert run["version"] == "0.3.1" and run["status"] == "running"
    # Those that can't be updated from the UI are left out; Glodrik's machines first, the gateway last.
    assert [x["name"] for x in run["steps"]] == ["ha1", "ha2", "gw1"]
    assert [x["status"] for x in run["steps"]] == ["running", "pending", "pending"]
    job = api.get(f"/jobs/{run['steps'][0]['job_id']}")
    assert job["limit"] == "ha1" and job["ee_image"] == f"{IMAGE}:0.3.1" and job["template_name"] == "Update Glodrik"
    with fresh.sessions() as db:
        stored = db.get(m.Job, uuid.UUID(job["id"]))
        assert stored.excluded_worker == "ha1" and stored.assigned_worker not in (None, "ha1")
        entries = fresh.valkey.xrange(fresh.keys.worker(stored.assigned_worker))
    # On the queue as an update: the worker runs it beside its other jobs.
    assert entries[-1][1] == {b"job_id": job["id"].encode(), b"kind": b"update"}
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert spec["built_in"] == "update_glodrik" and spec["playbook"] == "update_glodrik.yml"
    assert spec["ee_image"] == f"{IMAGE}:0.3.1" and spec["limit"] == "ha1"
    assert "already running" in client_error(api, {})

    def current() -> dict:
        updates.tick(fresh)
        return api.get("/machines")["run"]

    assert current()["steps"][0]["status"] == "running"
    finish(fresh, job["id"])
    assert current()["steps"][0]["status"] == "verifying"
    online(client, worker, fresh, "ha1")  # back, but still the old version
    assert current()["steps"][0]["status"] == "verifying"
    online(client, worker, fresh, "ha1", "0.3.1")
    assert current()["steps"][0]["status"] == "successful"
    second = current()["steps"][1]
    assert second["status"] == "running"
    finish(fresh, second["job_id"])
    online(client, worker, fresh, "ha2", "0.3.1")
    assert current()["steps"][1]["status"] == "successful"
    third = current()["steps"][2]
    finish(fresh, third["job_id"])
    assert current()["steps"][2]["status"] == "verifying"
    online(client, worker, fresh, "ha1", "0.3.1", gateway_checks=[{"gateway_id": ha["gateway"]["id"], "ok": True}])
    assert current()["steps"][2]["status"] == "successful"
    done = current()
    assert done["status"] == "successful" and done["finished_at"]
    found = by_name(api)
    assert found["ha1"]["version"] == found["gw1"]["version"] == "0.3.1" and found["db1"]["version"] == "0.3.0"
    actions = [e["action"] for e in api.get("/audit?limit=20")["items"]]
    assert "update.started" in actions and "update.finished" in actions


def test_the_first_failure_ends_the_run(client, worker, api, ha, fresh):  # noqa: F811
    run = api.post("/machines/update", {})
    finish(fresh, run["steps"][0]["job_id"], "failed")
    updates.tick(fresh)
    run = api.get("/machines")["run"]
    assert run["status"] == "failed" and "ha1: job #" in run["error"]
    assert [x["status"] for x in run["steps"]] == ["failed", "skipped", "skipped"]


def test_a_machine_that_doesnt_come_back(client, worker, api, ha, fresh):  # noqa: F811
    run = api.post("/machines/update", {})
    finish(fresh, run["steps"][0]["job_id"])
    with fresh.sessions() as db:
        db.get(m.Job, uuid.UUID(run["steps"][0]["job_id"])).finished_at = datetime.now(UTC) - timedelta(minutes=11)
        db.commit()
    updates.tick(fresh)
    run = api.get("/machines")["run"]
    assert run["status"] == "failed" and "its API still runs 0.3.0" in run["error"]


def test_a_later_machine_that_cant_start(client, worker, api, ha, fresh):  # noqa: F811
    run = api.post("/machines/update", {})
    finish(fresh, run["steps"][0]["job_id"])
    online(client, worker, fresh, "ha1", "0.3.1")
    updates.tick(fresh)
    api.patch(f"/templates/{ha['template']}", {"credential_id": None})
    updates.tick(fresh)
    run = api.get("/machines")["run"]
    assert run["status"] == "failed" and "no machine credential" in run["error"]
    assert [x["status"] for x in run["steps"]] == ["successful", "failed", "skipped"]


def test_stop(client, worker, api, ha, fresh):  # noqa: F811
    run = api.post("/machines/update", {})
    assert api.post(f"/updates/{run['id']}/stop", {}, expect=200)["stop_requested"]
    finish(fresh, run["steps"][0]["job_id"])
    online(client, worker, fresh, "ha1", "0.3.1")
    updates.tick(fresh)
    updates.tick(fresh)
    run = api.get("/machines")["run"]
    assert run["status"] == "stopped" and [x["status"] for x in run["steps"]] == ["successful", "skipped", "skipped"]
    api.post(f"/updates/{run['id']}/stop", {}, expect=409)


def test_named_machines_and_the_template(client, worker, api, ha, fresh):  # noqa: F811
    found = by_name(api)
    assert "database" in client_error(api, {"machine_ids": [found["db1"]["id"], found["ha1"]["id"]]})
    api.post("/machines/update", {"machine_ids": [str(uuid.uuid4())]}, expect=422)
    api.delete(f"/machines/{found['db1']['id']}")
    # Launched as a template, with its survey.
    job = api.post(f"/templates/{ha['template']}/launch", {"limit": "ha2", "survey": {"update_to": "newest"}})
    run = api.get("/machines")["run"]
    assert job["id"] == run["steps"][0]["job_id"] and run["version"] == "0.4.0"
    assert [x["name"] for x in run["steps"]] == ["ha2"]
    api.delete(f"/machines/{found['ha2']['id']}", expect=409)


def test_a_schedule(client, worker, api, ha, fresh):  # noqa: F811
    from glodrik_api.schedules import run_due

    sch = api.post(
        "/schedules",
        {
            "name": f"nightly-{uid()}",
            "template_id": ha["template"],
            "timezone": "UTC",
            "rule": {"frequency": "days", "start": "2030-01-07T03:00"},
        },
    )
    with fresh.sessions() as db:
        db.get(m.Schedule, uuid.UUID(sch["id"])).next_run_at = datetime.now(UTC)
        db.commit()
    run_due(fresh)
    assert api.get(f"/schedules/{sch['id']}")["last_error"] is None
    run = api.get("/machines")["run"]
    assert (
        run["trigger"] == "schedule" and run["launched_by"] == f"schedule ({sch['name']})" and run["version"] == "0.3.1"
    )
    api.delete(f"/schedules/{sch['id']}")


def test_a_gateway_waits_for_the_jobs_that_use_it(client, worker, api, ha, fresh):  # noqa: F811
    inv = api.post("/inventories", {"name": f"behind-{uid()}"})
    api.patch(f"/inventories/{inv['id']}", {"gateway_id": ha["gateway"]["id"]})
    with fresh.sessions() as db:
        org = db.get(m.Template, uuid.UUID(ha["template"])).team.organization_id
        other = m.Job(
            id=uuid.uuid4(),
            template_name="long",
            organization_id=org,
            inventory_id=uuid.UUID(inv["id"]),
            status="running",
        )
        db.add(other)
        db.commit()
        other_id = str(other.id)
    run = api.post("/machines/update", {"machine_ids": [by_name(api)["gw1"]["id"]]})
    job_id = uuid.UUID(run["steps"][0]["job_id"])
    assert "waits up to 5 minutes" in run["steps"][0]["pending_reason"]
    updates.tick(fresh)
    with fresh.sessions() as db:
        job = db.get(m.Job, job_id)
        assert job.status == "pending" and job.assigned_worker is None and job.held_until is not None
        assert updates.gateway_checks.updating(db) == {uuid.UUID(ha["gateway"]["id"])}
    finish(fresh, other_id)
    updates.tick(fresh)
    from glodrik_api import dispatch

    dispatch.dispatch(fresh.sessions, fresh.valkey, fresh.keys, 60)
    with fresh.sessions() as db:
        assert db.get(m.Job, job_id).assigned_worker is not None


# --- who and what --------------------------------------------------------------------------------


def test_only_system_administrators(client, api, ha, fresh):  # noqa: F811
    """An admin of the organization sees neither the team nor anything it has, and can't be given it."""
    listed = api.get("/machines")
    org, team = listed["organization_id"], listed["team_id"]
    name = f"boss-{uid()}"
    user = api.post("/users", {"username": name, "password": "a-long-password-1"})
    api.post("/grants", {"scope_type": "organization", "scope_id": org, "user_id": user["id"], "role": "admin"})
    r = api.post(
        "/grants", {"scope_type": "team", "scope_id": team, "user_id": user["id"], "role": "viewer"}, expect=409
    )
    assert "system administrators" in r["detail"]
    api.post("/machines/update", {})
    job = api.get("/machines")["run"]["steps"][0]["job_id"]
    boss = sign_in(client, name, "a-long-password-1")

    def get(path: str):
        return client.get(f"/api{path}", headers=boss)

    assert get("/machines").status_code == 403
    assert get(f"/teams/{team}").status_code == 404 and team not in [t["id"] for t in get("/teams").json()]
    for path in (f"/templates/{ha['template']}", f"/inventories/{ha['inventory']}", f"/credentials/{ha['cred']}"):
        assert get(path).status_code == 404, path
    assert get(f"/jobs/{job}").status_code == 404
    jobs = get("/jobs?limit=100").json()
    assert job not in [j["id"] for j in (jobs["items"] if isinstance(jobs, dict) else jobs)]
    assert client.post(f"/api/templates/{ha['template']}/launch", json={}, headers=boss).status_code == 404


def test_what_stays_as_it_is(api, ha):  # noqa: F811
    t = f"/templates/{ha['template']}"
    for change in (
        {"name": "x"},
        {"prompts": ["limit", "credential"]},
        {"inventory_id": None},
        {"survey_enabled": False},
    ):
        api.patch(t, change, expect=409)
    api.patch(t, {"verbosity": 1})
    api.delete(t, expect=409)
    api.delete(f"/teams/{api.get('/machines')['team_id']}", expect=409)
    assert not api.get(f"/templates?team={api.get('/machines')['team_id']}&built_in=run_commands")
    host = by_name(api)["ha1"]["host_id"]
    api.delete(f"/inventories/{ha['inventory']}/hosts/{host}", expect=409)


# --- available releases ----------------------------------------------------------------------------


def test_a_worker_lists_the_releases(client, worker, api, ha, fresh):  # noqa: F811
    def asked(name: str = "ha1", **more) -> str | None:
        r = client.post(
            f"/api/internal/workers/{name}/heartbeat", json={"role": "all", "version": "0.3.0", **more}, headers=worker
        )
        return r.json()["release_tags"]

    with fresh.sessions() as db:
        check = db.get(m.ReleaseCheck, IMAGE)
        check.checked_at, check.claimed_at = datetime.now(UTC), None
        db.commit()
    assert asked() is None
    api.post("/machines/check-releases", {}, expect=202)
    assert api.get("/machines")["releases"]["checking"]
    assert asked("dmz1", zone="dmz") is None  # not from another network
    assert asked() == IMAGE
    assert asked("ha2") is None  # one is at it
    body = {"image": IMAGE, "tags": ["latest", "0.3.0", "0.3.2", "sha-1234"]}
    assert client.put("/api/internal/release-tags", json=body, headers=worker).status_code == 204
    found = api.get("/machines")["releases"]
    assert found["newest"] == found["newest_minor"] == "0.3.2" and found["checked_at"] and not found["checking"]
    # A failure keeps the last tags.
    assert (
        client.put("/api/internal/release-tags", json={"image": IMAGE, "error": "denied"}, headers=worker).status_code
        == 204
    )
    found = api.get("/machines")["releases"]
    assert found["error"] == "denied" and found["newest"] == "0.3.2"
