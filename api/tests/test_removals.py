# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Removals: grants with role "removal" take capabilities away from a user or group on a scope and below."""

from __future__ import annotations

from test_access import world  # noqa: F401  (fixture)
from test_resources import api  # noqa: F401  (fixture)


def _remove(api, group: str, removes: list[str], kind: str, scope: str, expect: int = 201) -> dict:
    body = {"group_id": group, "role": "removal", "removes": removes, "scope_type": kind, "scope_id": scope}
    return api.post("/grants", body, expect=expect)


def test_run_commands_without_operators(api, world):
    t = api.get(f"/templates?team={world['linux']}&built_in=run_commands")[0]
    op = world["as"]["op"]
    assert "run" in op.get(f"/templates/{t['id']}")["access"]
    removal = _remove(api, world["groups"]["linux-op"], ["run"], "template", t["id"])
    assert (removal["role"], removal["removes"]) == ("removal", ["run"])
    seen = op.get(f"/templates/{t['id']}")
    assert seen["access"] == ["view"]
    code, body = op("POST", f"/templates/{t['id']}/launch", {"inventory_id": world["linux_inv"]})
    assert code == 403 and body["detail"] == "not allowed: needs run on the template"
    assert "run" in op.get(f"/templates/{world['t_top']}")["access"]  # only there

    listed = api.get(f"/grants?scope_type=template&scope_id={t['id']}&inherited=true")
    assert [
        (g["role"], g["removes"], g["inherited"]) for g in listed if g["group_id"] == world["groups"]["linux-op"]
    ] == [
        ("removal", ["run"], False),
        ("operator", None, True),
    ]
    api.delete(f"/grants/{removal['id']}")
    assert "run" in op.get(f"/templates/{t['id']}")["access"]


def test_removals_beat_grants_below_but_not_admins(api, world):
    patcher, ladmin = world["as"]["patcher"], world["as"]["ladmin"]
    assert "edit" in patcher.get(f"/templates/{world['t_patch']}")["access"]
    # On the team, against Editor on the folder below it.
    _remove(api, world["groups"]["patchers"], ["edit", "test"], "team", world["linux"])
    assert set(patcher.get(f"/templates/{world['t_patch']}")["access"]) == {"view", "use", "run"}
    # Whoever has admin keeps everything.
    _remove(api, world["groups"]["linux-admins"], ["run", "edit"], "template", world["t_top"])
    assert {"run", "edit", "admin"} <= set(ladmin.get(f"/templates/{world['t_top']}")["access"])
    # On an inventory of the team.
    _remove(api, world["groups"]["linux-rw"], ["use"], "inventory", world["linux_inv"])
    assert set(world["as"]["rw"].get(f"/inventories/{world['linux_inv']}")["access"]) == {"view", "run", "edit"}


def test_without_view_nothing_is_left(api, world, client, worker):
    ro, auditor = world["as"]["ro"], world["as"]["auditor"]
    job = api.post(f"/templates/{world['t_top']}/launch", {})
    assert ro.get(f"/jobs/{job['id']}")["id"] == job["id"]
    _remove(api, world["groups"]["linux-ro"], ["view"], "template", world["t_top"])
    assert ro("GET", f"/templates/{world['t_top']}")[0] == 404
    assert ro("GET", f"/jobs/{job['id']}")[0] == 404  # though it ran in the team ro sees
    assert job["id"] not in [j["id"] for j in ro.get("/jobs")]
    assert ro.get(f"/templates/{world['t_patch']}")["access"] == ["view"]
    assert auditor.get(f"/jobs/{job['id']}")["id"] == job["id"]  # others still see it


def test_what_a_removal_is(api, world):
    g, linux = world["groups"]["linux-op"], world["linux"]
    base = {"group_id": g, "scope_type": "folder", "scope_id": world["patching"]}
    api.post("/grants", {**base, "role": "removal"}, expect=422)
    api.post("/grants", {**base, "role": "removal", "removes": ["admin"]}, expect=422)
    api.post("/grants", {**base, "role": "removal", "removes": []}, expect=422)
    team = {"grantee_team_id": world["network"], "scope_type": "inventory", "scope_id": world["linux_inv"]}
    api.post("/grants", {**team, "role": "removal", "removes": ["use"]}, expect=422)
    # One per user or group and place, as roles.
    _remove(api, g, ["run"], "team", linux, expect=409)

    r = _remove(api, g, ["run", "view"], "folder", world["patching"])
    assert r["removes"] == ["view", "run"]  # in the usual order
    assert api.patch(f"/grants/{r['id']}", {"removes": ["run"]})["removes"] == ["run"]
    api.patch(f"/grants/{r['id']}", {"role": "viewer"}, expect=422)
    api.patch(f"/grants/{r['id']}", {"removes": None}, expect=422)
    role = next(grant for grant in api.get(f"/grants?scope_type=team&scope_id={linux}") if grant["group_id"] == g)
    api.patch(f"/grants/{role['id']}", {"role": "removal"}, expect=422)
    direct = api.patch(f"/grants/{role['id']}", {"removes": ["view"]})
    assert (direct["role"], direct["removes"]) == ("operator", ["view"])
    assert world["as"]["op"]("GET", f"/templates/{world['t_top']}")[0] == 404
    assert api.patch(f"/grants/{role['id']}", {"removes": []})["removes"] is None
    assert "run" in world["as"]["op"].get(f"/templates/{world['t_top']}")["access"]

    # A removal for a user doesn't make them a member of the organization.
    outsider = world["as"]["outsider"].username
    body = {"username": outsider, "role": "removal", "removes": ["run"], "scope_type": "team", "scope_id": linux}
    api.post("/grants", body)
    members = [x["username"] for x in api.get(f"/organizations/{world['org']}/members")]
    assert outsider not in members
    assert world["as"]["outsider"].get("/organizations") == []


def test_a_role_with_removals(api, world):
    """A role's grant can carry removals of its own: they cut there and below as a removal does."""
    rw = world["as"]["rw"]
    role = next(
        g
        for g in api.get(f"/grants?scope_type=team&scope_id={world['linux']}")
        if g["group_id"] == world["groups"]["linux-rw"]
    )
    changed = api.patch(f"/grants/{role['id']}", {"removes": ["edit", "run"]})
    assert (changed["role"], changed["removes"]) == ("editor", ["run", "edit"])
    assert set(rw.get(f"/templates/{world['t_monthly']}")["access"]) == {"view", "use"}
    assert api.patch(f"/grants/{role['id']}", {"removes": []})["removes"] is None
    assert "edit" in rw.get(f"/templates/{world['t_monthly']}")["access"]

    share = {"grantee_team_id": world["network"], "role": "use", "scope_type": "inventory"}
    api.post("/grants", {**share, "scope_id": world["linux_inv"], "removes": ["use"]}, expect=422)
