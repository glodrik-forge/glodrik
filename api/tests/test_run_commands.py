# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Run commands: every team's built-in template, what can't be changed on it, and who may run it on which inventory."""

from __future__ import annotations

from test_access import world  # noqa: F401  (fixture)
from test_resources import api  # noqa: F401  (fixture)


def _run_commands(api, team_id: str) -> dict:
    found = api.get(f"/templates?team={team_id}&built_in=run_commands")
    assert len(found) == 1
    return found[0]


def test_every_team_has_one(api, world):
    t = _run_commands(api, world["linux"])
    assert (t["name"], t["built_in"], t["playbook"], t["folder_id"]) == (
        "Run commands",
        "run_commands",
        "run_commands.yml",
        None,
    )
    assert t["inventory_id"] is None and t["limit"] == "all" and set(t["prompts"]) == {"inventory", "limit"}
    module = t["survey"]["pages"][0]["questions"][0]
    assert module["variable"] == "run_module" and [c["value"] for c in module["choices"]] == [
        "ping",
        "setup",
        "command",
        "shell",
    ]
    project = api.get(f"/projects/{t['project_id']}")
    assert project["kind"] == "built_in" and project["team_id"] is None and "edit" not in project["access"]
    assert _run_commands(api, world["network"])["project_id"] == t["project_id"]  # one per organization
    assert [x["name"] for x in api.get(f"/templates?team={world['linux']}") if x["built_in"]] == ["Run commands"]

    team = api.post("/teams", {"organization_id": world["org"], "name": "Windows"})
    made = _run_commands(api, team["id"])
    api.delete(f"/teams/{team['id']}")
    api.get(f"/templates/{made['id']}", expect=404)


def test_what_cant_be_changed(api, world):
    t = _run_commands(api, world["linux"])
    for change in (
        {"name": "Shell"},
        {"playbook": "site.yml"},
        {"project_id": world["linux_proj"]},
        {"survey": None},
        {"survey_enabled": False},
        {"team_id": world["network"]},
    ):
        api.patch(f"/templates/{t['id']}", change, expect=409)
    api.patch(f"/templates/{t['id']}", {"prompts": ["inventory"]}, expect=422)
    changed = api.patch(
        f"/templates/{t['id']}",
        {
            "description": "ours",
            "credential_id": world["linux_cred"],
            "execution_environment_id": world["ee"],
            "become": True,
            "prompts": ["inventory", "limit", "credential"],
            "folder_id": world["patching"],
        },
    )
    assert changed["become"] and changed["folder_id"] == world["patching"] and "credential" in changed["prompts"]
    # Not to another team with its folder either.
    api.patch(f"/folders/{world['patching']}", {"team_id": world["network"]}, expect=409)
    api.delete(f"/templates/{t['id']}", expect=409)
    api.post(f"/templates/{t['id']}/copy", {"name": "Mine"}, expect=409)

    p = t["project_id"]
    api.patch(f"/projects/{p}", {"description": "x"}, expect=409)
    api.post(f"/projects/{p}/copy", {"name": "Mine"}, expect=409)
    api.post(f"/projects/{p}/sync", {}, expect=409)
    api.delete(f"/projects/{p}", expect=409)
    other = {"name": "Other", "team_id": world["linux"], "playbook": "run_commands.yml", "limit": "all"}
    api.post("/templates", {**other, "project_id": p, "inventory_id": world["linux_inv"]}, expect=422)


def test_who_runs_it_where(api, world, client, worker):
    t = _run_commands(api, world["linux"])
    api.patch(f"/templates/{t['id']}", {"execution_environment_id": world["ee"]})
    op, ro = world["as"]["op"], world["as"]["ro"]
    launch = {"inventory_id": world["linux_inv"], "limit": "linux1", "survey": {"run_module": "shell"}}
    code, body = op("POST", f"/templates/{t['id']}/launch", launch)
    assert code == 422 and "run_arguments" in body["detail"]  # the command is required for shell

    # Operators have run on their team's inventory, not use: that's enough here.
    code, job = op(
        "POST", f"/templates/{t['id']}/launch", {**launch, "survey": {**launch["survey"], "run_arguments": "uptime"}}
    )
    assert code == 201, job
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert spec["built_in"] == "run_commands" and spec["playbook"] == "run_commands.yml"
    assert spec["limit"] == "linux1" and spec["extra_vars"] == {"run_module": "shell", "run_arguments": "uptime"}
    assert "project_dir" not in spec and "project_id" not in spec

    # The organization's inventory: every member may use it. Another team's: not even seen.
    shared = {"inventory_id": world["shared_inv"], "survey": {"run_module": "ping"}}
    assert op("POST", f"/templates/{t['id']}/launch", shared)[0] == 201
    other = {"inventory_id": world["network_inv"], "survey": {"run_module": "ping"}}
    assert op("POST", f"/templates/{t['id']}/launch", other)[0] == 422
    assert ro("POST", f"/templates/{t['id']}/launch", shared)[0] == 403

    # Other templates still need use on a prompted inventory.
    plain = api.post(
        "/templates",
        {
            "name": "Prompted",
            "team_id": world["linux"],
            "project_id": world["linux_proj"],
            "playbook": "site.yml",
            "limit": "all",
            "prompts": ["inventory"],
            "execution_environment_id": world["ee"],
        },
    )
    code, body = op("POST", f"/templates/{plain['id']}/launch", {"inventory_id": world["linux_inv"]})
    assert code == 403 and body["detail"] == "not allowed: needs use on inventory_id"
