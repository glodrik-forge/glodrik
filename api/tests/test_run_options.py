# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A template's run options (tags, check and diff mode, verbosity, forks, start at task, force handlers, become):
stored, prompted at launch, kept by the job, passed to the worker and compared."""

from __future__ import annotations

from datetime import UTC, datetime

from glodrik_api.schedules import run_due
from test_access import world  # noqa: F401 - fixture
from test_resources import api  # noqa: F401 - fixture

DAILY = {"frequency": "days", "start": "2030-01-01T03:00"}
DEFAULTS = {
    "job_tags": "",
    "skip_tags": "",
    "check_mode": False,
    "diff_mode": False,
    "verbosity": 0,
    "forks": 0,
    "start_at_task": "",
    "force_handlers": False,
    "become": False,
}


def options(obj: dict) -> dict:
    return {k: obj[k] for k in DEFAULTS}


def test_a_template_stores_its_run_options(world, api):
    t = world["t_top"]
    assert options(api.get(f"/templates/{t}")) == DEFAULTS
    set_ = {
        "job_tags": " web, db,, ",
        "skip_tags": "slow",
        "check_mode": True,
        "diff_mode": True,
        "verbosity": 3,
        "forks": 20,
        "start_at_task": "  Install packages ",
        "force_handlers": True,
        "become": True,
    }
    got = options(api.patch(f"/templates/{t}", set_))
    assert got == {**set_, "job_tags": "web,db", "start_at_task": "Install packages"}
    for bad in (
        {"verbosity": 6},
        {"forks": -1},
        {"forks": 1001},
        {"job_tags": "a\nb"},
        {"start_at_task": "a\tb"},
        {"check_mode": None},
        {"job_tags": None},
    ):
        api.patch(f"/templates/{t}", bad, expect=422)


def test_without_a_prompt_the_options_stay_the_templates(world, api):
    t, op = world["t_top"], world["as"]["op"]
    api.patch(f"/templates/{t}", {"job_tags": "web"})
    for body in ({"job_tags": "db"}, {"check_mode": True}, {"verbosity": 1}, {"timeout_seconds": 60}):
        code, out = op("POST", f"/templates/{t}/launch", body)
        assert code == 422 and "the template doesn't prompt for" in out["detail"], (body, out)
    code, job = op("POST", f"/templates/{t}/launch", {"job_tags": "web", "check_mode": False})
    assert code == 201 and job["job_tags"] == "web" and not job["check_mode"]
    # Force handlers and become are the template's alone: no prompt, no launch choice.
    for flag in ("force_handlers", "become"):
        api.patch(f"/templates/{t}", {"prompts": [flag]}, expect=422)
        code, _ = op("POST", f"/templates/{t}/launch", {flag: True})
        assert code == 422


def test_the_job_runs_with_the_templates_options(world, api, client, worker):
    t = world["t_top"]
    api.patch(f"/templates/{t}", {"job_tags": "web", "check_mode": True, "verbosity": 2, "timeout_seconds": 600})
    job = api.post(f"/templates/{t}/launch", {})
    assert (job["job_tags"], job["check_mode"], job["verbosity"], job["timeout_seconds"]) == ("web", True, 2, 600)
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert spec["options"] == {**DEFAULTS, "job_tags": "web", "check_mode": True, "verbosity": 2}
    assert spec["timeout"] == 600
    # The template changes later: the job keeps what it ran with.
    api.patch(f"/templates/{t}", {"job_tags": "", "check_mode": False})
    assert api.get(f"/jobs/{job['id']}")["check_mode"] is True


def test_prompted_options_run_and_relaunch(world, api, client, worker):
    t, rw = world["t_top"], world["as"]["rw"]
    api.patch(f"/templates/{t}", {"prompts": ["job_tags", "check_mode", "timeout", "verbosity"]})
    code, job = rw(
        "POST", f"/templates/{t}/launch", {"job_tags": "db", "check_mode": True, "timeout_seconds": 60, "verbosity": 4}
    )
    assert code == 201, job
    assert (job["job_tags"], job["check_mode"], job["timeout_seconds"], job["verbosity"]) == ("db", True, 60, 4)
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert spec["options"]["job_tags"] == "db" and spec["options"]["check_mode"] is True and spec["timeout"] == 60

    again = api.post(f"/jobs/{job['id']}/relaunch", {})
    assert (again["job_tags"], again["check_mode"], again["timeout_seconds"]) == ("db", True, 60)
    api.patch(f"/templates/{t}", {"prompts": ["job_tags", "timeout", "verbosity"]})
    code, out = rw("POST", f"/jobs/{job['id']}/relaunch", {})
    assert code == 409 and out["detail"] == "check_mode: the template doesn't prompt for it: launch the template anew"


def test_schedules_choose_prompted_options(world, api, client):
    t = world["t_top"]
    body = {"name": "Nightly check", "template_id": t, "timezone": "UTC", "rule": DAILY, "overlap": "run"}
    code, out = world["as"]["op"]("POST", "/schedules", {**body, "choices": {"check_mode": True}})
    assert code == 422 and out["detail"] == "check_mode: the template doesn't prompt for it"
    api.patch(f"/templates/{t}", {"prompts": ["check_mode", "skip_tags"]})
    sch = api.post("/schedules", {**body, "choices": {"check_mode": True, "skip_tags": "reboot"}})
    assert sch["choices"] == {"check_mode": True, "skip_tags": "reboot"}
    run_due(client.app.state, datetime(2030, 1, 1, 3, 0, 5, tzinfo=UTC))
    job = api.get(f"/jobs/{api.get(f'/schedules/{sch["id"]}')['last_job']['id']}")
    assert (job["check_mode"], job["skip_tags"]) == (True, "reboot")


def test_compare_shows_how_the_options_differ(world, api):
    t = world["t_top"]
    api.patch(f"/templates/{t}", {"prompts": ["check_mode", "verbosity"]})
    a = api.post(f"/templates/{t}/launch", {})
    b = api.post(f"/templates/{t}/launch", {"check_mode": True, "verbosity": 3})
    got = {d["field"]: (d["a"], d["b"]) for d in api.get(f"/jobs/compare?a={a['id']}&b={b['id']}")["differences"]}
    assert got["check_mode"] == ("run", "check") and got["verbosity"] == (None, "-vvv")
