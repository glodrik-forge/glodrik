# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Project archives: jobs in zones wait for their commit's archive, the syncing worker is asked for it, workers in
zones download it, and the retention removes archives of commits no longer kept."""

from __future__ import annotations

import hashlib
import uuid

import pytest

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


def test_main_zone_jobs_need_no_archive(api, client, worker, setup, git_project):  # noqa: F811
    p, t = git_project["project"], git_project["template"]
    sync_from_source(api, client, worker, p["id"])
    job = api.post(f"/templates/{t['id']}/launch", {})
    try:
        assert job["assigned_worker"] == "w"
        assert beat(client, worker, "w", role="all")["archives"] == []
    finally:
        _cancel(client, [job])
