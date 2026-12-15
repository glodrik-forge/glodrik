# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The job runs list (GET /job-runs): filters, paging, host outcomes, export; job numbers and triggers."""

from __future__ import annotations

import csv
import io
import uuid
from datetime import UTC, datetime, timedelta

from glodrik_api import models as m
from test_projects import git, scm  # noqa: F401 - fixtures
from test_resources import api, setup, uid  # noqa: F401 - fixtures

NOW = datetime.now(UTC)


def add_jobs(client, git) -> dict[str, str]:
    """Four playbook jobs and a sync of the project; their ids by name."""
    p, t = git["project"], git["template"]
    ids = {}
    with client.app.state.sessions() as session:

        def job(
            name,
            status,
            ago,
            took=60.0,
            kind="playbook",
            trigger="manual",
            by="alice",
            hosts=(),
            scope=(),
            summarized=True,
        ):
            at = NOW - ago
            j = m.Job(
                id=uuid.uuid4(),
                kind=kind,
                project_id=p["id"],
                organization_id=p["organization_id"],
                team_id=p["team_id"],
                template_id=t["id"] if kind == "playbook" else None,
                template_name=t["name"] if kind == "playbook" else p["name"],
                inventory_id=t["inventory_id"] if kind == "playbook" else None,
                status=status,
                playbook="site.yml" if kind == "playbook" else None,
                trigger=trigger,
                launched_by=by,
                scope=list(scope),
                created_at=at,
                started_at=at if status != "pending" else None,
                finished_at=at + timedelta(seconds=took) if status not in ("pending", "running") else None,
                summarized_at=at if summarized and status != "running" else None,
            )
            session.add(j)
            session.flush()
            for host, counts in hosts:
                session.add(m.JobHostSummary(job_id=j.id, host=host, **counts))
            ids[name] = str(j.id)

        job(
            "ok",
            "successful",
            timedelta(hours=5),
            30,
            hosts=[("web1", {"ok": 3}), ("web2", {"ok": 3, "changed": 1})],
            scope=("web1", "web2"),
        )
        job(
            "bad",
            "failed",
            timedelta(hours=4),
            300,
            by="bob",
            hosts=[("web1", {"ok": 2, "failed": 1}), ("web2", {"unreachable": 1}), ("web3", {"ok": 1, "changed": 1})],
        )
        job("again", "canceled", timedelta(hours=3), 10, trigger="relaunch")
        job("queued", "pending", timedelta(minutes=5))
        job("push", "successful", timedelta(hours=2), 5, kind="project_sync", trigger="webhook", by="push (gitea)")
        job("old", "successful", timedelta(days=40))
        session.commit()
    return ids


def runs(api, p, **params):
    q = [("project", p["id"])] + [(k, x) for k, v in params.items() for x in (v if isinstance(v, list) else [v])]
    return api.get("/job-runs?" + "&".join(f"{k}={str(v).replace('+', '%2B')}" for k, v in q))


def test_job_runs(api, git, client):
    ids = add_jobs(client, git)
    p = git["project"]
    start = (NOW - timedelta(days=30)).isoformat()
    r = runs(api, p, start=start)
    assert r["total"] == 5
    assert [j["id"] for j in r["items"]] == [ids[k] for k in ("queued", "push", "again", "bad", "ok")]  # newest first
    assert r["statuses"] == {"successful": 2, "failed": 1, "error": 0, "canceled": 1, "running": 0, "queued": 1}
    assert [t["id"] for t in r["templates"]] == [git["template"]["id"]]
    assert [i["id"] for i in r["inventories"]] == [git["template"]["inventory_id"]]
    by = {j["id"]: j for j in r["items"]}
    assert by[ids["ok"]]["hosts"] == {"total": 2, "processed": 2, "ok": 1, "changed": 1, "failed": 0, "unreachable": 0}
    assert by[ids["bad"]]["hosts"] == {"total": 3, "processed": 3, "ok": 0, "changed": 1, "failed": 1, "unreachable": 1}
    assert by[ids["queued"]]["hosts"] is None and by[ids["push"]]["hosts"] is None
    assert by[ids["ok"]]["inventory_name"] and by[ids["push"]]["inventory_name"] is None
    assert by[ids["push"]]["trigger"] == "webhook" and by[ids["again"]]["trigger"] == "relaunch"
    numbers = [j["number"] for j in r["items"]]
    assert len(set(numbers)) == 5

    # Filters, search, sorting and paging.
    assert runs(api, p, start=start, status="failed")["total"] == 1
    assert runs(api, p, start=start, status="error")["total"] == 0  # a job that couldn't run isn't a failed one
    assert runs(api, p, start=start, status="failed")["statuses"]["successful"] == 2  # ignores the status filter
    assert runs(api, p, start=start, status=["queued", "canceled"])["total"] == 2
    assert [j["id"] for j in runs(api, p, start=start, template="sync")["items"]] == [ids["push"]]
    assert runs(api, p, start=start, template="playbook")["total"] == 4
    assert runs(api, p, start=start, template=["playbook", "sync"])["total"] == 5
    assert runs(api, p, start=start, template=git["template"]["id"])["total"] == 4
    assert runs(api, p, start=start, inventory=git["template"]["inventory_id"])["total"] == 4
    assert runs(api, p, start=start, trigger="webhook")["total"] == 1
    assert [j["id"] for j in runs(api, p, start=start, q="bob")["items"]] == [ids["bad"]]
    assert runs(api, p, start=start, q=f"%23{by[ids['bad']]['number']}")["items"][0]["id"] == ids["bad"]
    assert runs(api, p, start=start, q="100%25")["total"] == 0  # LIKE wildcards are literal
    assert runs(api, p)["total"] == 6  # no period: all of them
    assert runs(api, p, start=start, sort="duration")["items"][0]["id"] == ids["bad"]
    assert runs(api, p, start=start, dir="asc")["items"][0]["id"] == ids["ok"]
    statuses = [j["status"] for j in runs(api, p, start=start, sort="status", dir="asc")["items"]]
    order = ["successful", "failed", "error", "canceled", "running", "pending", "waiting"]
    assert len(set(statuses)) > 1 and statuses == sorted(statuses, key=order.index)  # in the filter's order
    api.get(f"/job-runs?project={p['id']}&sort=newest", expect=422)
    page = runs(api, p, start=start, limit=2, offset=2)
    assert page["total"] == 5 and [j["id"] for j in page["items"]] == [ids["again"], ids["bad"]]
    runs_bad = api.get(f"/job-runs?project={p['id']}&status=lost", expect=422)
    assert "status" in runs_bad["detail"]
    api.get(f"/job-runs?project={p['id']}&template=nope", expect=422)


def test_job_runs_export(api, git, client, admin):
    ids = add_jobs(client, git)
    p = git["project"]
    r = client.get(f"/api/job-runs/export?project={p['id']}&id={ids['bad']}&id={ids['push']}", headers=admin)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert [row["id"] for row in rows] == [ids["push"], ids["bad"]]
    assert rows[1]["hosts_failed"] == "1" and rows[1]["duration_seconds"] == "300.0" and rows[1]["launched_by"] == "bob"
    assert rows[0]["trigger"] == "webhook" and rows[0]["hosts"] == ""


def test_running_job_reports_its_scope_and_step(api, git, client, worker):
    p, t = git["project"], git["template"]
    with client.app.state.sessions() as session:
        j = m.Job(
            id=uuid.uuid4(),
            project_id=p["id"],
            organization_id=p["organization_id"],
            team_id=p["team_id"],
            template_id=t["id"],
            template_name=t["name"],
            status="running",
            started_at=NOW,
        )
        session.add(j)
        session.commit()
        job_id = str(j.id)
    r = client.put(f"/api/internal/jobs/{job_id}/scope", json={"hosts": ["a", "b", "c"]}, headers=worker)
    assert r.status_code == 204, r.text
    item = runs(api, p, id=job_id)["items"][0]
    assert item["hosts"] == {"total": 3, "processed": 0, "ok": 0, "changed": 0, "failed": 0, "unreachable": 0}
    r = client.put(f"/api/internal/jobs/{uuid.uuid4()}/scope", json={"hosts": []}, headers=worker)
    assert r.status_code == 404

    step = {"step": "Pulling the image registry.example.com/ee:1"}
    assert client.put(f"/api/internal/jobs/{job_id}/step", json=step, headers=worker).status_code == 204
    job = api.get(f"/jobs/{job_id}")
    assert job["step"] == step["step"] and job["step_started_at"]
    r = client.post(f"/api/internal/jobs/{job_id}/finish", json={"status": "successful", "rc": 0}, headers=worker)
    assert r.status_code == 200, r.text
    assert (r.json()["step"], r.json()["step_started_at"]) == (None, None)
    assert client.put(f"/api/internal/jobs/{job_id}/step", json=step, headers=worker).status_code == 409


def test_job_runs_by_place(api, git, client):
    """A job is where its template is now; syncs are at their team's top level."""
    ids = add_jobs(client, git)
    p, t = git["project"], git["template"]
    top = api.post("/folders", {"name": f"jobs-{uid()}", "team_id": p["team_id"]})
    sub = api.post("/folders", {"name": "nightly", "parent_id": top["id"]})
    api.patch(f"/templates/{t['id']}", {"folder_id": sub["id"], "team_id": p["team_id"]})
    playbooks = {ids[k] for k in ("ok", "bad", "again", "queued", "old")}
    found = lambda **kw: {j["id"] for j in runs(api, p, limit=100, **kw)["items"]}  # noqa: E731

    assert found(team=p["team_id"]) == playbooks | {ids["push"]}
    assert found(team=p["team_id"], folder="top", recursive="false") == {ids["push"]}
    assert found(folder="top", recursive="false") == {ids["push"]}  # every team's top level
    assert found(folder=top["id"]) == playbooks
    assert found(folder=top["id"], recursive="false") == set()
    assert found(folder=sub["id"], status="failed") == {ids["bad"]}
    assert runs(api, p, folder=sub["id"], status="failed")["statuses"]["successful"] == 2  # the place's, unfiltered
    api.get(f"/job-runs?project={p['id']}&folder=nope", expect=422)
    api.get(f"/job-runs?project={p['id']}&folder={uuid.uuid4()}", expect=404)

    # The tree's counts: by team and folder, whatever place is asked for.
    places = api.get(f"/job-runs/places?project={p['id']}&folder={top['id']}")
    assert {(x["folder_id"], x["count"]) for x in places} == {(sub["id"], 5), (None, 1)}
    assert {x["team_id"] for x in places} == {p["team_id"]}

    # The charts: per day, with durations of the finished ones.
    start, end = (NOW - timedelta(days=1)).isoformat(), (NOW + timedelta(minutes=1)).isoformat()
    days = api.get(
        f"/job-runs/activity?project={p['id']}&folder={sub['id']}&start={start.replace('+', '%2B')}"
        f"&end={end.replace('+', '%2B')}"
    )
    assert sum(d["runs"] for d in days) == 4 and sum(d["failed"] for d in days) == 1
    assert any(d["median_duration"] for d in days)
