# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Project archives: with several workers in the main zone, any of them runs a project's jobs once the commit's
archive is there; jobs in zones wait for their commit's archive, the syncing worker is asked for it, workers in
zones download it, and the retention removes archives of commits no longer kept."""

from __future__ import annotations

import hashlib
import uuid

import pytest
from sqlalchemy import select

from glodrik_api import models as m
from glodrik_api import project_archives
from test_projects import C1, C2
from test_resources import api, setup, uid  # noqa: F401 - fixtures
from test_workers import beat, git_project, sync_from_source  # noqa: F401 - fixtures
from test_zones import _cancel, _dispatch


@pytest.fixture(autouse=True)
def _only_w_afterwards(api):  # noqa: F811
    yield
    for x in api.get("/workers"):
        if x["name"] != "w":
            api.delete(f"/workers/{x['id']}")


def _put(client, worker, project_id, revision, data, sha=None):
    return client.put(
        f"/api/internal/projects/{project_id}/archives/{revision}",
        content=data,
        headers={**worker, "X-Glodrik-SHA256": sha or hashlib.sha256(data).hexdigest()},
    )


def test_jobs_in_zones_wait_for_the_archive(api, client, worker, setup, git_project):  # noqa: F811
    p, t = git_project["project"], git_project["template"]
    api.patch(f"/templates/{t['id']}", {"allow_simultaneous": True})
    tag = uid()
    dmz = api.post("/zones", {"name": f"dmz-{tag}"})
    inv_id = setup["inv"]["id"]
    sync_from_source(api, client, worker, p["id"])
    beat(client, worker, f"dz-{tag}", role="all", zone=f"dmz-{tag}")
    api.patch(f"/inventories/{inv_id}", {"zone_id": dmz["id"]})
    jobs = []
    try:
        jobs.append(api.post(f"/templates/{t['id']}/launch", {}))
        _dispatch(client)
        job = api.get(f"/jobs/{jobs[-1]['id']}")
        assert job["assigned_worker"] is None
        assert job["pending_reason"] == "waiting for commit 111111111111 of the project for the zone's workers"

        # The worker that synced the commit is asked for it; the zone's worker isn't.
        wanted = beat(client, worker, "w", role="all")["archives"]
        assert wanted == [{"project_id": p["id"], "revision": C1, "submodules": [], "lfs": False}]
        assert beat(client, worker, f"dz-{tag}", role="all", zone=f"dmz-{tag}")["archives"] == []

        data = b"\x1f\x8b fake tar.gz"
        assert _put(client, worker, p["id"], C1, data, sha="0" * 64).status_code == 422
        assert _put(client, worker, p["id"], C2, data).status_code == 404  # no job has it
        assert _put(client, worker, p["id"], "main", data).status_code == 422
        assert _put(client, worker, p["id"], C1, data).status_code == 204

        r = client.get(f"/api/internal/projects/{p['id']}/archives/{C1}", headers=worker)
        assert r.status_code == 200 and r.content == data
        assert r.headers["x-glodrik-sha256"] == hashlib.sha256(data).hexdigest()
        assert client.get(f"/api/internal/projects/{p['id']}/archives/{C2}", headers=worker).status_code == 404
        assert client.get(f"/api/internal/projects/{p['id']}/archives/{C1}").status_code in (401, 403)

        _dispatch(client)
        assert api.get(f"/jobs/{jobs[-1]['id']}")["assigned_worker"] == f"dz-{tag}"
        assert beat(client, worker, "w", role="all")["archives"] == []

        # Kept while the commit is; an archive of a commit no longer kept goes, and its file with it.
        st = client.app.state
        gone, gone_sha = uuid.uuid4(), "a" * 64
        with st.sessions() as s:
            s.add(m.ProjectArchive(project_id=gone, revision=C2, sha256=gone_sha, size=1))
            s.commit()
            assert gone_sha in project_archives.prune(s, 90)
            s.commit()
            assert s.get(m.ProjectArchive, (gone, C2)) is None
            assert s.get(m.ProjectArchive, (uuid.UUID(p["id"]), C1)) is not None
    finally:
        _cancel(client, jobs)
        api.patch(f"/inventories/{inv_id}", {"zone_id": None})


def test_one_worker_needs_no_archive(api, client, worker, setup, git_project):  # noqa: F811
    p, t = git_project["project"], git_project["template"]
    sync_from_source(api, client, worker, p["id"])
    job = api.post(f"/templates/{t['id']}/launch", {})
    try:
        assert job["assigned_worker"] == "w"
        assert beat(client, worker, "w", role="all")["archives"] == []
    finally:
        _cancel(client, [job])


def test_any_worker_of_the_main_zone_runs_the_jobs(  # noqa: F811
    api,
    client,
    worker,
    setup,
    git_project,
    monkeypatch,
):
    """With a second worker, the one that synced the project sends the commit right away; then the least busy one
    gets the project's jobs, and the second one also when the first is down."""
    # A heartbeat asks for a random few: with other tests' projects, this one's may not be among them.
    monkeypatch.setattr(project_archives, "WANTED_PER_BEAT", 100_000)
    p, t = git_project["project"], git_project["template"]
    api.patch(f"/templates/{t['id']}", {"allow_simultaneous": True})
    tag = uid()
    second = f"second-{tag}"
    sync_from_source(api, client, worker, p["id"], project_content_revision=C2)
    w_id = next(x["id"] for x in api.get("/workers") if x["name"] == "w")
    item = {"project_id": p["id"], "revision": C2, "submodules": [], "lfs": False}

    with client.app.state.sessions() as s:  # other tests' jobs, which would keep it busy
        for job in s.scalars(select(m.Job).where(m.Job.status.in_(("pending", "running")))):
            job.status = "canceled"
        s.commit()

    def asked(name, **extra):
        return [a for a in beat(client, worker, name, **extra)["archives"] if a["project_id"] == p["id"]]

    jobs = []
    try:
        # A worker in a zone, and one that copies this one's clones, need none.
        beat(client, worker, f"dz-{tag}", role="all", zone=f"dmz-{tag}")
        beat(client, worker, f"copier-{tag}", role="playbooks")
        assert asked("w", role="all", source="ssh://glodrik@sync/") == []
        for x in api.get("/workers"):
            if x["name"] == f"copier-{tag}":
                api.delete(f"/workers/{x['id']}")
        assert asked("w", role="all") == []

        beat(client, worker, second, role="all")
        assert asked("w", role="all") == [item]
        assert asked(second, role="all") == []  # it didn't sync it
        jobs.append(api.post(f"/templates/{t['id']}/launch", {}))
        jobs.append(api.post(f"/templates/{t['id']}/launch", {}))
        assert [j["assigned_worker"] for j in jobs] == ["w", "w"]  # only it has the commit yet
        _cancel(client, jobs)

        assert _put(client, worker, p["id"], C2, b"fake tar.gz").status_code == 204
        assert asked("w", role="all") == []
        jobs = [api.post(f"/templates/{t['id']}/launch", {}) for _ in range(2)]
        assert [j["assigned_worker"] for j in jobs] == ["w", second]  # idle both: first the one with the clone
        _cancel(client, jobs)

        api.patch(f"/workers/{w_id}", {"enabled": False})
        jobs = [api.post(f"/templates/{t['id']}/launch", {})]
        assert jobs[0]["assigned_worker"] == second
    finally:
        api.patch(f"/workers/{w_id}", {"enabled": True})
        _cancel(client, jobs)
