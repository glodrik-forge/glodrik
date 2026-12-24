# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Workers in the database, dispatching jobs to workers that have their commit, copies, down, resync,
self-healing and the topology view."""

from __future__ import annotations

import threading
import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, select

from conftest import VERSION, sign_in
from glodrik_api import versions
from test_projects import C1, C2
from test_resources import api, setup, uid  # noqa: F401 - fixtures

SOURCE = "ssh://glodrik@infra01/"


@pytest.fixture(autouse=True)
def _only_w_afterwards(api):  # noqa: F811
    """The workers a test registers go again: they'd stay online and get other tests' jobs."""
    yield
    for x in api.get("/workers"):
        if x["name"] != "w":
            api.delete(f"/workers/{x['id']}")


def beat(client, worker, name, role="playbooks", **extra) -> dict:
    r = client.post(
        f"/api/internal/workers/{name}/heartbeat", json={"role": role, "version": VERSION, **extra}, headers=worker
    )
    assert r.status_code == 200, r.text
    return r.json()


def report(client, worker, name, project_id, status, started_at, error=None):
    r = client.put(
        f"/api/internal/workers/{name}/copies/{project_id}",
        headers=worker,
        json={"status": status, "source": SOURCE, "started_at": started_at.isoformat(), "error": error},
    )
    assert r.status_code == 204, r.text


def wait_for(api, job_id, check, timeout=10.0) -> dict:
    deadline = time.monotonic() + timeout
    while True:
        job = api.get(f"/jobs/{job_id}")
        if check(job) or time.monotonic() > deadline:
            return job
        time.sleep(0.2)


@pytest.fixture
def copier(api, client, worker):
    """A worker taking only playbooks, removed afterwards; the worker "w" is enabled again afterwards."""
    name = f"copier-{uid()}"
    beat(client, worker, name, running=0)
    found = next(w for w in api.get("/workers") if w["name"] == name)
    yield found
    w = next(x for x in api.get("/workers") if x["name"] == "w")
    api.patch(f"/workers/{w['id']}", {"enabled": True})
    api.delete(f"/workers/{found['id']}")


@pytest.fixture
def git_project(api, setup):
    project = api.post("/projects", {"name": f"git-{uid()}", "url": "https://git.example.com/infra.git"})
    template = api.post(
        "/templates",
        {
            "name": f"git-{uid()}",
            "project_id": project["id"],
            "playbook": "site.yml",
            "limit": "all",
            "inventory_id": setup["inv"]["id"],
            "execution_environment_id": setup["template"]["execution_environment_id"],
        },
    )
    return {"project": project, "template": template}


def sync_from_source(api, client, worker, project_id, revision=C1, **extra) -> dict:
    sync = api.post(f"/projects/{project_id}/sync", {})
    assert sync["assigned_worker"] == "w"  # the only worker taking syncs
    assert (
        client.post(f"/api/internal/jobs/{sync['id']}/start", json={"worker": "w"}, headers=worker).status_code == 200
    )
    r = client.post(
        f"/api/internal/jobs/{sync['id']}/finish",
        headers=worker,
        json={
            "status": "successful",
            "project_revision": revision,
            "playbooks": ["site.yml"],
            "project_source": SOURCE,
            **extra,
        },
    )
    assert r.status_code == 200, r.text
    return api.get(f"/jobs/{sync['id']}")


def test_registration_and_admin_only(api, client, worker, copier):
    assert (copier["role"], copier["state"], copier["online"], copier["version"], copier["other_version"]) == (
        "playbooks",
        "online",
        True,
        VERSION,
        False,
    )
    assert (
        client.post("/api/internal/workers/bad name/heartbeat", json={"role": "all"}, headers=worker).status_code == 422
    )
    assert client.post("/api/internal/workers/x/heartbeat", json={"role": "boss"}, headers=worker).status_code == 422
    n = uuid.uuid4().hex[:6]
    api.post("/users", {"username": f"plain-{n}", "password": "correct horse battery"})
    plain = sign_in(client, f"plain-{n}", "correct horse battery")
    for path in ("/api/topology", "/api/workers"):
        assert client.get(path, headers=plain).status_code == 403
    assert client.post(f"/api/workers/{copier['id']}/resync", headers=plain).status_code == 403
    # Workers can't be reached with a user's session, nor users' endpoints with the worker token.
    assert client.post("/api/internal/workers/x/heartbeat", json={"role": "all"}, headers=plain).status_code == 403


def test_jobs_go_to_workers_with_the_commit(api, client, worker, copier, git_project):
    p, t = git_project["project"], git_project["template"]
    api.patch(f"/templates/{t['id']}", {"allow_simultaneous": True})
    w = next(x for x in api.get("/workers") if x["name"] == "w")
    sync = sync_from_source(api, client, worker, p["id"])
    # "w" ran the sync, the copier has no copy: "w" gets the job.
    assert api.post(f"/templates/{t['id']}/launch", {})["assigned_worker"] == "w"

    api.patch(f"/workers/{w['id']}", {"enabled": False})
    waiting = api.post(f"/templates/{t['id']}/launch", {})
    assert waiting["assigned_worker"] is None and "has commit 111111111111" in waiting["pending_reason"]
    # A copy started before the sync finished doesn't have it; one started after does.
    finished = datetime.fromisoformat(sync["finished_at"])
    report(client, worker, copier["name"], p["id"], "ok", finished - timedelta(seconds=5))
    assert wait_for(api, waiting["id"], lambda j: j["assigned_worker"], 2)["assigned_worker"] is None
    report(client, worker, copier["name"], p["id"], "ok", finished + timedelta(seconds=1))
    assigned = wait_for(api, waiting["id"], lambda j: j["assigned_worker"])
    assert (assigned["assigned_worker"], assigned["pending_reason"]) == (copier["name"], None)
    # Only the assigned worker may start it.
    assert (
        client.post(f"/api/internal/jobs/{waiting['id']}/start", json={"worker": "w"}, headers=worker).status_code
        == 409
    )
    # Syncs never go to a worker taking only playbooks.
    sync2 = api.post(f"/projects/{p['id']}/sync", {})
    assert sync2["assigned_worker"] is None and sync2["pending_reason"] == "no online worker takes syncs"
    api.patch(f"/workers/{w['id']}", {"enabled": True})
    assert wait_for(api, sync2["id"], lambda j: j["assigned_worker"])["assigned_worker"] == "w"


def test_only_workers_of_a_compatible_version_get_work(api, client, worker, git_project):
    """A worker older than the API works with (during an update) gets no jobs, syncs or inspections; jobs wait,
    saying why, and the heartbeat's answer tells it the API's version and that it's too old."""
    p = git_project["project"]
    w = next(x for x in api.get("/workers") if x["name"] == "w")
    old = f"old-{uid()}"
    answer = beat(client, worker, old, role="all", version="0.0.1")
    assert (answer["version"], answer["compatible"]) == (VERSION, False)
    listed = next(x for x in api.get("/workers") if x["name"] == old)
    assert (listed["online"], listed["other_version"]) == (True, True)
    api.patch(f"/workers/{w['id']}", {"enabled": False})
    try:
        sync = api.post(f"/projects/{p['id']}/sync", {})
        assert sync["assigned_worker"] is None
        assert sync["pending_reason"] == (
            f"the online workers that take syncs run a version (0.0.1) older than Glodrik {versions.COMPATIBLE_FROM}, "
            f"which this Glodrik {VERSION} needs"
        )
        # Updated, it takes the waiting sync.
        beat(client, worker, old, role="all", version=VERSION)
        assert wait_for(api, sync["id"], lambda j: j["assigned_worker"])["assigned_worker"] == old
    finally:
        api.patch(f"/workers/{w['id']}", {"enabled": True})


def test_failed_copy_down_resync_self_heal(api, client, worker, copier, git_project):
    p, t = git_project["project"], git_project["template"]
    w = next(x for x in api.get("/workers") if x["name"] == "w")
    sync = sync_from_source(api, client, worker, p["id"])
    after = datetime.fromisoformat(sync["finished_at"]) + timedelta(seconds=1)
    report(client, worker, copier["name"], p["id"], "ok", after)
    api.patch(f"/workers/{w['id']}", {"enabled": False})
    job = api.post(f"/templates/{t['id']}/launch", {})
    assert job["assigned_worker"] == copier["name"]

    # Three failed attempts on the worker: the copy failed, the worker down; it can't start what it got.
    report(client, worker, copier["name"], p["id"], "failed", after, error="ssh: connect to host infra01: refused")
    me = next(x for x in api.get("/workers") if x["name"] == copier["name"])
    assert me["state"] == "down" and "refused" in me["down_reason"]
    assert me["copies"][0]["status"] == "failed" and me["copies"][0]["project_name"] == p["name"]
    assert (
        client.post(
            f"/api/internal/jobs/{job['id']}/start", json={"worker": copier["name"]}, headers=worker
        ).status_code
        == 409
    )
    assert beat(client, worker, copier["name"])["state"] == "down"
    # Its pending job goes to another worker once one can take it.
    api.patch(f"/workers/{w['id']}", {"enabled": True})
    assert wait_for(api, job["id"], lambda j: j["assigned_worker"] == "w")["assigned_worker"] == "w"

    # The source lacking a project isn't the worker's fault: it isn't taken down by that.
    other = api.post("/projects", {"name": f"git-{uid()}", "url": "https://git.example.com/other.git"})
    report(client, worker, copier["name"], other["id"], "missing", after, error="the sync worker has no copy")
    me = next(x for x in api.get("/workers") if x["name"] == copier["name"])
    assert me["state"] == "down" and {c["status"] for c in me["copies"]} == {"failed", "missing"}

    # Self-healing settings reach the worker; a resync is requested once.
    api.patch(f"/workers/{copier['id']}", {"self_heal": True, "self_heal_minutes": 2})
    api.patch(f"/workers/{copier['id']}", {"self_heal_minutes": 0}, expect=422)
    api.post(f"/workers/{copier['id']}/resync", {}, expect=200)
    first, second = beat(client, worker, copier["name"]), beat(client, worker, copier["name"])
    assert (first["resync"], first["self_heal"], first["self_heal_minutes"], second["resync"]) == (True, True, 2, False)
    api.post(f"/workers/{w['id']}/resync", {}, expect=409)  # it syncs itself
    # The copy works again: online.
    report(client, worker, copier["name"], p["id"], "ok", after)
    assert next(x for x in api.get("/workers") if x["name"] == copier["name"])["state"] == "online"
    # Disabled stays disabled whatever its copies do.
    api.patch(f"/workers/{copier['id']}", {"enabled": False})
    report(client, worker, copier["name"], p["id"], "ok", after)
    assert next(x for x in api.get("/workers") if x["name"] == copier["name"])["state"] == "disabled"


def test_offline_workers_lose_their_pending_jobs(api, client, worker, copier, setup):
    """A local project's job can go anywhere; when its worker goes offline before starting it, it's reassigned."""
    from glodrik_api import dispatch
    from glodrik_api import models as m

    w = next(x for x in api.get("/workers") if x["name"] == "w")
    api.patch(f"/workers/{w['id']}", {"enabled": False})
    job = api.post(f"/templates/{setup['template']['id']}/launch", {})
    assert job["assigned_worker"] == copier["name"]
    sessions = client.app.state.sessions
    with sessions() as s:
        s.get(m.Worker, uuid.UUID(copier["id"])).last_seen_at = datetime.now(UTC) - timedelta(days=2)
        s.commit()
    api.patch(f"/workers/{w['id']}", {"enabled": True})
    st = client.app.state
    dispatch.dispatch(sessions, st.valkey, st.keys, st.settings.worker_offline_seconds)
    # The app's own dispatcher (woken by the patch) may hold the job for a pass that saw no worker yet; this call
    # then skips it (locked rows are skipped), and the next pass assigns it.
    assert wait_for(api, job["id"], lambda j: j["assigned_worker"] == "w")["assigned_worker"] == "w"
    assert not next(x for x in api.get("/workers") if x["name"] == copier["name"])["online"]


def test_topology(api, client, worker, copier):
    topo = api.get("/topology")
    assert topo["database"]["status"] == "ok" and topo["database"]["details"]["version"]
    assert topo["valkey"]["status"] == "ok" and "w" in topo["valkey"]["details"]["worker_queues"]
    assert any(a["status"] == "ok" and "glodrik-dispatcher" in a["details"]["threads"] for a in topo["api"])
    assert {copier["name"], "w"} <= {x["name"] for x in topo["workers"]}


def test_missing_on_the_source_keeps_the_worker_online(api, client, worker, copier, git_project):
    p = git_project["project"]
    sync = sync_from_source(api, client, worker, p["id"])
    after = datetime.fromisoformat(sync["finished_at"]) + timedelta(seconds=1)
    report(client, worker, copier["name"], p["id"], "missing", after, error="the sync worker has no copy")
    me = next(x for x in api.get("/workers") if x["name"] == copier["name"])
    assert me["state"] == "online" and me["copies"][0]["status"] == "missing"
    w = next(x for x in api.get("/workers") if x["name"] == "w")
    api.patch(f"/workers/{w['id']}", {"enabled": False})
    job = api.post(f"/templates/{git_project['template']['id']}/launch", {})
    assert job["assigned_worker"] is None  # a missing copy can't run the commit


def test_retention(api, client, worker, admin, git_project, setup):
    """Workers keep the project's commits, each branch's latest sync and recent jobs' commits; deleted and
    local projects aren't listed."""
    from glodrik_api import models as m

    p, t = git_project["project"], git_project["template"]
    old, branch_old, recent, content, sub = "a" * 40, "b" * 40, "c" * 40, "d" * 40, "e" * 40
    first = sync_from_source(api, client, worker, p["id"], revision=old)
    sync_from_source(
        api,
        client,
        worker,
        p["id"],
        revision=C2,
        project_content_revision=content,
        project_submodules=[{"path": "lib", "module": "modules/lib", "commit": sub}],
    )
    used = api.post(f"/templates/{t['id']}/launch", {})  # pending, with the project's commit
    sessions, long_ago = client.app.state.sessions, datetime.now(UTC) - timedelta(days=200)
    with sessions() as s:
        s.get(m.Job, uuid.UUID(first["id"])).finished_at = long_ago
        base = dict(
            kind="project_sync",
            project_id=uuid.UUID(p["id"]),
            template_name=p["name"],
            organization_id=s.get(m.Job, uuid.UUID(first["id"])).organization_id,
            status="successful",
        )
        # A template's branch synced long ago: its latest sync stays; a job of 200 days ago doesn't.
        s.add(
            m.Job(id=uuid.uuid4(), project_branch="feature", project_revision=branch_old, finished_at=long_ago, **base)
        )
        s.add(
            m.Job(
                id=uuid.uuid4(),
                project_branch="feature",
                project_revision=recent,
                finished_at=datetime.now(UTC) - timedelta(days=1),
                **base,
            )
        )
        s.add(
            m.Job(
                id=uuid.uuid4(),
                project_branch="feature",
                project_revision="f" * 40,
                finished_at=long_ago - timedelta(days=1),
                **base,
            )
        )
        s.get(m.Job, uuid.UUID(used["id"])).project_revision = "9" * 40  # a relaunch of an old commit
        s.commit()
    local = setup["template"]["project_id"]

    def plan() -> dict:
        r = client.get("/api/internal/workers/w/retention", headers=worker)  # noqa: E501
        assert r.status_code == 200, r.text
        return r.json()

    got = plan()
    assert (got["prune"], got["retention_days"]) == (True, 90)
    keep = {x["project_id"]: set(x["keep"]) for x in got["projects"]}
    assert local not in keep
    assert keep[p["id"]] == {C2, content, sub, recent, "9" * 40}

    # Asked per project, with whether a sync is under way (its commits aren't known yet).
    def one() -> dict:
        r = client.get(f"/api/internal/workers/w/retention?project={p['id']}", headers=worker)
        assert r.status_code == 200, r.text
        [only] = r.json()["projects"]
        return only

    assert (set(one()["keep"]), one()["syncing"]) == (keep[p["id"]], False)
    with sessions() as s:
        s.add(m.Job(id=uuid.uuid4(), status="running", **{k: v for k, v in base.items() if k != "status"}))
        s.commit()
    assert one()["syncing"] is True
    # Deleted projects aren't listed: workers remove their clones.
    with sessions() as s:
        s.delete(s.get(m.Job, uuid.UUID(used["id"])))
        s.commit()
    api.delete(f"/templates/{t['id']}")
    api.delete(f"/projects/{p['id']}")
    assert p["id"] not in {x["project_id"] for x in plan()["projects"]}
    assert client.get("/api/internal/workers/w/retention", headers=admin).status_code == 403


def test_jobs_no_worker_can_take_dont_hold_up_newer_ones(api, client, worker, setup, monkeypatch):
    """Dispatch looks at every waiting job, in batches: a backlog of jobs for a commit no worker has, older than a
    job a worker can take, doesn't keep that job waiting."""
    from glodrik_api import dispatch
    from glodrik_api import models as m

    monkeypatch.setattr(dispatch, "BATCH", 3)
    org_id = setup["inv"]["organization_id"]
    sessions = client.app.state.sessions
    stuck = []
    with sessions() as s:
        for _ in range(7):
            job = m.Job(
                id=uuid.uuid4(),
                template_name="stuck",
                organization_id=uuid.UUID(org_id),
                project_revision="f" * 40,
                status="pending",
                created_at=datetime.now(UTC) - timedelta(hours=1),
            )
            s.add(job)
            stuck.append(job.id)
        s.commit()
    try:
        job = api.post(f"/templates/{setup['template']['id']}/launch", {})
        st = client.app.state
        dispatch.dispatch(sessions, st.valkey, st.keys, st.settings.worker_offline_seconds)
        assert api.get(f"/jobs/{job['id']}")["assigned_worker"] == "w"
        with sessions() as s:
            reasons = {s.get(m.Job, i).pending_reason for i in stuck}
        assert reasons == {"no online worker has commit ffffffffffff of the project yet"}
    finally:
        with sessions() as s:
            for i in stuck:
                s.get(m.Job, i).status = "canceled"
            s.commit()


def test_jobs_no_worker_can_take_end_after_the_limit(api, client, worker, setup, monkeypatch):
    """A job no worker could take for GLODRIK_NO_WORKER_TIMEOUT_SECONDS ends with an error naming why; the clock
    starts when dispatch first finds no worker for it, and stops once one takes it."""
    from glodrik_api import dispatch
    from glodrik_api import models as m

    sessions = client.app.state.sessions
    st = client.app.state
    # The app's own dispatcher thread leaves the jobs to this test (it would lock or end them meanwhile).
    real = dispatch.dispatch
    monkeypatch.setattr(
        dispatch,
        "dispatch",
        lambda *a, **kw: 0 if threading.current_thread() is st.dispatcher else real(*a, **kw),
    )
    org_id = uuid.UUID(setup["inv"]["organization_id"])
    with sessions() as s:
        old, new = (
            m.Job(
                id=uuid.uuid4(),
                template_name="stuck",
                organization_id=org_id,
                project_revision="e" * 40,
                status="pending",
            )
            for _ in range(2)
        )
        s.add_all([old, new])
        s.commit()
        old_id, new_id = old.id, new.id

    def run():
        return dispatch.dispatch(
            sessions,
            st.valkey,
            st.keys,
            st.settings.worker_offline_seconds,
            no_worker_seconds=3600,
        )

    run()
    first = api.get(f"/jobs/{old_id}")
    assert (
        first["status"] == "pending" and first["no_worker_since"] and "commit eeeeeeeeeeee" in first["pending_reason"]
    )
    with sessions() as s:
        s.get(m.Job, old_id).no_worker_since = datetime.now(UTC) - timedelta(hours=2)
        s.commit()
    run()
    ended = api.get(f"/jobs/{old_id}")
    assert ended["status"] == "error" and ended["finished_at"]
    assert ended["error"] == (
        "no worker could take it within 1 h: no online worker has commit eeeeeeeeeeee of the project yet"
    )
    assert api.get(f"/jobs/{new_id}")["status"] == "pending"  # its hour isn't up
    # Without a limit (dispatches right after a request), nothing ends.
    with sessions() as s:
        s.get(m.Job, new_id).no_worker_since = datetime.now(UTC) - timedelta(hours=2)
        s.commit()
    dispatch.dispatch(sessions, st.valkey, st.keys, st.settings.worker_offline_seconds)
    assert api.get(f"/jobs/{new_id}")["status"] == "pending"
    with sessions() as s:
        s.get(m.Job, new_id).status = "canceled"
        s.commit()
    # A job a worker takes has no clock running.
    job = api.post(f"/templates/{setup['template']['id']}/launch", {})
    assert job["assigned_worker"] and job["no_worker_since"] is None


def test_no_worker_timeout_setting(monkeypatch):
    from glodrik_api.settings import Settings

    monkeypatch.setenv("GLODRIK_NO_WORKER_TIMEOUT_SECONDS", "900")
    assert Settings.from_env().no_worker_timeout_seconds == 900


def test_topology_brokers_and_gateways(api, client, worker, setup):
    """A running playbook job is a broker on its worker; a gateway's state comes from the workers' latest checks
    (gateway_checks.py), its use from the brokers' connections; one reached through another has that one's state."""
    from glodrik_api import models as m

    t, now = setup["template"], datetime.now(UTC)
    with client.app.state.sessions() as s:
        running = m.Job(
            id=uuid.uuid4(),
            kind="playbook",
            template_id=uuid.UUID(t["id"]),
            template_name=t["name"],
            organization_id=uuid.UUID(setup["inv"]["organization_id"]),
            inventory_id=uuid.UUID(t["inventory_id"]),
            status="running",
            worker="w",
            started_at=now,
        )
        s.add(running)
        s.commit()
        running_id = str(running.id)
    topo = api.get("/topology")
    broker = next(b for b in topo["brokers"] if b["job_id"] == running_id)
    assert broker["worker"] == "w" and broker["template_name"] == t["name"]
    gws = {g["id"]: g for g in topo["gateways"]}
    dmz, outer = gws[setup["dmz"]["id"]], gws[setup["outer"]["id"]]
    # Set on a group: its members and its children's; nothing checked them yet.
    assert (dmz["hosts"], dmz["status"], dmz["checks"]) == (3, "off", [])
    assert (outer["hosts"], outer["status"], outer["reached"], outer["last_used_at"]) == (0, "off", 0, None)
    assert dmz["via_id"] == setup["outer"]["id"]
    # Once brokers connected through it (the workers' figures in the metrics store): three connections opened,
    # one refused login (the gateway did its part), none failed.
    from glodrik_api import metrics_store

    store = metrics_store.Store(client.app.state.metrics_engine)
    metrics_store.ensure_schema(store.engine)
    points = [
        {
            "n": "glodrik.broker.connections",
            "u": "{connection}/s",
            "l": {"gateway": setup["dmz"]["id"], "result": r},
            "v": v,
        }
        for r, v in (("ok", 3 / 15), ("auth_failed", 1 / 15))
    ]
    store.write(
        [{"component": "worker", "instance": "w", "at": (now - timedelta(minutes=5)).timestamp(), "points": points}]
    )
    dmz = next(g for g in api.get("/topology")["gateways"] if g["id"] == setup["dmz"]["id"])
    assert (dmz["reached"], dmz["unreachable"], dmz["status"]) == (4, 0, "off") and dmz["last_used_at"]
    with client.app.state.sessions() as s:
        s.get(m.Job, uuid.UUID(running_id)).status = "canceled"
        s.commit()


def test_gateway_checks(api, client, worker, copier, setup):
    """Workers taking playbooks check the gateways they connect to directly: the heartbeat's answer names them, the
    next one brings the results. ok when every worker reaches it, warning when some do, down when none does, off
    without fresh checks; a gateway reached through another has that one's state."""
    from glodrik_api import models as m

    outer, dmz, a, b = setup["outer"]["id"], setup["dmz"]["id"], "w", copier["name"]
    targets = beat(client, worker, b)["gateways"]
    assert {"id": outer, "address": "10.0.0.1", "port": 2222} in targets and dmz not in {g["id"] for g in targets}
    assert beat(client, worker, f"syncer-{uid()}", role="syncs")["gateways"] == []

    def state(**checks):
        for name, error in checks.items():
            check = {
                "gateway_id": outer,
                "ok": error is None,
                "error": error,
                "seconds": 0.01 if error is None else None,
            }
            stray = {"gateway_id": str(uuid.uuid4()), "ok": True}  # a gateway deleted meanwhile: dropped
            beat(
                client,
                worker,
                {"a": a, "b": b}[name],
                role="all" if name == "a" else "playbooks",
                gateway_checks=[check, stray],
            )
        gws = {g["id"]: g for g in api.get("/topology")["gateways"]}
        return gws[outer], gws[dmz]["status"]

    try:
        o, inner = state(a=None, b=None)
        assert (o["status"], inner) == ("ok", "ok")
        assert [(c["worker"], c["ok"], c["error"]) for c in o["checks"]] == sorted([(a, True, None), (b, True, None)])
        o, inner = state(b="connection refused")
        assert (o["status"], inner) == ("warning", "warning")
        assert next(c for c in o["checks"] if c["worker"] == b)["error"] == "connection refused"
        # A worker that's down or disabled gets no jobs, but its checks still count.
        with client.app.state.sessions() as s:
            s.get(m.Worker, uuid.UUID(copier["id"])).state = "down"
            s.commit()
        o, _ = state()
        assert o["status"] == "warning" and len(o["checks"]) == 2
        o, inner = state(a="timed out")
        assert (o["status"], inner) == ("down", "down")
        # Only fresh checks of workers online count.
        with client.app.state.sessions() as s:
            s.get(m.Worker, uuid.UUID(copier["id"])).last_seen_at = datetime.now(UTC) - timedelta(days=1)
            s.commit()
        o, _ = state()
        assert [c["worker"] for c in o["checks"]] == [a]
        with client.app.state.sessions() as s:
            for c in s.scalars(select(m.GatewayCheck).where(m.GatewayCheck.gateway_id == uuid.UUID(outer))):
                c.checked_at = datetime.now(UTC) - timedelta(minutes=2)
            s.commit()
        o, inner = state()
        assert (o["status"], o["checks"], inner) == ("off", [], "off")
    finally:
        with client.app.state.sessions() as s:
            s.execute(delete(m.GatewayCheck).where(m.GatewayCheck.gateway_id == uuid.UUID(outer)))
            s.commit()


def test_jobs_prefer_workers_reaching_their_gateways(api, client, worker, copier, setup):
    """A job goes to a worker whose latest check reaches the gateways its inventory uses (dmz, through outer); when
    none does, it still goes to one (the worker checks again at the start)."""
    from glodrik_api import dispatch
    from glodrik_api import models as m

    outer = setup["outer"]["id"]
    template = _own_template(api, setup, allow_simultaneous=True)

    def checks(**ok):
        for name, up in ok.items():
            check = {"gateway_id": outer, "ok": up, "error": None if up else "connection refused"}
            beat(client, worker, name, role="all" if name == "w" else "playbooks", gateway_checks=[check])

    def launch() -> str:
        job = api.post(f"/templates/{template['id']}/launch", {})
        st = client.app.state
        dispatch.dispatch(st.sessions, st.valkey, st.keys, st.settings.worker_offline_seconds)
        return wait_for(api, job["id"], lambda j: j["assigned_worker"])

    jobs = []
    try:
        checks(**{"w": True, copier["name"]: False})
        jobs.append(launch())
        checks(**{"w": False, copier["name"]: True})
        jobs.append(launch())
        checks(**{"w": False, copier["name"]: False})
        jobs.append(launch())
        assert [j["assigned_worker"] for j in jobs[:2]] == ["w", copier["name"]]
        assert jobs[2]["assigned_worker"] in {"w", copier["name"]}
    finally:
        with client.app.state.sessions() as s:
            for j in jobs:
                s.get(m.Job, uuid.UUID(j["id"])).status = "canceled"
            s.execute(delete(m.GatewayCheck).where(m.GatewayCheck.gateway_id == uuid.UUID(outer)))
            s.commit()


def test_parallel_jobs_setting(api, client, worker, copier):
    """The worker reports its jobs at a time; an admin's choice goes out with the heartbeat's answer."""
    report = {"cpus": 8, "memory_mb": 7600, "jobs": 4, "locked": False}
    assert beat(client, worker, copier["name"], capacity=report)["parallel_jobs"] is None
    me = next(w for w in api.get("/workers") if w["id"] == copier["id"])
    assert me["capacity"] == report and me["parallel_jobs"] is None
    assert api.patch(f"/workers/{me['id']}", {"parallel_jobs": 6})["parallel_jobs"] == 6
    assert beat(client, worker, copier["name"], capacity=report)["parallel_jobs"] == 6
    for bad in (0, 257):
        api.patch(f"/workers/{me['id']}", {"parallel_jobs": bad}, expect=422)
    assert api.patch(f"/workers/{me['id']}", {"parallel_jobs": None})["parallel_jobs"] is None


def test_bigger_workers_get_more_jobs():
    from glodrik_api import dispatch
    from glodrik_api import models as m

    big, small, old = m.Worker(capacity={"jobs": 8}), m.Worker(capacity={"jobs": 2}), m.Worker(capacity=None)
    assert dispatch._usage(big, 3) < dispatch._usage(small, 1) < dispatch._usage(old, 1)


def _own_template(api, setup, **extra):
    keys = ("project_id", "playbook", "inventory_id", "execution_environment_id", "limit")
    return api.post("/templates", {"name": f"par-{uid()}", **{k: setup["template"][k] for k in keys}, **extra})


def _step(client, auth, job, step, **body):
    r = client.post(f"/api/internal/jobs/{job['id']}/{step}", json=body, headers=auth)
    assert r.status_code == 200, r.text


def test_a_templates_jobs_wait_for_each_other(api, client, worker, setup):
    """Unless it allows simultaneous jobs, a template's next job gets a worker when the one before it is done, and
    other templates' jobs don't wait for it."""
    t = _own_template(api, setup)
    assert t["allow_simultaneous"] is False
    first, second, third = (api.post(f"/templates/{t['id']}/launch", {}) for _ in range(3))
    assert first["assigned_worker"] == "w"
    for waiting in (second, third):
        assert waiting["assigned_worker"] is None and "another job of this template" in waiting["pending_reason"]
    other = api.post(f"/templates/{_own_template(api, setup)['id']}/launch", {})
    assert other["assigned_worker"] == "w"
    _step(client, worker, first, "start", worker="w")
    assert api.get(f"/jobs/{second['id']}")["assigned_worker"] is None  # running counts too
    _step(client, worker, first, "finish", status="successful", rc=0)
    second = api.get(f"/jobs/{second['id']}")
    assert (second["assigned_worker"], second["pending_reason"]) == ("w", None)
    assert api.get(f"/jobs/{third['id']}")["assigned_worker"] is None
    api.patch(f"/templates/{t['id']}", {"allow_simultaneous": True})
    assert wait_for(api, third["id"], lambda j: j["assigned_worker"])["assigned_worker"] == "w"
    fourth = api.post(f"/templates/{t['id']}/launch", {})
    assert fourth["assigned_worker"] == "w"
    for job in (second, third, fourth, other):
        _step(client, worker, job, "finish", status="canceled")


def test_library_settings(api, client, worker):
    """A worker taking syncs reports its Library capacity; an admin's choice reaches it with the heartbeat's
    answer, null goes back to its CPUs; workers that only run playbooks have none."""
    name = f"sync-{uid()}"
    report = {"cpus": 8, "memory_mb": 7600, "jobs": 2, "threads": 4, "locked": ["threads"]}
    first = beat(client, worker, name, role="syncs", library=report)
    assert (first["library_jobs"], first["library_threads"]) == (None, None)
    me = next(x for x in api.get("/workers") if x["name"] == name)
    assert me["library"] == report and (me["library_jobs"], me["library_threads"]) == (None, None)

    out = api.patch(f"/workers/{me['id']}", {"library_jobs": 3, "library_threads": 6})
    assert (out["library_jobs"], out["library_threads"]) == (3, 6)
    answer = beat(client, worker, name, role="syncs", library=report)
    assert (answer["library_jobs"], answer["library_threads"]) == (3, 6)
    api.patch(f"/workers/{me['id']}", {"library_jobs": 0}, expect=422)
    api.patch(f"/workers/{me['id']}", {"library_threads": 65}, expect=422)
    out = api.patch(f"/workers/{me['id']}", {"library_jobs": None})  # back to the CPUs; threads stay
    assert (out["library_jobs"], out["library_threads"]) == (None, 6)
    beat(client, worker, name, role="syncs", library={**report, "locked": ["jobs"]})
    assert next(x for x in api.get("/workers") if x["name"] == name)["library"]["locked"] == ["jobs"]

    playbooks = f"play-{uid()}"
    beat(client, worker, playbooks)
    other = next(x for x in api.get("/workers") if x["name"] == playbooks)
    assert other["library"] is None
    api.patch(f"/workers/{other['id']}", {"library_jobs": 2}, expect=409)
