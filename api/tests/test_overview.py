# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Overview page's figures (GET /overview): a period's playbook jobs and the one before, per day, what runs,
what needs attention, the latest runs, and how syncs stand. Jobs are made in a week long ago, so other tests'
jobs don't count."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import update

from glodrik_api import models as m
from test_resources import api, uid  # noqa: F401 - fixtures

WEEK = datetime(2021, 3, 1, tzinfo=UTC)  # a Monday


@pytest.fixture
def git(api):  # noqa: F811
    """A git project and its template in an organization of their own: what needs attention there is theirs
    alone, whichever tests run in the same session."""
    org = api.post("/organizations", {"name": f"Overview {uid()}"})
    team = {"team_id": api.post("/teams", {"organization_id": org["id"], "name": "Ops"})["id"]}
    inv = api.post("/inventories", {"name": f"inv-{uid()}", **team})
    ee = api.post("/execution-environments", {"name": f"ee-{uid()}", "image": "ee:latest", **team})
    project = api.post(
        "/projects", {"name": f"git-{uid()}", "url": "https://git.example.com/infra.git", "branch": "main", **team}
    )
    template = api.post(
        "/templates",
        {
            "name": f"git-{uid()}",
            "project_id": project["id"],
            "playbook": "site.yml",
            "limit": "all",
            "inventory_id": inv["id"],
            "execution_environment_id": ee["id"],
            **team,
        },
    )
    return {"project": project, "template": template}


def add(client, git, status, at, took=60.0, kind="playbook", failed_task=None, error=None):
    p, t = git["project"], git["template"]
    with client.app.state.sessions() as session:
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
            error=error,
            created_at=at,
            started_at=at if status not in ("pending", "waiting") else None,
            finished_at=at + timedelta(seconds=took) if status not in ("pending", "waiting", "running") else None,
            summarized_at=at if status not in ("pending", "waiting", "running") else None,
        )
        session.add(j)
        session.flush()
        if failed_task:
            session.add(m.JobTaskStat(job_id=j.id, task=failed_task, failed=2, hosts=3, started_at=at))
        session.commit()
        return str(j.id)


def view(api, git, start, end):
    q = f"organization={git['project']['organization_id']}&start={start.isoformat()}&end={end.isoformat()}&tz=Europe/Vienna"  # noqa: E501
    return api.get("/overview?" + q.replace("+", "%2B"))


def test_overview(api, git, client):
    week = (WEEK, WEEK + timedelta(days=7))
    add(client, git, "successful", WEEK - timedelta(days=3), 100)  # the period before
    add(client, git, "successful", WEEK + timedelta(hours=10), 30)
    add(client, git, "successful", WEEK + timedelta(days=1, hours=10), 90)
    add(client, git, "canceled", WEEK + timedelta(days=1, hours=11), 5)
    add(client, git, "successful", WEEK + timedelta(days=2), 60, kind="project_sync")  # not a job run
    bad = add(client, git, "failed", WEEK + timedelta(days=2, hours=9), 300, failed_task="Validate SSH configuration")
    o = view(api, git, *week)
    assert o["current"] | {"median_duration": None, "p95_duration": None} == {
        "completed": 4,
        "successful": 2,
        "failed": 1,
        "error": 0,
        "canceled": 1,
        "median_duration": None,
        "p95_duration": None,
    }
    assert o["current"]["median_duration"] == 60.0 and o["previous"]["completed"] == 1
    assert [(d["day"], d["successful"], d["failed"], d["canceled"]) for d in o["days"]] == [
        ("2021-03-01", 1, 0, 0),
        ("2021-03-02", 1, 0, 1),
        ("2021-03-03", 0, 1, 0),
    ]
    t = git["template"]
    item = next(x for x in o["attention"] if x["kind"] == "template" and x["id"] == t["id"])
    assert item["job_id"] == bad and item["detail"] == "Validate SSH configuration failed on 2 hosts"
    assert item["context"].startswith("Job #")
    # The latest finished runs, whatever the period (other tests' come first here).
    assert o["recent"] and all(
        r["kind"] == "playbook" and r["status"] in ("successful", "failed", "error", "canceled") for r in o["recent"]
    )

    # A later success clears it.
    add(client, git, "successful", WEEK + timedelta(days=3), 40)
    o = view(api, git, *week)
    assert not [x for x in o["attention"] if x["kind"] == "template" and x["id"] == t["id"]]

    # What runs now, with its hosts; a failed project sync; a schedule that didn't start.
    running = add(client, git, "running", datetime.now(UTC))
    with client.app.state.sessions() as session:
        session.execute(update(m.Job).where(m.Job.id == uuid.UUID(running)).values(scope=["web1", "web2"]))
        session.execute(
            update(m.Project)
            .where(m.Project.id == uuid.UUID(git["project"]["id"]))
            .values(sync_status="failed", sync_error="Authentication failed for 'https://git.example/x'\nmore")
        )
        session.commit()
    o = view(api, git, *week)
    active = next(j for j in o["active"] if j["id"] == running)
    assert active["hosts"]["total"] == 2 and o["active_total"] >= 1
    p = next(x for x in o["attention"] if x["kind"] == "project" and x["id"] == git["project"]["id"])
    assert p["detail"] == "Authentication failed for 'https://git.example/x'" and p["can_retry"]
    assert o["projects"]["failed"] >= 1 and set(o["projects"]) == {"synced", "syncing", "failed", "never", "local"}
    assert set(o["sources"]) == {"synced", "syncing", "failed", "never", "static"}
    with client.app.state.sessions() as session:
        session.execute(update(m.Job).where(m.Job.id == uuid.UUID(running)).values(status="canceled"))
        session.execute(
            update(m.Project).where(m.Project.id == uuid.UUID(git["project"]["id"])).values(sync_status="successful")
        )
        session.commit()
    api.get(f"/overview?organization={git['project']['organization_id']}&start=x&end=y", expect=422)
