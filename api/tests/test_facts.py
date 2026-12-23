# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The fact cache: jobs get the hosts' stored facts and store what they gathered; the host page shows them and what
changed (facts.py)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import update

from glodrik_api import facts
from glodrik_api import models as m
from test_access import world  # noqa: F401 - fixture
from test_resources import api  # noqa: F401 - fixture

GATHERED = {
    "ansible_distribution": "Fedora",
    "ansible_distribution_version": "43",
    "ansible_date_time": {"epoch": "1"},
    "ansible_mounts": [{"mount": "/", "size_available": 10}],
}


def _finish(client, worker, job, reported):
    r = client.post(
        f"/api/internal/jobs/{job['id']}/finish",
        headers=worker,
        json={"status": "successful", "rc": 0, "facts": reported},
    )
    assert r.status_code == 200, r.text
    return r.json()


def _spec(client, worker, job):
    return client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()


def test_facts_between_jobs(world, api, client, worker):
    t, inv = world["t_top"], world["linux_inv"]
    host = api.get(f"/inventories/{inv}/hosts")[0]
    facts_url = f"/inventories/{inv}/hosts/{host['id']}/facts"
    assert api.get(f"/templates/{t}")["fact_cache"] is True
    assert api.get(facts_url) == {
        "facts": None,
        "gathered_at": None,
        "job_id": None,
        "job_number": None,
        "expired": False,
        "max_age_hours": 4.0,
    }

    # The first job gets none and stores what it gathered; a host added at run time is left out.
    job = api.post(f"/templates/{t}/launch", {})
    assert job["fact_cache"] is True
    assert _spec(client, worker, job)["fact_cache"] == {"timeout": 14400, "facts": {}}
    _finish(client, worker, job, {"linux1": GATHERED, "added": {"x": 1}})
    got = api.get(facts_url)
    assert (got["facts"], got["job_id"], got["job_number"], got["expired"]) == (
        GATHERED,
        job["id"],
        job["number"],
        False,
    )

    # The next one gets them; what it changed is listed, without the facts that change on every run.
    job2 = api.post(f"/templates/{t}/launch", {})
    cached = _spec(client, worker, job2)["fact_cache"]["facts"]
    assert cached["linux1"]["facts"] == GATHERED
    newer = {
        **GATHERED,
        "ansible_distribution_version": "44",
        "ansible_date_time": {"epoch": "2"},
        "ansible_mounts": [{"mount": "/", "size_available": 5}],
        "mine": True,
    }
    _finish(client, worker, job2, {"linux1": newer})
    changes = api.get(f"/inventories/{inv}/hosts/{host['id']}/fact-changes")
    assert [(c["job_id"], c["job_number"]) for c in changes] == [(job2["id"], job2["number"])]
    assert changes[0]["changes"] == [
        {"path": "ansible_distribution_version", "before": "43", "after": "44", "more": None},
        {"path": "mine", "before": None, "after": True, "more": None},
    ]

    # Only facts that change on every run: newer facts, no change.
    job3 = api.post(f"/templates/{t}/launch", {})
    _finish(client, worker, job3, {"linux1": {**newer, "ansible_date_time": {"epoch": "3"}}})
    assert len(api.get(f"/inventories/{inv}/hosts/{host['id']}/fact-changes")) == 1
    assert api.get(facts_url)["job_id"] == job3["id"]

    # Older than the settings' hours: still shown, but jobs don't get them.
    with client.app.state.sessions() as session:
        old = datetime.now(UTC) - timedelta(hours=5)
        session.execute(update(m.HostFacts).where(m.HostFacts.host_id == host["id"]).values(gathered_at=old))
        session.commit()
    assert api.get(facts_url)["expired"] is True
    job4 = api.post(f"/templates/{t}/launch", {})
    assert _spec(client, worker, job4)["fact_cache"]["facts"] == {}

    # Without the cache the job neither gets nor stores facts.
    api.patch(f"/templates/{t}", {"fact_cache": False})
    api.patch(f"/templates/{t}", {"fact_cache": None}, expect=422)
    job5 = api.post(f"/templates/{t}/launch", {})
    assert job5["fact_cache"] is False and "fact_cache" not in _spec(client, worker, job5)
    _finish(client, worker, job5, {"linux1": {"other": 1}})
    assert api.get(facts_url)["facts"] == {**newer, "ansible_date_time": {"epoch": "3"}}

    # Clearing them needs edit on the inventory; what changed stays.
    assert world["as"]["ro"]("DELETE", facts_url)[0] == 403
    assert world["as"]["ro"].get(facts_url)["facts"]
    assert world["as"]["rw"]("DELETE", facts_url)[0] == 204
    assert api.get(facts_url)["facts"] is None
    assert len(api.get(f"/inventories/{inv}/hosts/{host['id']}/fact-changes")) == 1
    entries = api.get(f"/audit?object_id={host['id']}")["items"]
    assert "host.facts_cleared" in [e["action"] for e in entries]


def test_large_facts_not_stored(world, api, client, worker, monkeypatch):
    monkeypatch.setattr(facts, "MAX_BYTES", 2048)
    t, inv = world["t_top"], world["linux_inv"]
    job = _finish(client, worker, api.post(f"/templates/{t}/launch", {}), {"linux1": {"x": "y" * 3000}})
    assert job["warnings"] == ["facts larger than 2 KiB weren't stored: linux1"]
    host = api.get(f"/inventories/{inv}/hosts")[0]
    assert api.get(f"/inventories/{inv}/hosts/{host['id']}/facts")["facts"] is None


def test_changes_kept_per_host(world, api, client, worker, monkeypatch):
    monkeypatch.setattr(facts, "KEEP_CHANGES", 2)
    t, inv = world["t_top"], world["linux_inv"]
    for version in range(4):
        _finish(client, worker, api.post(f"/templates/{t}/launch", {}), {"linux1": {"v": version}})
    host = api.get(f"/inventories/{inv}/hosts")[0]
    changes = api.get(f"/inventories/{inv}/hosts/{host['id']}/fact-changes")
    assert [c["changes"][0]["after"] for c in changes] == [3, 2]


def test_diff():
    before = {
        "a": {"b": 1, "c": [1, 2]},
        "gone": 1,
        "ansible_uptime_seconds": 5,
        "ansible_env": {"SSH_CLIENT": "x 1", "HOME": "/root"},
        "ansible_virtualization_tech_guest": ["kvm", "container"],
        "ansible_lvm": {"vgs": {"vg0": {"free_g": "1", "num_lvs": "2"}}},
    }
    after = {
        "a": {"b": 2, "c": [1, 3]},
        "new": "x" * 400,
        "ansible_uptime_seconds": 9,
        "ansible_env": {"SSH_CLIENT": "x 2", "HOME": "/home"},
        "ansible_virtualization_tech_guest": ["container", "kvm"],
        "ansible_lvm": {"vgs": {"vg0": {"free_g": "0", "num_lvs": "2"}}},
    }
    assert facts.diff(before, after) == [
        {"path": "a.b", "before": 1, "after": 2},
        {"path": "a.c", "before": [1, 2], "after": [1, 3]},
        {"path": "gone", "before": 1, "after": None},
        {"path": "new", "before": None, "after": '"' + "x" * 298 + "…"},
    ]
    many = facts.diff({}, {str(i): i for i in range(facts.MAX_CHANGES + 5)})
    assert len(many) == facts.MAX_CHANGES + 1 and many[-1] == {"path": "…", "more": 5}
