# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The project statistics tab's figures and charts (GET /projects/{id}/stats)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from glodrik_api import models as m
from test_projects import git, scm  # noqa: F401 - fixtures
from test_resources import api, setup, uid  # noqa: F401 - fixtures

END = datetime(2026, 11, 8, 12, 0, tzinfo=UTC)
START = END - timedelta(days=30)


def add_jobs(client, git):
    p, t = git["project"], git["template"]
    org = p["organization_id"]
    with client.app.state.sessions() as session:

        def job(
            status, at, took=60.0, kind="playbook", branch="main", ee="ee:latest", error=None, hosts=(), revision=None
        ):
            j = m.Job(
                id=uuid.uuid4(),
                kind=kind,
                project_id=p["id"],
                organization_id=org,
                team_id=p["team_id"],
                template_id=t["id"] if kind == "playbook" else None,
                template_name=t["name"],
                inventory_id=t["inventory_id"] if kind == "playbook" else None,
                status=status,
                project_branch=branch,
                playbook="site.yml" if kind == "playbook" else None,
                ee_image=ee if kind == "playbook" else None,
                error=error,
                project_revision=revision,
                created_at=at,
                started_at=at,
                finished_at=at + timedelta(seconds=took),
            )
            session.add(j)
            session.flush()
            for h in hosts:
                session.add(m.JobHostSummary(job_id=j.id, host=h))

        # This period: 3 successful, 1 failed, 1 canceled; 2 hosts; one on another branch and EE.
        job("successful", END - timedelta(days=1), 30, hosts=("web1", "web2"))
        job("successful", END - timedelta(days=1, hours=2), 50, hosts=("web1",))
        job("successful", END - timedelta(days=3), 70, branch="feature", ee="ee:next")
        job("failed", END - timedelta(days=5), 90)
        job("canceled", END - timedelta(days=6), 10)
        # The period before: 2 runs, both successful.
        job("successful", START - timedelta(days=2), 100)
        job("successful", START - timedelta(days=3), 100)
        # Syncs: two successful, then one failed. The first fetched what a sync before the period had; the
        # second a new commit.
        job("successful", START - timedelta(days=1), 5, kind="project_sync", revision="aaa")
        job("successful", END - timedelta(days=4), 5, kind="project_sync", revision="aaa")
        job("successful", END - timedelta(days=3), 7, kind="project_sync", revision="bbb")
        job("failed", END - timedelta(days=2), 9, kind="project_sync", error="Authentication failed")
        session.commit()


def get(api, p, **params):
    q = "&".join(
        f"{k}={v}"
        for k, v in {
            "start": START.isoformat().replace("+", "%2B"),
            "end": END.isoformat().replace("+", "%2B"),
            **params,
        }.items()
    )
    return api.get(f"/projects/{p['id']}/stats?{q}")


def test_project_stats(api, git, client):
    add_jobs(client, git)
    p = git["project"]
    st = get(api, p)
    assert st["runs"] == {"current": 5, "previous": 2}
    assert st["successful_percent"]["current"] == 75.0 and st["successful_percent"]["previous"] == 100.0
    assert st["median_duration"]["current"] == 50.0  # 10, 30, 50, 70, 90
    assert st["hosts"] == {"current": 2, "previous": 0}
    assert sum(d["runs"] for d in st["days"]) == 5
    assert sum(d["successful"] for d in st["days"]) == 3
    assert sum(d["failed"] for d in st["days"]) == sum(d["canceled"] for d in st["days"]) == 1
    yesterday = next(d for d in st["days"] if d["day"] == "2026-11-07")
    assert (yesterday["runs"], yesterday["median_duration"], yesterday["p95_duration"]) == (2, 40.0, 49.0)
    assert st["playbooks"] == [{"playbook": "site.yml", "runs": 5, "failed": 1}]
    assert [(h["template_id"], h["failed"]) for h in st["hotspots"]] == [(git["template"]["id"], 1)]
    assert [(c["revision"], c["branch"]) for c in st["commits"]] == [("bbb", "main")]
    assert len(st["heatmap"]) == 7 and sum(map(sum, st["heatmap"])) == 5
    # Saturday 7 Nov, 12:00 UTC is 13:00 in Vienna.
    vienna = get(api, p, tz="Europe/Vienna")["heatmap"]
    assert st["heatmap"][5][12] == 1 and vienna[5][13] == 1 and vienna[5][12] == 0
    sy = st["syncs"]
    assert (sy["count"], round(sy["successful_percent"], 1), sy["last_failure"]) == (3, 66.7, "Authentication failed")
    assert [t["status"] for t in sy["recent"]] == ["successful", "successful", "failed"]  # oldest first
    f = st["filters"]
    assert f["branches"] == ["feature", "main"] and f["ee_images"] == ["ee:latest", "ee:next"]
    assert [t["id"] for t in f["templates"]] == [git["template"]["id"]]
    # Filters narrow the figures.
    assert get(api, p, branch="feature")["runs"]["current"] == 1
    assert get(api, p, ee="ee:latest")["runs"]["current"] == 4
    assert get(api, p, template=str(uuid.uuid4()))["runs"]["current"] == 0


def test_template_stats(api, git, client):
    add_jobs(client, git)
    p, t = git["project"], git["template"]
    # Another template's job in the same project counts for the project only.
    other = api.post(
        "/templates",
        {
            "name": f"other-{uid()}",
            "project_id": p["id"],
            "playbook": "site.yml",
            "limit": "all",
            "inventory_id": t["inventory_id"],
            "execution_environment_id": t["execution_environment_id"],
        },
    )
    with client.app.state.sessions() as session:
        at = END - timedelta(days=2)
        session.add(
            m.Job(
                id=uuid.uuid4(),
                kind="playbook",
                project_id=p["id"],
                organization_id=p["organization_id"],
                team_id=p["team_id"],
                template_id=other["id"],
                template_name=other["name"],
                status="successful",
                playbook="site.yml",
                created_at=at,
                started_at=at,
                finished_at=at + timedelta(seconds=5),
            )
        )
        session.commit()
    q = f"start={START.isoformat().replace('+', '%2B')}&end={END.isoformat().replace('+', '%2B')}"
    st = api.get(f"/templates/{t['id']}/stats?{q}")
    assert st["runs"] == {"current": 5, "previous": 2}
    assert [x["id"] for x in st["filters"]["templates"]] == [t["id"]]
    assert [c["revision"] for c in st["commits"]] == ["bbb"] and st["syncs"]["count"] == 3
    assert get(api, p)["runs"]["current"] == 6
    assert api.get(f"/templates/{t['id']}/stats?{q}&branch=feature")["runs"]["current"] == 1
    # A filter given several times: any of them.
    assert api.get(f"/templates/{t['id']}/stats?{q}&branch=feature&branch=main")["runs"]["current"] == 5
    assert api.get(f"/projects/{p['id']}/stats?{q}&template={t['id']}&template={other['id']}")["runs"]["current"] == 6
    assert api.get(f"/projects/{p['id']}/stats?{q}&template={other['id']}")["runs"]["current"] == 1
    # With its syncs, as its Jobs tab shows them: they count, but aren't a playbook.
    with_syncs = api.get(f"/projects/{p['id']}/stats?{q}&syncs=true")
    assert with_syncs["runs"]["current"] == 6 + with_syncs["syncs"]["count"]
    assert sum(x["runs"] for x in with_syncs["playbooks"]) == 6
    api.get(f"/templates/{uuid.uuid4()}/stats?{q}", expect=404)


def test_project_stats_checks_the_period(api, git):
    p = git["project"]
    api.get(f"/projects/{p['id']}/stats?start=2026-11-08T00:00:00Z&end=2026-11-01T00:00:00Z", expect=422)
    api.get(f"/projects/{p['id']}/stats?start=2024-01-01T00:00:00Z&end=2026-11-01T00:00:00Z", expect=422)
    api.get(f"/projects/{p['id']}/stats?start=2026-10-01T00:00:00Z&end=2026-11-01T00:00:00Z&tz=Mars/Base", expect=422)


def test_templates_of_a_project(api, git):
    p, t = git["project"], git["template"]
    assert [x["id"] for x in api.get(f"/templates?project={p['id']}")] == [t["id"]]
    assert api.get(f"/templates?project={uuid.uuid4()}") == []


def test_sync_activity(api, git, client):
    """The projects list's sync activity: syncs per day by result, for the projects the user can see."""
    add_jobs(client, git)
    org = git["project"]["organization_id"]
    q = "&".join(
        f"{k}={v}"
        for k, v in {
            "start": START.isoformat().replace("+", "%2B"),
            "end": END.isoformat().replace("+", "%2B"),
            "organization": org,
        }.items()
    )
    days = api.get(f"/projects/sync-activity?{q}")
    mine = {d["day"]: (d["successful"], d["failed"]) for d in days}
    assert mine["2026-11-04"][0] >= 1 and mine["2026-11-05"][0] >= 1 and mine["2026-11-06"][1] >= 1
    assert sum(d["runs"] for d in days) >= 3  # the sync before the period isn't counted
    assert str(START.date() - timedelta(days=1)) not in mine
    other = api.get(f"/projects/sync-activity?{q.replace(org, str(uuid.uuid4()))}")
    assert other == []
    # Per project (the list adds up what its filters leave): the same syncs, each day split by project.
    rows = api.get(f"/projects/sync-activity?{q}&by_project=true")
    assert sum(r["runs"] for r in rows) == sum(d["runs"] for d in days)
    ours = [r for r in rows if r["object_id"] == git["project"]["id"]]
    assert {r["day"] for r in ours} >= {"2026-11-04", "2026-11-05", "2026-11-06"}
    assert all(d["object_id"] is None for d in days)
    api.get(f"/projects/sync-activity?{q}&tz=Nowhere/Else", expect=422)


def test_inventory_stats(api, git, client):
    """An inventory's statistics: the jobs that ran on it, its templates, its hosts that failed most and its
    sources' syncs."""
    add_jobs(client, git)
    p, t = git["project"], git["template"]
    inv = t["inventory_id"]
    with client.app.state.sessions() as session:
        web1 = m.Host(inventory_id=inv, name="web1", address="192.0.2.1")
        session.add(web1)
        at = END - timedelta(days=2)

        def job(kind="playbook", status="failed", inventory=inv, hosts=()):
            j = m.Job(
                id=uuid.uuid4(),
                kind=kind,
                project_id=p["id"],
                organization_id=p["organization_id"],
                team_id=p["team_id"],
                template_id=t["id"] if kind == "playbook" else None,
                template_name=t["name"],
                inventory_id=inventory,
                status=status,
                playbook="site.yml",
                error="no access" if kind == "inventory_sync" else None,
                created_at=at,
                started_at=at,
                finished_at=at + timedelta(seconds=5),
            )
            session.add(j)
            session.flush()
            for h, failed, unreachable in hosts:
                session.add(m.JobHostSummary(job_id=j.id, host=h, failed=failed, unreachable=unreachable))

        # web1 failed twice, gone (no longer in the inventory) was unreachable once; another inventory's job
        # doesn't count.
        job(hosts=(("web1", 1, 0), ("gone", 0, 1)))
        job(hosts=(("web1", 2, 0),))
        other = api.post("/inventories", {"name": f"other-{uid()}"})
        job(inventory=other["id"], hosts=(("web1", 1, 0),))
        job(kind="inventory_sync")
        session.commit()
        web1_id = str(web1.id)
    q = f"start={START.isoformat().replace('+', '%2B')}&end={END.isoformat().replace('+', '%2B')}"
    st = api.get(f"/inventories/{inv}/stats?{q}")
    assert st["runs"]["current"] == 7  # add_jobs' five and two here
    assert st["templates"] == [{"template_id": t["id"], "template_name": t["name"], "runs": 7, "failed": 3}]
    assert st["failing_hosts"] == [
        {"host": "web1", "host_id": web1_id, "failed": 2, "unreachable": 0},
        {"host": "gone", "host_id": None, "failed": 0, "unreachable": 1},
    ]
    assert st["commits"] == [] and st["filters"]["branches"] == []
    sy = st["syncs"]
    assert (sy["count"], sy["last_failure"]) == (1, "no access")
    with_syncs = api.get(f"/inventories/{inv}/stats?{q}&syncs=true")
    assert with_syncs["runs"]["current"] == 8 and sum(x["runs"] for x in with_syncs["templates"]) == 7
    assert api.get(f"/inventories/{inv}/stats?{q}&template={uuid.uuid4()}")["runs"]["current"] == 0
    # Its Jobs tab: the jobs on it and its syncs, whatever the Inventory filter offers.
    runs = api.get(
        f"/job-runs?in_inventory={inv}&start={START.isoformat().replace('+', '%2B')}"
        f"&end={END.isoformat().replace('+', '%2B')}&limit=100"
    )
    assert runs["total"] == 8
    api.get(f"/inventories/{uuid.uuid4()}/stats?{q}", expect=404)


def test_host_results(api, git, client):
    """Each host's latest result on the inventory: its worst in the newest job with results for it."""
    p, t = git["project"], git["template"]
    inv = api.post("/inventories", {"name": f"results-{uid()}"})["id"]
    other = api.post("/inventories", {"name": f"other-{uid()}"})["id"]
    with client.app.state.sessions() as session:

        def job(minutes, hosts, inventory=inv):
            at = END - timedelta(minutes=minutes)
            j = m.Job(
                id=uuid.uuid4(),
                kind="playbook",
                project_id=p["id"],
                organization_id=p["organization_id"],
                team_id=p["team_id"],
                template_id=t["id"],
                template_name=t["name"],
                inventory_id=inventory,
                status="successful",
                playbook="site.yml",
                created_at=at,
                started_at=at,
                finished_at=at,
            )
            session.add(j)
            session.flush()
            for h, failed, unreachable, changed in hosts:
                session.add(
                    m.JobHostSummary(job_id=j.id, host=h, failed=failed, unreachable=unreachable, changed=changed)
                )
            return j.id

        job(30, (("web1", 1, 0, 0), ("db1", 0, 0, 0)))
        newest = job(10, (("web1", 0, 0, 2), ("web2", 0, 1, 0)))
        job(5, (("db1", 3, 0, 0),), inventory=other)  # another inventory's
        session.commit()
    got = {r["host"]: (r["result"], r["job_id"]) for r in api.get(f"/inventories/{inv}/host-results")}
    assert got["web1"] == ("changed", str(newest)) and got["web2"] == ("unreachable", str(newest))
    assert got["db1"][0] == "ok"
