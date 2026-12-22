# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schedules: saving them, the scheduler starting their jobs, and what it refuses.
The scheduler runs with a chosen "now" (schedules.run_due), so nothing waits for the clock."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest

from glodrik_api.schedules import run_due
from test_access import world  # noqa: F401 - fixture
from test_inventory_sources import add_source, inv  # noqa: F401 - fixtures
from test_resources import api, setup  # noqa: F401 - fixtures

DAILY = {"frequency": "days", "start": "2030-01-01T03:00"}
SURVEY = {
    "questions": [
        {"variable": "env", "type": "choice", "required": True, "choices": ["dev", "prod"]},
        {"variable": "token", "type": "password", "required": True},
        {"variable": "note", "type": "password", "when": 'env == "prod"'},
    ]
}


def at(iso: str) -> datetime:
    return datetime.fromisoformat(iso).replace(tzinfo=UTC)


@pytest.fixture
def state(client):
    return client.app.state


@pytest.fixture
def template(api, setup):
    t = setup["template"]["id"]
    return api.patch(f"/templates/{t}", {"survey": SURVEY, "extra_vars": {"keep": 1}})


def schedule(api, template, **kw):
    body = {
        "name": "Nightly",
        "template_id": template["id"],
        "timezone": "UTC",
        "rule": DAILY,
        "survey": {"env": "dev", "token": "s3cret-token", "note": "hidden-secret"},
        **kw,
    }
    return api.post("/schedules", body)


def test_preview(api):
    out = api.post(
        "/schedules/preview",
        {
            "timezone": "Europe/Vienna",
            "count": 3,
            "rule": {"frequency": "weeks", "start": "2030-01-07T03:00", "weekdays": ["mon"]},
        },
        expect=200,
    )
    assert out["text"] == "every week on Monday at 03:00" and out["error"] is None
    assert out["runs"][:2] == ["2030-01-07T02:00:00Z", "2030-01-14T02:00:00Z"]
    bad = api.post("/schedules/preview", {"timezone": "Europe/Vienna", "rule": {"frequency": "days"}}, expect=200)
    assert bad["runs"] == [] and "start" in bad["error"]
    assert "time zone" in api.post("/schedules/preview", {"timezone": "Nowhere", "rule": DAILY}, expect=200)["error"]


def test_planned_runs(api, template):
    """A list's planned runs: its enabled schedules' runs in the period, per schedule."""
    sch = schedule(api, template)
    q = f"template={template['id']}&start=2030-01-01T00:00:00Z&end=2030-01-04T00:00:00Z"
    out = api.get(f"/schedules/planned?{q}")
    assert out == [
        {
            "schedule_id": sch["id"],
            "more": False,
            "runs": ["2030-01-01T03:00:00Z", "2030-01-02T03:00:00Z", "2030-01-03T03:00:00Z"],
        }
    ]
    api.patch(f"/schedules/{sch['id']}", {"enabled": False})
    assert api.get(f"/schedules/planned?{q}") == []  # paused: nothing planned
    api.get("/schedules/planned?start=2030-01-01T00:00:00Z&end=2030-02-01T00:00:00Z", expect=422)  # at most 14 days


def test_saved_with_answers_and_secrets_apart(api, template):
    sch = schedule(api, template)
    assert sch["next_run_at"] == "2030-01-01T03:00:00Z" and sch["text"] == "every day at 03:00"
    assert sch["target_type"] == "template" and sch["target_name"] == template["name"] and sch["changed_by"]
    assert sch["team_id"] == template["team_id"]  # the target's team, for the lists of a team
    assert sch["survey"] == {"env": "dev"}  # every password answer is encrypted, shown or not
    assert sch["secret_var_names"] == ["note", "token"]
    assert "s3cret" not in str(sch) and "hidden-secret" not in str(api.get("/schedules"))
    assert sch["id"] in {x["id"] for x in api.get(f"/schedules?template={template['id']}")}
    # The answers are checked as a launch checks them.
    api.post(
        "/schedules",
        {
            "name": "x",
            "template_id": template["id"],
            "timezone": "UTC",
            "rule": DAILY,
            "survey": {"env": "test", "token": "t"},
        },
        expect=422,
    )
    api.post(
        "/schedules",
        {
            "name": "x",
            "template_id": template["id"],
            "timezone": "UTC",
            "rule": {"frequency": "minutes", "interval": 1, "start": "2030-01-01T03:00"},
        },
        expect=422,
    )
    # Changing it keeps secret answers that aren't sent again.
    out = api.patch(f"/schedules/{sch['id']}", {"survey": {"env": "prod"}})
    assert out["survey"] == {"env": "prod"} and out["secret_var_names"] == ["note", "token"]
    paused = api.patch(f"/schedules/{sch['id']}", {"enabled": False})
    assert paused["next_run_at"] is None


def test_scheduler_launches_and_moves_on(api, template, state, client, worker):
    sch = schedule(api, template)
    assert run_due(state, at("2030-01-01T02:59")) == 0
    run_due(state, at("2030-01-01T03:00:05"))
    out = api.get(f"/schedules/{sch['id']}")
    assert out["next_run_at"] == "2030-01-02T03:00:00Z" and out["last_error"] is None
    job = api.get(f"/jobs/{out['last_job']['id']}")
    assert (job["trigger"], job["schedule_id"], job["schedule_name"]) == ("schedule", sch["id"], "Nightly")
    assert job["extra_vars"] == {"keep": 1, "env": "dev"} and job["secret_var_names"] == ["token"]
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert spec["secret_vars"] == {"token": "s3cret-token"}
    assert job["launched_by"] == "schedule (Nightly)" and job.get("launched_by_id") is None  # for the team
    entries = api.get(f"/audit?limit=500&object={template['id']}&action=template.launched")[
        "items"
    ]  # runs: the audit log, not the history
    assert any(e["action"] == "template.launched" and e["actor_name"] == "schedule Nightly" for e in entries)

    # The job hasn't finished: the next run is skipped (overlap "skip"), and noted.
    run_due(state, at("2030-01-02T03:00:05"))
    out = api.get(f"/schedules/{sch['id']}")
    assert out["last_job"]["id"] == job["id"] and "hadn't finished" in out["last_error"]
    assert out["next_run_at"] == "2030-01-03T03:00:00Z"
    # With overlap "run" it starts anyway.
    api.patch(f"/schedules/{sch['id']}", {"overlap": "run"})
    run_due(state, at("2030-01-03T03:00:05"))
    out = api.get(f"/schedules/{sch['id']}")
    assert out["last_job"]["id"] != job["id"] and out["last_error"] is None


def test_runs_without_the_survey_while_it_is_off(api, template, state, client, worker):
    sch = schedule(api, template)
    api.patch(f"/templates/{template['id']}", {"survey_enabled": False})
    run_due(state, at("2030-01-01T03:00:05"))
    out = api.get(f"/schedules/{sch['id']}")
    job = api.get(f"/jobs/{out['last_job']['id']}")
    assert out["last_error"] is None and job["extra_vars"] == {"keep": 1} and job["secret_var_names"] == []
    assert out["survey"] == {"env": "dev"} and out["secret_var_names"] == ["note", "token"]  # kept for later


def test_missed_runs_are_skipped(api, template, state):
    sch = schedule(api, template)
    run_due(state, at("2030-01-01T05:00"))  # two hours late: the API wasn't running
    out = api.get(f"/schedules/{sch['id']}")
    assert out["last_job"] is None and "missed the run at 2030-01-01 03:00 UTC" in out["last_error"]
    assert out["next_run_at"] == "2030-01-02T03:00:00Z"


def test_a_single_run_ends(api, template, state):
    sch = schedule(api, template, rule={"frequency": "once", "start": "2030-01-01T22:00"})
    run_due(state, at("2030-01-01T22:00:01"))
    out = api.get(f"/schedules/{sch['id']}")
    assert out["last_job"] and out["next_run_at"] is None and out["enabled"] is True


def test_runs_for_the_targets_team(world, api, state):
    """An operator schedules a launch; it keeps running for the template's team after they lose their rights.
    What its choices name, the team must be able to use, when it's saved and at each run."""
    op = world["as"]["op"]
    code, sch = op(
        "POST", "/schedules", {"name": "Op", "template_id": world["t_top"], "timezone": "UTC", "rule": DAILY}
    )
    assert code == 201 and sch["changed_by"] == op.username and sch["team_id"] == world["linux"]
    assert (
        world["as"]["ro"](
            "POST", "/schedules", {"name": "Ro", "template_id": world["t_top"], "timezone": "UTC", "rule": DAILY}
        )[0]
        == 403
    )
    assert world["as"]["ro"]("GET", f"/schedules/{sch['id']}")[0] == 200  # viewers see it
    assert world["as"]["netrw"]("GET", f"/schedules/{sch['id']}")[0] == 404
    group = world["groups"]["linux-op"]
    user_id = next(x["user_id"] for x in api.get(f"/groups/{group}/members"))
    api.delete(f"/groups/{group}/members/{user_id}")
    run_due(state, at("2030-01-01T03:00:05"))
    out = api.get(f"/schedules/{sch['id']}")
    assert out["last_error"] is None and out["last_job"] is not None
    assert api.get(f"/jobs/{out['last_job']['id']}")["launched_by"] == "schedule (Op)"

    # A choice of another team's credential: only once it's shared with the template's team.
    api.patch(f"/templates/{world['t_top']}", {"prompts": ["credential"]})
    body = {
        "name": "Net",
        "template_id": world["t_top"],
        "timezone": "UTC",
        "rule": DAILY,
        "choices": {"credential_id": world["network_cred"]},
    }
    refused = api.post("/schedules", body, expect=422)
    assert "the template's team may not use it" in str(refused)
    share = api.post(
        "/grants",
        {
            "grantee_team_id": world["linux"],
            "role": "use",
            "scope_type": "credential",
            "scope_id": world["network_cred"],
        },
    )
    net = api.post("/schedules", body)
    api.delete(f"/grants/{share['id']}")
    run_due(state, at("2030-01-01T03:00:05"))
    assert "the template's team may not use it" in api.get(f"/schedules/{net['id']}")["last_error"]


def test_syncs(api, inv, state):
    """An inventory source's sync; a local project has no syncs to schedule."""
    src = add_source(api, inv, "hosts")
    sch = api.post(
        "/schedules",
        {
            "name": "Hourly",
            "inventory_source_id": src["id"],
            "timezone": "UTC",
            "rule": {"frequency": "hours", "start": "2030-01-01T00:00"},
        },
    )
    assert sch["target_type"] == "inventory_source" and sch["inventory_id"] == inv["id"]
    assert sch["id"] in {x["id"] for x in api.get(f"/schedules?inventory={inv['id']}")}
    # On the inventory's Schedules tab's Recent changes, as its sources' schedules are on the tab.
    assert sch["id"] in {e["object_id"] for e in api.get(f"/inventories/{inv['id']}/history?topic=schedules")["items"]}
    run_due(state, at("2030-01-01T00:00:05"))
    job = api.get(f"/jobs/{api.get(f'/schedules/{sch["id"]}')['last_job']['id']}")
    assert (job["kind"], job["trigger"]) == ("inventory_sync", "schedule")
    run_due(state, at("2030-01-01T01:00:05"))  # the sync is still pending
    assert "hadn't finished" in api.get(f"/schedules/{sch['id']}")["last_error"]
    api.patch(f"/schedules/{sch['id']}", {"overlap": "run"})  # a second sync of one source never starts
    run_due(state, at("2030-01-01T02:00:05"))
    assert "already running" in api.get(f"/schedules/{sch['id']}")["last_error"]
    api.patch(f"/schedules/{sch['id']}", {"survey": {}})  # only templates have surveys: an empty one changes nothing
    api.patch(f"/schedules/{sch['id']}", {"survey": {"env": "prod"}}, expect=422)
    api.post(
        "/schedules", {"name": "x", "project_id": inv["project"]["id"], "timezone": "UTC", "rule": DAILY}, expect=422
    )
    api.post(
        "/schedules",
        {"name": "x", "inventory_source_id": src["id"], "timezone": "UTC", "rule": DAILY, "limit": "web"},
        expect=422,
    )


def test_remote_source_syncs(api, state):
    """A remote source's sync, on its Schedules tab; skipped while one runs and when it names nothing."""
    src = api.post(
        "/remote-sources",
        {"name": f"Hub {uuid.uuid4().hex[:8]}", "url": "https://galaxy.example.com/", "roles": [{"name": "acme.web"}]},
    )
    sch = api.post(
        "/schedules",
        {
            "name": "Nightly",
            "remote_source_id": src["id"],
            "timezone": "UTC",
            "rule": {"frequency": "hours", "start": "2030-01-01T00:00"},
        },
    )
    assert (sch["target_type"], sch["target_id"], sch["remote_source_id"]) == ("remote_source", src["id"], src["id"])
    assert [x["id"] for x in api.get(f"/schedules?remote_source={src['id']}")] == [sch["id"]]
    history = api.get(f"/remote-sources/{src['id']}/history?topic=schedules")["items"]
    assert sch["id"] in {e["object_id"] for e in history}
    run_due(state, at("2030-01-01T00:00:05"))
    job = api.get(f"/jobs/{api.get(f'/schedules/{sch["id"]}')['last_job']['id']}")
    assert (job["kind"], job["trigger"], job["schedule_id"]) == ("library_sync", "schedule", sch["id"])
    api.patch(f"/schedules/{sch['id']}", {"overlap": "run"})
    run_due(state, at("2030-01-01T01:00:05"))
    assert "already running" in api.get(f"/schedules/{sch['id']}")["last_error"]
    api.post(f"/jobs/{job['id']}/cancel", {}, expect=200)
    api.patch(f"/remote-sources/{src['id']}", {"roles": []})
    run_due(state, at("2030-01-01T02:00:05"))
    assert "names no collections or roles" in api.get(f"/schedules/{sch['id']}")["last_error"]
    api.post(
        "/schedules",
        {"name": "x", "remote_source_id": src["id"], "timezone": "UTC", "rule": DAILY, "limit": "web"},
        expect=422,
    )
    api.delete(f"/remote-sources/{src['id']}")  # its schedules go with it
    api.get(f"/schedules/{sch['id']}", expect=404)
