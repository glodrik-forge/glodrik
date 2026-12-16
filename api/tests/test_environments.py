# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Execution environments (environments.py, docs: design/execution-environments.md): owned like credentials,
picked by templates, inventory sources and test runs, pulled with a registry credential, inspected by workers."""

from __future__ import annotations

import importlib.util
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import update

from conftest import VERSION, sign_in
from glodrik_api import models as m
from test_resources import api, setup, uid  # noqa: F401 - fixtures
from test_users import PASSWORD, make_user  # noqa: F401 - a fixture

INSPECTION = {
    "digest": "sha256:" + "a" * 64,
    "python": "3.12.1",
    "ansible_core": "2.16.14",
    "ansible_runner": "2.4.2",
    "collections": [{"name": "community.general", "version": "9.0.0"}],
    "tools": {"ansible-runner": True, "ssh": True, "setsid": True, "sshpass": False, "git": True},
    "os": "Red Hat Enterprise Linux 9.4",
}


def ee(api, image="quay.io/acme/ee-minimal:2.16", expect=201, **kw):
    return api.post("/execution-environments", {"name": f"ee-{uid()}", "image": image, **kw}, expect=expect)


def registry(api, url="https://quay.io", expect=201, **kw):
    return api.post(
        "/credentials",
        {
            "name": f"reg-{uid()}",
            "kind": "registry",
            "url": url,
            "username": "robot",
            "password": "reg-token-123",
            **kw,
        },
        expect=expect,
    )


def claim(client, worker, ee_id, name="w", tries=500):
    """Heartbeats until the worker is given the inspection (other tests' pending ones come first)."""
    for _ in range(tries):
        r = client.post(
            f"/api/internal/workers/{name}/heartbeat", json={"role": "all", "version": VERSION}, headers=worker
        )
        assert r.status_code == 200, r.text
        if ee_id in r.json()["inspect"]:
            return
    raise AssertionError("the inspection was never handed out")


def test_execution_environments(api, client, admin):
    e = ee(api, description="RHEL 8 targets")
    assert (e["image"], e["pull"], e["registry_credential_id"], e["inspection_status"]) == (
        "quay.io/acme/ee-minimal:2.16",
        "missing",
        None,
        "pending",
    )
    assert e["team_id"] == api.team["id"] and "edit" in e["access"]
    assert any(x["id"] == e["id"] for x in api.get("/execution-environments"))
    for bad in ("Quay.io/x", "https://quay.io/x", "a b", "", "x:", "quay.io/x@sha256:1"):
        r = client.post(
            "/api/execution-environments",
            headers=admin,
            json={"name": f"bad-{uid()}", "image": bad, "team_id": api.team["id"]},
        )
        assert r.status_code == 422, bad
    ee(api, pull="sometimes", expect=422)
    for image in (
        "ee:latest",
        "localhost/glodrik-management-ee:dev",
        "registry.example.com:5000/a/b_c/ee:v1.2",
        "quay.io/x/ee@sha256:" + "0" * 64,
    ):
        assert ee(api, image=image)["image"] == image
    # Changes are in the audit log; a new image is inspected again.
    api.patch(f"/execution-environments/{e['id']}", {"image": "quay.io/acme/ee-minimal:2.18", "pull": "always"})
    entries = api.get(f"/audit?action=execution_environment.updated&object={e['id']}")["items"]
    assert entries and entries[0]["changes"]["image"]["new"] == "quay.io/acme/ee-minimal:2.18"
    api.patch(f"/execution-environments/{e['id']}", {"image": None}, expect=422)
    api.delete(f"/execution-environments/{e['id']}")


def test_registry_credentials(api):
    reg = registry(api)
    assert reg["kind"] == "registry" and reg["url"] == "https://quay.io" and reg["has_password"]
    registry(api, url="quay.io", expect=422)  # https:// and the host
    registry(api, url="https://quay.io/some/path", expect=422)
    api.post(
        "/credentials",
        {"name": f"reg-{uid()}", "kind": "registry", "url": "https://quay.io", "password": "x"},
        expect=422,
    )  # a username
    e = ee(api, registry_credential_id=reg["id"])
    assert e["registry_credential_id"] == reg["id"]
    # The credential must be for the image's registry, and a registry credential.
    other = registry(api, url="https://registry.example.com:5000")
    r = api.post(
        "/execution-environments",
        {"name": f"ee-{uid()}", "image": "quay.io/x/ee:1", "registry_credential_id": other["id"]},
        expect=422,
    )
    assert "registry.example.com:5000" in r["detail"] and "quay.io" in r["detail"]
    ee(api, image="docker.io/library/ee:1", registry_credential_id=reg["id"], expect=422)
    ssh = api.post("/credentials", {"name": f"ssh-{uid()}", "username": "u", "password": "p"})
    ee(api, registry_credential_id=ssh["id"], expect=422)
    api.patch(f"/execution-environments/{e['id']}", {"image": "registry.example.com:5000/x/ee:1"}, expect=422)
    api.patch(
        f"/execution-environments/{e['id']}",
        {"image": "registry.example.com:5000/x/ee:1", "registry_credential_id": other["id"]},
    )


def test_templates_and_sources(api, setup, client, worker, tmp_path):
    reg = registry(api)
    e = ee(api, image="quay.io/acme/ee:1", pull="always", registry_credential_id=reg["id"])
    t = api.patch(f"/templates/{setup['template']['id']}", {"execution_environment_id": e["id"]})
    assert (t["execution_environment_id"], t["ee_image"]) == (e["id"], "quay.io/acme/ee:1")
    job = api.post(f"/templates/{t['id']}/launch", {})
    assert (job["ee_image"], job["execution_environment_id"]) == ("quay.io/acme/ee:1", e["id"])
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert (spec["ee_image"], spec["ee_pull"], spec["ee_id"], spec["ee_digest"]) == (
        "quay.io/acme/ee:1",
        "always",
        e["id"],
        None,
    )
    assert spec["ee_registry"] == {"host": "quay.io", "username": "robot", "password": "reg-token-123"}
    # In use: not deleted. Changing the image after the launch: the job keeps the image it was launched with.
    api.delete(f"/execution-environments/{e['id']}", expect=409)
    api.patch(f"/execution-environments/{e['id']}", {"image": "quay.io/acme/ee:2"})
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert spec["ee_image"] == "quay.io/acme/ee:1"
    # Inventory sources: the management EE (none), or one of the organization's.
    inv = setup["inv"]
    src = api.post(
        f"/inventories/{inv['id']}/sources",
        {"name": f"s-{uid()}", "project_id": setup["project"]["id"], "path": "hosts.yml"},
    )
    assert src["execution_environment_id"] is None
    src = api.patch(f"/inventories/{inv['id']}/sources/{src['id']}", {"execution_environment_id": e["id"]})
    assert src["execution_environment_id"] == e["id"]
    sync = api.post(f"/inventories/{inv['id']}/sources/{src['id']}/sync", {})
    spec = client.get(f"/api/internal/jobs/{sync['id']}/spec", headers=worker).json()
    assert spec["ee_image"] == "quay.io/acme/ee:2" and spec["ee_pull"] == "always"
    usage = api.get(f"/execution-environments/{e['id']}/usage")
    assert {(u["kind"], u["id"]) for u in usage["uses"]} == {("template", t["id"]), ("inventory_source", src["id"])}
    assert usage["hidden"] == 0
    listed = next(
        x for x in api.get(f"/execution-environments?organization={e['organization_id']}") if x["id"] == e["id"]
    )
    assert listed["use_count"] == 2
    # Its Jobs tab: the jobs and syncs that ran in it.
    runs = api.get(f"/job-runs?environment={e['id']}")
    assert sync["id"] in [r["id"] for r in runs["items"]]


def test_who_may_use_them(api, setup, client, make_user):  # noqa: F811
    other = api.post("/teams", {"organization_id": api.team["organization_id"], "name": f"other-{uid()}"})
    theirs = ee(api, team_id=other["id"])
    ours = ee(api, organization_id=api.team["organization_id"])  # the organization's: every member may use it
    user = make_user()
    api.post("/grants", {"user_id": user["id"], "role": "editor", "scope_type": "team", "scope_id": api.team["id"]})
    headers = sign_in(client, user["username"], PASSWORD)
    path = f"/api/templates/{setup['template']['id']}"
    assert client.patch(path, json={"execution_environment_id": theirs["id"]}, headers=headers).status_code in (
        403,
        422,
    )
    assert client.patch(path, json={"execution_environment_id": ours["id"]}, headers=headers).status_code == 200
    assert client.get(f"/api/execution-environments/{theirs['id']}", headers=headers).status_code == 404
    # A grant to the user isn't enough: the template's team may not use it. Shared with the team, it is.
    api.post(
        "/grants",
        {"user_id": user["id"], "role": "use", "scope_type": "execution_environment", "scope_id": theirs["id"]},
    )
    assert client.patch(path, json={"execution_environment_id": theirs["id"]}, headers=headers).status_code == 422
    api.post(
        "/grants",
        {
            "grantee_team_id": api.team["id"],
            "role": "use",
            "scope_type": "execution_environment",
            "scope_id": theirs["id"],
        },
    )
    r = client.patch(path, json={"execution_environment_id": theirs["id"]}, headers=headers)
    assert r.status_code == 200, r.text
    assert (
        client.patch(f"/api/execution-environments/{theirs['id']}", json={"pull": "never"}, headers=headers).status_code
        == 403
    )


def test_inspection(api, client, worker, settings):
    reg = registry(api)
    e = ee(api, image="quay.io/acme/inspect-me:1", registry_credential_id=reg["id"])
    claim(client, worker, e["id"])
    got = api.get(f"/execution-environments/{e['id']}")
    assert (got["inspection_status"], got["inspection_worker"]) == ("running", "w")
    # The worker gets what it pulls with, and reports what it found.
    spec = client.get(f"/api/internal/execution-environments/{e['id']}/spec", headers=worker).json()
    assert spec == {
        "ee_image": "quay.io/acme/inspect-me:1",
        "ee_pull": "missing",
        "ee_id": e["id"],
        "ee_digest": None,
        "ee_registry": {"host": "quay.io", "username": "robot", "password": "reg-token-123"},
    }
    assert client.get(f"/api/internal/execution-environments/{e['id']}/spec").status_code in (401, 403)  # workers only
    r = client.put(
        f"/api/internal/execution-environments/{e['id']}/inspection",
        headers=worker,
        json={
            "status": "ok",
            "inspection": {
                **INSPECTION,
                "tools": {**INSPECTION["tools"], "ssh": False, "setsid": False, "sshpass": False},
            },
        },
    )
    assert r.status_code == 204, r.text
    got = api.get(f"/execution-environments/{e['id']}")
    assert got["inspection_status"] == "ok" and got["inspection"]["ansible_core"] == "2.16.14"
    assert got["inspection"]["collections"] == [{"name": "community.general", "version": "9.0.0"}]
    assert got["missing"] == ["ssh"] and got["inspected_at"]  # setsid and sshpass are the broker's
    # Asked again: pending; a failed one says why.
    assert api.post(f"/execution-environments/{e['id']}/inspect", {}, expect=200)["inspection_status"] == "pending"
    claim(client, worker, e["id"])
    client.put(
        f"/api/internal/execution-environments/{e['id']}/inspection",
        headers=worker,
        json={"status": "failed", "error": "pulling quay.io/acme/inspect-me:1: unauthorized"},
    )
    got = api.get(f"/execution-environments/{e['id']}")
    assert got["inspection_status"] == "failed" and "unauthorized" in got["inspection_error"]
    assert got["inspection"]["ansible_core"] == "2.16.14"  # the last good one stays
    # A report nobody waits for is ignored.
    client.put(
        f"/api/internal/execution-environments/{e['id']}/inspection",
        headers=worker,
        json={"status": "ok", "inspection": INSPECTION},
    )
    assert api.get(f"/execution-environments/{e['id']}")["inspection_status"] == "failed"


def test_stale_inspections_and_syncs_only_workers(api, client, worker, settings):
    e = ee(api)
    # A worker that only syncs gets none, nor one of another version (not registered: they'd take other tests' jobs).
    from glodrik_api import environments

    with client.app.state.sessions() as db:
        now = datetime.now(UTC)
        syncs_only = m.Worker(name="syncs-only", role="syncs", state="online", version=VERSION)
        older = m.Worker(name="older", role="playbooks", state="online", version="0.0.1")
        assert environments.claim(db, syncs_only, now) == [] and environments.claim(db, older, now) == []
    claim(client, worker, e["id"])
    # Its worker never answered: after 15 minutes another heartbeat gets it again.
    with client.app.state.sessions() as s:
        s.execute(
            update(m.ExecutionEnvironment)
            .where(m.ExecutionEnvironment.id == uuid.UUID(e["id"]))
            .values(inspection_started_at=datetime.now(UTC) - timedelta(minutes=16))
        )
        s.commit()
    claim(client, worker, e["id"])


def test_workers_with_the_image(api, client, worker):
    e = ee(api, image="quay.io/acme/present:1")
    r = client.post(
        "/api/internal/workers/w/heartbeat",
        headers=worker,
        json={
            "role": "all",
            "version": VERSION,
            "images": [
                {"image": "quay.io/acme/present:1", "digest": "sha256:" + "b" * 64},
                {"image": "other:1", "digest": None},
            ],
        },
    )
    assert r.status_code == 200
    rows = {w["name"]: w for w in api.get(f"/execution-environments/{e['id']}/workers")}
    assert rows["w"]["has_image"] and rows["w"]["digest"] == "sha256:" + "b" * 64


def test_a_new_digest_is_inspected_again(api, setup, client, worker):
    e = ee(api, image="quay.io/acme/digest:1")
    claim(client, worker, e["id"])
    client.put(
        f"/api/internal/execution-environments/{e['id']}/inspection",
        headers=worker,
        json={"status": "ok", "inspection": INSPECTION},
    )
    t = api.patch(f"/templates/{setup['template']['id']}", {"execution_environment_id": e["id"]})
    for digest, again in ((INSPECTION["digest"], False), ("sha256:" + "c" * 64, True)):
        job = api.post(f"/templates/{t['id']}/launch", {})
        client.post(f"/api/internal/jobs/{job['id']}/start", json={"worker": "w"}, headers=worker)
        client.post(
            f"/api/internal/jobs/{job['id']}/finish",
            headers=worker,
            json={"status": "successful", "rc": 0, "ee_digest": digest},
        )
        assert (api.get(f"/execution-environments/{e['id']}")["inspection_status"] == "pending") == again


def test_test_runs_pick_one(api, client, admin):
    from test_testruns import COPY, body

    inv = api.post("/inventories", {"name": f"inv-{uid()}"})
    e = ee(api, image="quay.io/acme/cli:1")
    r = client.post("/api/test-runs", json=body({**inv, "ee_id": e["id"]}), headers=admin)
    assert r.status_code == 201, r.text
    assert (r.json()["ee_image"], r.json()["execution_environment_id"]) == ("quay.io/acme/cli:1", e["id"])
    assert client.put(f"/api/test-runs/{r.json()['id']}/upload", content=COPY, headers=admin).status_code == 200
    r = client.post("/api/test-runs", json=body({**inv, "ee_id": str(uuid.uuid4())}), headers=admin)
    assert r.status_code == 422


def test_migration_names():
    spec = importlib.util.spec_from_file_location(
        "m45", Path(__file__).parents[1] / "migrations/versions/0045_execution_environments.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    taken: set = set()
    assert mod.name_for("quay.io/ansible/awx-ee:latest", taken) == "awx-ee"
    assert mod.name_for("quay.io/other/awx-ee", taken) == "awx-ee-2"
    assert mod.name_for("registry:5000/x/ee-minimal:2.16", taken) == "ee-minimal-2.16"
    assert mod.name_for("ee@sha256:" + "0" * 64, taken) == "ee"
    assert mod.name_for("x/_odd_", taken) == "odd"


def test_built_in(api, client):
    """Every organization gets Glodrik's management EE; it follows the installation and can't be changed."""
    from dataclasses import replace

    from glodrik_api import environments

    state = client.app.state
    settings = state.settings
    state.settings = replace(settings, management_ee="localhost/glodrik-ee:1")
    try:
        org = api.post("/organizations", {"name": f"Built-in {uuid.uuid4().hex[:6]}"})
    finally:
        state.settings = settings

    def listed():
        return api.get(f"/execution-environments?organization={org['id']}")

    (ee,) = listed()
    assert (ee["name"], ee["image"], ee["pull"]) == ("Glodrik management EE", "localhost/glodrik-ee:1", "never")
    assert ee["built_in"] and ee["team_id"] is None and ee["inspection_status"] == "pending"
    assert "use" in ee["access"] and "edit" not in ee["access"]
    api.patch(f"/execution-environments/{ee['id']}", {"name": "mine"}, expect=409)
    api.delete(f"/execution-environments/{ee['id']}", expect=409)
    # A new image is taken over, once per organization.
    for _ in range(2):
        environments.ensure_all_built_in(state.sessions, "ghcr.io/glodrik-forge/glodrik-management-ee:latest")
    (again,) = listed()
    assert again["id"] == ee["id"] and again["pull"] == "missing" and again["image"].startswith("ghcr.io/")
    # It doesn't count as something the organization holds, unless it's used.
    assert api.get(f"/organizations/{org['id']}/summary")["environments"] == 0
    team = api.post("/teams", {"organization_id": org["id"], "name": "T"})
    api.delete(f"/organizations/{org['id']}", expect=409)
    assert len(listed()) == 1
    api.delete(f"/teams/{team['id']}")
    api.delete(f"/organizations/{org['id']}")
    with state.sessions() as session:  # the other tests' organizations go without
        for x in session.query(m.ExecutionEnvironment).filter_by(built_in=True):
            session.delete(x)
        session.commit()


def test_built_in_beside_one_of_the_same_name(api, client):
    from glodrik_api import environments

    org = api.post("/organizations", {"name": f"Named {uuid.uuid4().hex[:6]}"})
    body = {"name": "Glodrik management EE", "image": "quay.io/x/y:1", "organization_id": org["id"]}
    api.post("/execution-environments", body)
    with client.app.state.sessions() as session:
        environments.ensure_built_in(session, "quay.io/x/z:1", uuid.UUID(org["id"]))
        session.commit()
    names = [e["name"] for e in api.get(f"/execution-environments?organization={org['id']}")]
    assert sorted(names) == ["Glodrik management EE", "Glodrik management EE 2"]


def test_default_environments(api, setup, client, worker):
    """A template without an execution environment runs in its team's default, else the organization's, else the
    built-in one; changing a default changes what the next jobs run in, also a relaunch's."""
    t = setup["template"]
    team, path = api.get(f"/teams/{t['team_id']}"), f"/templates/{t['id']}"
    team_path, org_path = f"/teams/{team['id']}", f"/organizations/{team['organization_id']}"
    ours = ee(api, image="quay.io/acme/team:1")
    theirs = api.post(
        "/execution-environments",
        {"name": f"ee-{uid()}", "image": "quay.io/acme/org:1", "organization_id": team["organization_id"]},
    )

    def runs_in():
        out = api.get(path)
        return out["ee_image"], out["execution_environment_from"], out["effective_execution_environment_id"]

    def launch(**body):
        return api.post(f"{path}/launch", body)

    field = "default_execution_environment_id"
    built_in = None
    try:
        assert api.get(path)["execution_environment_from"] == "template"
        t = api.patch(path, {"execution_environment_id": None})
        assert t["execution_environment_id"] is None
        if runs_in()[0] is None:  # an installation without a management EE
            assert "no execution environment" in api.post(f"{path}/launch", {}, expect=409)["detail"]
            with client.app.state.sessions() as session:
                built_in = m.ExecutionEnvironment(
                    id=uuid.uuid4(),
                    organization_id=uuid.UUID(team["organization_id"]),
                    name=f"built-in {uid()}",
                    image="quay.io/acme/built-in:1",
                    built_in=True,
                )
                session.add(built_in)
                session.commit()
                built_in = built_in.id
            assert runs_in() == ("quay.io/acme/built-in:1", "built_in", str(built_in))

        # The organization's default is every team's: one the organization owns.
        assert "isn't shared" in api.patch(org_path, {field: ours["id"]}, expect=422)["detail"]
        assert api.patch(org_path, {field: theirs["id"]})[field] == theirs["id"]
        assert runs_in() == ("quay.io/acme/org:1", "organization", theirs["id"])
        first = launch()
        assert (first["ee_image"], first["execution_environment_id"]) == ("quay.io/acme/org:1", theirs["id"])
        spec = client.get(f"/api/internal/jobs/{first['id']}/spec", headers=worker).json()
        assert spec["ee_image"] == "quay.io/acme/org:1"

        assert api.patch(team_path, {field: ours["id"]})[field] == ours["id"]
        assert runs_in() == ("quay.io/acme/team:1", "team", ours["id"])
        # A relaunch follows the default; one chosen at launch stays the job's.
        assert api.post(f"/jobs/{first['id']}/relaunch", {})["ee_image"] == "quay.io/acme/team:1"
        launch_other = {"execution_environment_id": theirs["id"]}
        api.post(f"{path}/launch", launch_other, expect=422)
        api.patch(path, {"prompts": ["execution_environment"]})
        chosen = launch(**launch_other)
        assert chosen["ee_image"] == "quay.io/acme/org:1"
        assert api.post(f"/jobs/{chosen['id']}/relaunch", {})["ee_image"] == "quay.io/acme/org:1"

        # A default counts as a use, and keeps it from being deleted.
        uses = api.get(f"/execution-environments/{ours['id']}/usage")["uses"]
        assert [(u["kind"], u["id"]) for u in uses] == [("team", team["id"])]
        assert api.get(f"/execution-environments/{theirs['id']}/usage")["uses"][0]["kind"] == "organization"
        assert next(x for x in api.get("/execution-environments") if x["id"] == ours["id"])["use_count"] == 1
        assert "as a default" in api.delete(f"/execution-environments/{ours['id']}", expect=409)["detail"]
        # The template's own wins.
        api.patch(path, {"execution_environment_id": theirs["id"]})
        assert runs_in()[1] == "template"
    finally:
        api.patch(team_path, {field: None})
        api.patch(org_path, {field: None})
        if built_in:
            with client.app.state.sessions() as session:
                session.execute(
                    update(m.Template)
                    .where(m.Template.id == uuid.UUID(t["id"]))
                    .values(execution_environment_id=uuid.UUID(theirs["id"]))
                )
                session.execute(
                    update(m.Job)
                    .where(m.Job.execution_environment_id == built_in)
                    .values(execution_environment_id=None)
                )
                session.delete(session.get(m.ExecutionEnvironment, built_in))
                session.commit()


def test_delete_organization_with_built_in_default(api, client):
    org = api.post("/organizations", {"name": f"org-{uid()}"})
    with client.app.state.sessions() as session:
        built_in = m.ExecutionEnvironment(
            id=uuid.uuid4(), organization_id=uuid.UUID(org["id"]), name="built-in", image="localhost/x:1", built_in=True
        )
        session.add(built_in)
        session.commit()
        eid = str(built_in.id)
    api.patch(f"/organizations/{org['id']}", {"default_execution_environment_id": eid})
    api.delete(f"/organizations/{org['id']}")
