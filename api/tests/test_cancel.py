# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Cancelling jobs: waiting and pending jobs at once,
running ones through their worker, a sync with the jobs waiting for it."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from conftest import sign_in
from test_projects import git, scm  # noqa: F401 - fixtures
from test_resources import api, setup, uid  # noqa: F401 - fixtures


def start(client, worker, job_id, expect=200):
    r = client.post(f"/api/internal/jobs/{job_id}/start", json={"worker": "w"}, headers=worker)
    assert r.status_code == expect, r.text


def test_cancel_pending_and_running(api, client, worker, setup, settings, valkey_client):
    from glodrik_api.queue import Keys

    keys = Keys(settings.valkey_prefix)
    t = setup["template"]
    pending = api.post(f"/templates/{t['id']}/launch", {})
    done = api.post(f"/jobs/{pending['id']}/cancel", {}, expect=200)
    assert (done["status"], done["canceled_by"]) == ("canceled", "admin")
    assert done["finished_at"] and done["error"] is None
    start(client, worker, pending["id"], expect=409)  # it was on the worker's queue already
    api.post(f"/jobs/{pending['id']}/cancel", {}, expect=409)  # finished

    running = api.post(f"/templates/{t['id']}/launch", {})
    start(client, worker, running["id"])
    asked = api.post(f"/jobs/{running['id']}/cancel", {}, expect=200)
    assert (asked["status"], asked["canceled_by"]) == ("running", "admin") and asked["cancel_requested_at"]
    assert valkey_client.get(keys.cancel(running["id"])) == b"1"  # the worker's signal
    api.post(f"/jobs/{running['id']}/cancel", {}, expect=200)  # again: nothing changes
    r = client.post(
        f"/api/internal/jobs/{running['id']}/finish",
        headers=worker,
        json={"status": "canceled", "rc": 1, "event_count": 3},
    )
    assert r.status_code == 200, r.text
    job = api.get(f"/jobs/{running['id']}")
    assert (job["status"], job["canceled_by"], job["rc"]) == ("canceled", "admin", 1)


def test_cancel_needs_run(api, client, setup):
    job = api.post(f"/templates/{setup['template']['id']}/launch", {})
    n = uuid.uuid4().hex[:6]
    api.post("/users", {"username": f"viewer-{n}", "password": "correct horse battery"})
    viewer = sign_in(client, f"viewer-{n}", "correct horse battery")
    assert client.post(f"/api/jobs/{job['id']}/cancel", headers=viewer).status_code in (403, 404)
    api.post(f"/jobs/{job['id']}/cancel", {}, expect=200)


def test_cancelled_sync_cancels_waiting_jobs(api, client, worker, git):
    t, p = git["template"], git["project"]
    api.patch(f"/projects/{p['id']}", {"update_on_launch": True})
    job = api.post(f"/templates/{t['id']}/launch", {})
    assert job["status"] == "waiting"
    sync = api.post(f"/jobs/{job['sync_job_id']}/cancel", {}, expect=200)
    assert sync["status"] == "canceled"
    waiting = api.get(f"/jobs/{job['id']}")
    assert (waiting["status"], waiting["canceled_by"]) == ("canceled", "admin")
    assert api.get(f"/projects/{p['id']}")["sync_status"] == "canceled"
    # A waiting job alone: its sync goes on.
    job2 = api.post(f"/templates/{t['id']}/launch", {})
    api.post(f"/jobs/{job2['id']}/cancel", {}, expect=200)
    assert api.get(f"/jobs/{job2['sync_job_id']}")["status"] == "pending"
    api.post(f"/jobs/{job2['sync_job_id']}/cancel", {}, expect=200)


def test_unconfirmed_cancel_is_reaped(api, client, worker, setup, settings, valkey_client):
    from glodrik_api import lifecycle
    from glodrik_api.queue import Keys

    job = api.post(f"/templates/{setup['template']['id']}/launch", {})
    start(client, worker, job["id"])
    api.post(f"/jobs/{job['id']}/cancel", {}, expect=200)
    sessions, keys, now = client.app.state.sessions, Keys(settings.valkey_prefix), datetime.now(UTC)
    lifecycle.reap(sessions, valkey_client, keys, now=now)
    assert api.get(f"/jobs/{job['id']}")["status"] == "running"
    lifecycle.reap(sessions, valkey_client, keys, now=now + timedelta(seconds=90))
    got = api.get(f"/jobs/{job['id']}")
    assert got["status"] == "canceled" and "didn't confirm the cancel" in got["error"]
    # The worker reporting afterwards is refused.
    r = client.post(f"/api/internal/jobs/{job['id']}/finish", headers=worker, json={"status": "canceled"})
    assert r.status_code == 409


def test_a_restarted_worker_ends_its_running_jobs(api, client, worker, setup):
    """Killed with its worker, a job would run forever: the restarted worker asks for it again. Asking twice without
    a restart (a queue entry delivered twice) or from another worker changes nothing."""
    job = api.post(f"/templates/{setup['template']['id']}/launch", {})
    start(client, worker, job["id"])
    start(client, worker, job["id"], expect=409)
    ask = {"worker": "other", "restarted": True}
    assert client.post(f"/api/internal/jobs/{job['id']}/start", json=ask, headers=worker).status_code == 409
    assert api.get(f"/jobs/{job['id']}")["status"] == "running"
    ask["worker"] = "w"
    assert client.post(f"/api/internal/jobs/{job['id']}/start", json=ask, headers=worker).status_code == 409
    ended = api.get(f"/jobs/{job['id']}")
    assert (ended["status"], ended["error"]) == ("error", "the worker w was stopped while the job ran")
    assert ended["finished_at"]

    waiting = api.post(f"/templates/{setup['template']['id']}/launch", {})  # one that waited for a slot just runs
    assert client.post(f"/api/internal/jobs/{waiting['id']}/start", json=ask, headers=worker).status_code == 200
