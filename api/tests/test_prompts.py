# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Prompt on launch: what a launch may choose instead of a template's settings, and a limit that's never empty."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from glodrik_api.schedules import run_due
from test_access import world  # noqa: F401 - fixture
from test_resources import api  # noqa: F401 - fixture

DAILY = {"frequency": "days", "start": "2030-01-01T03:00"}


def other_inventory(api, world, host="linux2"):
    inv = api.post("/inventories", {"name": f"inv-{host}", "team_id": world["linux"]})["id"]
    api.post(f"/inventories/{inv}/hosts", {"name": host, "address": "192.0.2.2"})
    return inv


def test_a_template_always_has_a_limit(api, world):
    t = world["t_top"]
    assert api.get(f"/templates/{t}")["limit"] == "all"
    for empty in ("", "  ", None):
        api.patch(f"/templates/{t}", {"limit": empty}, expect=422)
    body = {k: v for k, v in api.get(f"/templates/{t}").items() if k in ("project_id", "inventory_id", "playbook")}
    body |= {"name": "No limit", "team_id": world["linux"], "execution_environment_id": world["ee"]}
    api.post("/templates", body, expect=422)
    api.post("/templates", {**body, "limit": " "}, expect=422)
    assert api.post("/templates", {**body, "limit": " web "})["limit"] == "web"
    api.post("/templates", {**body, "name": "x", "limit": "all", "prompts": ["hosts"]}, expect=422)


def test_without_a_prompt_nothing_changes_at_launch(world, api):
    t, op = world["t_top"], world["as"]["op"]
    inv = other_inventory(api, world)
    for body in (
        {"limit": "linux1"},
        {"extra_vars": {"x": 1}},
        {"inventory_id": inv},
        {"credential_id": world["linux_cred"]},
        {"execution_environment_id": str(uuid.uuid4())},
    ):
        code, out = op("POST", f"/templates/{t}/launch", body)
        assert code == 422 and "the template doesn't prompt for" in out["detail"], (body, out)
    # The template's own values are no change.
    code, job = op("POST", f"/templates/{t}/launch", {"limit": "all", "inventory_id": world["linux_inv"]})
    assert code == 201 and job["limit"] == "all"


def test_prompted_choices_run(world, api, client, worker):
    t, rw = world["t_top"], world["as"]["rw"]
    inv = other_inventory(api, world)
    ee = api.post("/execution-environments", {"name": "ee2", "image": "ee:2", "team_id": world["linux"]})["id"]
    api.patch(
        f"/templates/{t}", {"prompts": ["limit", "inventory", "credential", "execution_environment", "extra_vars"]}
    )
    code, out = rw("POST", f"/templates/{t}/launch", {"limit": " "})
    assert code == 422 and "limit must not be empty" in str(out)
    body = {
        "limit": "linux2",
        "inventory_id": inv,
        "credential_id": world["linux_cred"],
        "execution_environment_id": ee,
        "extra_vars": {"x": 1},
    }
    # An operator runs the template, but may choose only what they may use.
    code, out = world["as"]["op"]("POST", f"/templates/{t}/launch", body)
    assert code == 403 and out["detail"] == "not allowed: needs use on inventory_id"
    code, job = rw("POST", f"/templates/{t}/launch", body)
    assert code == 201, job
    assert (job["inventory_id"], job["limit"], job["ee_image"], job["extra_vars"]) == (inv, "linux2", "ee:2", {"x": 1})
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert list(spec["inventory"]["hosts"]) == ["linux2"] and spec["ee_image"] == "ee:2"
    assert spec["default_credential"] == world["linux_cred"]

    # Relaunch: the same choices; refused once the template no longer prompts for one of them.
    again = api.post(f"/jobs/{job['id']}/relaunch", {})
    assert (again["inventory_id"], again["limit"], again["ee_image"]) == (inv, "linux2", "ee:2")
    api.patch(f"/templates/{t}", {"prompts": ["limit", "credential", "execution_environment", "extra_vars"]})
    code, out = rw("POST", f"/jobs/{job['id']}/relaunch", {})
    assert code == 409 and out["detail"] == "inventory_id: the template doesn't prompt for it: launch the template anew"


def test_choices_need_use(world, api):
    t, op = world["t_top"], world["as"]["op"]
    api.patch(f"/templates/{t}", {"prompts": ["inventory", "credential"]})
    code, out = op("POST", f"/templates/{t}/launch", {"inventory_id": world["network_inv"]})
    assert code == 422 and out["detail"] == "inventory_id: not found"
    code, out = op("POST", f"/templates/{t}/launch", {"credential_id": world["network_cred"]})
    assert code == 422 and out["detail"] == "credential_id: not found"


def test_a_branch_needs_a_project_that_allows_it(world, api):
    api.patch(f"/templates/{world['t_top']}", {"prompts": ["branch"]}, expect=422)


def test_schedules_choose_only_what_the_template_prompts_for(world, api, client):
    t = world["t_top"]
    inv = other_inventory(api, world, host="linux3")
    body = {"name": "Nightly", "template_id": t, "timezone": "UTC", "rule": DAILY, "overlap": "run"}
    code, out = world["as"]["op"]("POST", "/schedules", {**body, "choices": {"inventory_id": inv}})
    assert code == 422 and out["detail"] == "inventory_id: the template doesn't prompt for it"
    api.post("/schedules", {**body, "limit": "linux1"}, expect=422)
    api.patch(f"/templates/{t}", {"prompts": ["inventory", "limit"]})
    sch = api.post("/schedules", {**body, "limit": "linux3", "choices": {"inventory_id": inv}})
    assert sch["choices"] == {"inventory_id": inv} and sch["limit"] == "linux3"
    run_due(client.app.state, datetime(2030, 1, 1, 3, 0, 5, tzinfo=UTC))
    out = api.get(f"/schedules/{sch['id']}")
    job = api.get(f"/jobs/{out['last_job']['id']}")
    assert (job["inventory_id"], job["limit"]) == (inv, "linux3")
    # The template stops prompting: the next run is refused, and says why.
    api.patch(f"/templates/{t}", {"prompts": ["limit"]})
    run_due(client.app.state, datetime(2030, 1, 2, 3, 0, 5, tzinfo=UTC))
    assert api.get(f"/schedules/{sch['id']}")["last_error"] == "inventory_id: the template doesn't prompt for it"


def test_all_is_no_limit_for_ansible(world, api, client, worker):
    # With --limit all, Ansible would leave out the implicit localhost that plays may target.
    job = api.post(f"/templates/{world['t_top']}/launch", {})
    assert job["limit"] == "all"
    assert client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()["limit"] is None
