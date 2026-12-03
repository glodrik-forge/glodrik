# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Event filters, job summaries, host history, retention and the stats views."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import pytest
from sqlalchemy import select, text, update

from glodrik_api import models as m
from glodrik_api import summaries
from test_jobs import send_events, wait_for
from test_resources import api, setup  # noqa: F401 - fixtures

LINES = {"u1": 4, "u2": 8, "u3": 12}  # where each task is in the playbook


def summarize_all(sessions) -> None:
    """As the maintenance thread does: batches until none is left (other tests' jobs may come first)."""
    while summaries.summarize_pending(sessions):
        pass


def ev(counter, name, host=None, task=None, uuid=None, action=None, at=0.0, took=0.0, **data):
    start = datetime(2026, 11, 7, 10, 0, tzinfo=UTC) + timedelta(seconds=at)
    event_data = {
        "host": host,
        "task": task,
        "task_uuid": uuid,
        "resolved_action": action,
        "task_path": f"/runner/project/site.yml:{LINES.get(uuid, 1)}",
        "play": "Web",
        **data,
    }
    if name.startswith("runner_on_"):
        event_data |= {
            "start": start.isoformat(),
            "end": (start + timedelta(seconds=took)).isoformat(),
            "duration": took,
        }
    return {"counter": counter, "event": name, "stdout": f"{name} {host or ''}", "event_data": event_data}


CMD, SVC = "ansible.builtin.command", "ansible.builtin.service"
EVENTS = [
    ev(1, "playbook_on_start"),
    ev(2, "playbook_on_play_start"),
    ev(3, "playbook_on_task_start", task="Install", uuid="u1"),
    ev(4, "runner_on_ok", "web1", "Install", "u1", CMD, at=0, took=2.0, res={"changed": True}),
    ev(5, "runner_on_ok", "web2", "Install", "u1", CMD, at=0, took=3.0, res={"changed": False}),
    ev(6, "playbook_on_task_start", task="Restart", uuid="u2"),
    ev(7, "runner_on_failed", "web2", "Restart", "u2", SVC, at=3, took=1.0, ignore_errors=False, res={}),
    ev(8, "runner_on_skipped", "web1", "Restart", "u2", SVC, at=3, took=0.0),
    ev(9, "playbook_on_task_start", task="Only web1", uuid="u3"),
    ev(10, "runner_on_ok", "web1", "Only web1", "u3", CMD, at=4, took=0.5, res={"changed": False}),
    {
        "counter": 11,
        "event": "playbook_on_stats",
        "stdout": "PLAY RECAP",
        "event_data": {
            "ok": {"web1": 2, "web2": 1},
            "changed": {"web1": 1},
            "failures": {"web2": 1},
            "skipped": {"web1": 1},
            "dark": {},
            "ignored": {},
            "rescued": {"web2": 1},
            "processed": {"web1": 1, "web2": 1},
        },
    },
]


def test_result_status():
    rs = summaries.result_status
    assert rs("runner_on_ok", {"res": {"changed": True}}) == "changed"
    assert rs("runner_on_ok", {"res": {"changed": "yes"}}) == "ok"  # only a real true counts
    assert rs("runner_item_on_ok", {"res": {}}) == "ok"
    assert rs("runner_on_failed", {"ignore_errors": True}) == "ignored"
    assert rs("runner_on_failed", {"ignore_errors": None}) == "failed"
    assert rs("runner_on_unreachable", {}) == "unreachable"
    assert rs("runner_on_skipped", {}) == "skipped"
    assert rs("runner_on_start", {}) is None and rs("playbook_on_stats", {}) is None


def test_derive_tolerates_bad_values():
    d = summaries.derive(
        {"event": "runner_on_ok", "event_data": {"start": "nope", "duration": "1", "task_action": "command"}}
    )
    assert d["started"] is None and d["duration"] is None and d["action"] == "command"


@pytest.fixture
def run(api, setup, client, worker, valkey_client, settings):
    """A job with EVENTS stored, still running."""
    job = api.post(f"/templates/{setup['template']['id']}/launch", {})
    client.post(f"/api/internal/jobs/{job['id']}/start", json={"worker": "w"}, headers=worker)
    send_events(valkey_client, settings, job["id"], EVENTS)
    wait_for(lambda: len(api.get(f"/jobs/{job['id']}/events")) == len(EVENTS))
    return job


EVENT_COUNT = len(EVENTS)


def finish(client, worker, job, count=EVENT_COUNT):
    r = client.post(
        f"/api/internal/jobs/{job['id']}/finish",
        headers=worker,
        json={"status": "failed", "rc": 2, "event_count": count},
    )
    assert r.status_code == 200, r.text


def counters(events):
    return [e["counter"] for e in events]


def test_filters(run, api, client, admin):
    j = run["id"]
    assert counters(api.get(f"/jobs/{j}/events?host=web2")) == [1, 2, 3, 5, 6, 7, 11]  # no header for "Only web1"
    assert counters(api.get(f"/jobs/{j}/events?status=failed")) == [1, 2, 6, 7, 11]
    assert counters(api.get(f"/jobs/{j}/events?status=failed&status=skipped")) == [1, 2, 6, 7, 8, 11]
    assert counters(api.get(f"/jobs/{j}/events?task=RESTART")) == [1, 2, 6, 7, 8, 11]
    assert counters(api.get(f"/jobs/{j}/events?host=web1&status=changed")) == [1, 2, 3, 4, 11]
    assert counters(api.get(f"/jobs/{j}/events?host=nobody")) == [1, 2, 11]
    assert counters(api.get(f"/jobs/{j}/events?task=%25")) == [1, 2, 11]  # % is literal
    api.get(f"/jobs/{j}/events?status=bogus", expect=422)
    first = api.get(f"/jobs/{j}/events?host=web2")[3]
    assert (first["status"], first["action"], first["duration"]) == ("ok", CMD, 3.0)


def test_filtered_stream(run, client, admin, worker):
    finish(client, worker, run)
    body = client.get(f"/api/jobs/{run['id']}/events/stream?host=web2", headers=admin).text
    ids = [int(line[4:]) for line in body.splitlines() if line.startswith("id: ")]
    assert ids == [1, 2, 3, 5, 6, 7, 11] and "event: end" in body


def test_live_summaries_while_running(run, api):
    hosts = {h["host"]: h for h in api.get(f"/jobs/{run['id']}/hosts")}
    # The recap wins: it's what the output shows, and the only source for "rescued".
    assert {k: hosts["web1"][k] for k in ("ok", "changed", "failed", "skipped")} == {
        "ok": 2,
        "changed": 1,
        "failed": 0,
        "skipped": 1,
    }
    assert (hosts["web2"]["failed"], hosts["web2"]["rescued"]) == (1, 1)
    assert hosts["web1"]["duration"] == 4.5 and hosts["web2"]["duration"] == 4.0
    tasks = api.get(f"/jobs/{run['id']}/tasks")
    assert [t["task"] for t in tasks] == ["Install", "Restart", "Only web1"]
    install = tasks[0]
    assert (
        install["hosts"],
        install["ok"],
        install["changed"],
        install["duration_total"],
        install["duration_max"],
        install["task_path"],
    ) == (2, 2, 1, 5.0, 3.0, "site.yml:4")


def test_summarized_after_finish(run, api, client, worker, settings):
    sessions = client.app.state.sessions
    summarize_all(sessions)
    assert api.get(f"/jobs/{run['id']}")["summarized_at"] is None  # still running
    live = api.get(f"/jobs/{run['id']}/hosts")
    finish(client, worker, run)
    summarize_all(sessions)
    assert api.get(f"/jobs/{run['id']}")["summarized_at"]
    assert api.get(f"/jobs/{run['id']}/hosts") == live  # stored summaries match the live ones
    with sessions() as s:
        modules = {r.action: r for r in s.scalars(select(m.JobModuleStat).where(m.JobModuleStat.job_id == run["id"]))}
    assert (modules[CMD].count, modules[CMD].ok, modules[CMD].changed, modules[CMD].duration_total) == (3, 3, 1, 5.5)
    assert (modules[SVC].count, modules[SVC].failed, modules[SVC].skipped) == (2, 1, 1)
    assert {h["host"] for h in api.get(f"/jobs/{run['id']}/hosts")} == {"web1", "web2"}


def test_waits_for_missing_events(run, api, client, worker):
    finish(client, worker, run, count=len(EVENTS) + 5)  # the worker sent more than arrived
    summarize_all(client.app.state.sessions)
    assert api.get(f"/jobs/{run['id']}")["summarized_at"] is None
    with client.app.state.sessions() as s:  # ... until they're overdue
        s.execute(
            update(m.Job)
            .where(m.Job.id == run["id"])
            .values(finished_at=datetime.now(UTC) - summaries.LATE_EVENTS - timedelta(seconds=1))
        )
        s.commit()
    summarize_all(client.app.state.sessions)
    assert api.get(f"/jobs/{run['id']}")["summarized_at"]


def test_host_and_group_history(run, api, client, worker, setup):
    inv = setup["inv"]["id"]
    hosts = {h["name"]: h for h in api.get(f"/inventories/{inv}/hosts")}
    api.post(f"/inventories/{inv}/hosts", {"name": "web1", "address": "10.9.0.1"})
    web1 = {h["name"]: h for h in api.get(f"/inventories/{inv}/hosts")}["web1"]
    finish(client, worker, run)
    summarize_all(client.app.state.sessions)
    history = api.get(f"/inventories/{inv}/hosts/{web1['id']}/jobs")
    mine = [h for h in history if h["job"]["id"] == run["id"]]
    assert len(mine) == 1 and (mine[0]["ok"], mine[0]["changed"]) == (2, 1)
    assert mine[0]["job"]["inventory_id"] == inv
    # A period: only the jobs created in it (the host page's charts).
    created = datetime.fromisoformat(mine[0]["job"]["created_at"])

    def period(start, end):
        q = urlencode({"start": start.isoformat(), "end": end.isoformat()})
        return [h["job"]["id"] for h in api.get(f"/inventories/{inv}/hosts/{web1['id']}/jobs?{q}")]

    assert run["id"] in period(created - timedelta(minutes=1), created + timedelta(minutes=1))
    assert run["id"] not in period(created + timedelta(seconds=1), created + timedelta(minutes=1))
    # A group's jobs: its hosts, also through a child group, by their worst result; its history.
    child = api.post(f"/inventories/{inv}/groups", {"name": "web", "hosts": ["web1"]})
    parent = api.post(f"/inventories/{inv}/groups", {"name": "site", "children": ["web"]})
    empty = api.post(f"/inventories/{inv}/groups", {"name": "nobody"})
    for g in (child, parent):
        jobs = [j for j in api.get(f"/inventories/{inv}/groups/{g['id']}/jobs") if j["job"]["id"] == run["id"]]
        assert len(jobs) == 1
        assert {k: jobs[0][k] for k in ("hosts", "failed", "unreachable", "changed", "ok")} == {
            "hosts": 1,
            "failed": 0,
            "unreachable": 0,
            "changed": 1,
            "ok": 0,
        }
    assert api.get(f"/inventories/{inv}/groups/{empty['id']}/jobs") == []
    q = urlencode({"start": (created + timedelta(seconds=1)).isoformat()})
    assert all(j["job"]["id"] != run["id"] for j in api.get(f"/inventories/{inv}/groups/{child['id']}/jobs?{q}"))
    assert api.get(f"/inventories/{inv}/groups/{child['id']}/history")["items"]
    assert all(h["job"]["id"] != run["id"] for h in api.get(f"/inventories/{inv}/hosts/{hosts['target9']['id']}/jobs"))
    other = api.post("/inventories", {"name": f"other-{run['id'][:6]}"})
    api.get(f"/inventories/{other['id']}/hosts/{web1['id']}/jobs", expect=404)


def test_retention(run, api, client, worker):
    sessions = client.app.state.sessions
    finish(client, worker, run)
    with sessions() as s:
        s.execute(update(m.Job).where(m.Job.id == run["id"]).values(finished_at=datetime.now(UTC) - timedelta(days=91)))
        s.commit()
    assert summaries.delete_expired_output(sessions, 0) == 0  # 0 keeps everything
    summarize_all(sessions)
    hosts_before = api.get(f"/jobs/{run['id']}/hosts")
    while summaries.delete_expired_output(sessions, 90):
        pass
    job = api.get(f"/jobs/{run['id']}")
    assert job["output_deleted_at"] and api.get(f"/jobs/{run['id']}/events") == []
    assert api.get(f"/jobs/{run['id']}/hosts") == hosts_before  # summaries stay


def test_retention_waits_for_summaries(run, api, client, worker):
    sessions = client.app.state.sessions
    finish(client, worker, run, count=len(EVENTS) + 5)  # not summarized: events missing
    with sessions() as s:
        s.execute(update(m.Job).where(m.Job.id == run["id"]).values(finished_at=datetime.now(UTC) - timedelta(days=91)))
        s.commit()
    # Without summaries, the output stays: deleting it would lose the job's statistics.
    while summaries.delete_expired_output(sessions, 90):
        pass
    assert api.get(f"/jobs/{run['id']}")["output_deleted_at"] is None
    assert api.get(f"/jobs/{run['id']}/events")


def test_stats_role_reads_only_views(run, client, worker):
    finish(client, worker, run)
    summarize_all(client.app.state.sessions)
    with client.app.state.engine.connect() as c:
        c.execute(text("SET ROLE glodrik_stats"))
        rows = c.execute(
            text("SELECT host, ok FROM stats.job_hosts WHERE job_id = :j ORDER BY host"), {"j": run["id"]}
        ).all()
        assert [tuple(r) for r in rows] == [("web1", 2), ("web2", 1)]
        assert (
            c.execute(text("SELECT count(*) FROM stats.task_results WHERE job_id = :j"), {"j": run["id"]}).scalar() == 5
        )
        cols = {
            r[0]
            for r in c.execute(text("SELECT column_name FROM information_schema.columns WHERE table_schema = 'stats'"))
        }
        assert not cols & {"stdout", "data", "secret", "extra_vars", "error"}
        for table in ("credentials", "job_events", "jobs", "job_host_summaries"):
            with pytest.raises(Exception, match="permission denied"):
                c.execute(text(f"SELECT 1 FROM public.{table} LIMIT 1"))
            c.rollback()
            c.execute(text("SET ROLE glodrik_stats"))
