# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Organizations, teams and who owns what (step 1 of permissions)."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import create_engine, text

from test_resources import api, ee_for, setup, uid  # noqa: F401 - fixtures

KEY = "-----BEGIN OPENSSH PRIVATE KEY-----\nx\n-----END OPENSSH PRIVATE KEY-----\n"


@pytest.fixture
def org(api):
    """A new organization with teams "Linux" and "Network"."""
    o = api.post("/organizations", {"name": f"Org {uuid.uuid4().hex[:6]}"})
    linux = api.post("/teams", {"organization_id": o["id"], "name": "Linux"})
    network = api.post("/teams", {"organization_id": o["id"], "name": "Network"})
    return {"org": o, "linux": linux, "network": network}


@pytest.fixture
def other(api):
    """A second, unrelated organization with one team."""
    o = api.post("/organizations", {"name": f"Other {uuid.uuid4().hex[:6]}"})
    return {"org": o, "team": api.post("/teams", {"organization_id": o["id"], "name": "Linux"})}


def project(api, owner: dict, name="p", path="/tmp"):
    return api.post("/projects", {"name": name, "path": path, **owner})


# --- organizations and teams --------------------------------------------------------


def test_default_organization_and_team(api, default_team):
    orgs = {o["name"]: o for o in api.get("/organizations")}
    assert default_team["organization_id"] == orgs["Default"]["id"]


def test_names(api, org, other):
    api.post("/organizations", {"name": org["org"]["name"]}, expect=409)
    api.post("/teams", {"organization_id": org["org"]["id"], "name": "Linux"}, expect=409)
    assert other["team"]["name"] == "Linux"  # the same team name in another organization
    api.patch(f"/teams/{org['linux']['id']}", {"name": None}, expect=422)
    api.patch(f"/teams/{org['linux']['id']}", {"organization_id": other["org"]["id"]}, expect=422)
    renamed = api.patch(f"/teams/{org['linux']['id']}", {"name": "Linux servers", "description": "RHEL"})
    assert renamed["name"] == "Linux servers" and renamed["organization_id"] == org["org"]["id"]
    teams = api.get(f"/teams?organization={org['org']['id']}")
    assert [t["name"] for t in teams] == ["Linux servers", "Network"]


def test_teams_need_an_organization(api):
    api.post("/teams", {"organization_id": str(uuid.uuid4()), "name": "x"}, expect=422)
    api.post("/teams", {"name": "x"}, expect=422)


def test_only_empty_teams_and_organizations_can_be_deleted(api, org, client, admin):
    project(api, {"team_id": org["network"]["id"]})
    r = client.delete(f"/api/teams/{org['network']['id']}", headers=admin)
    assert r.status_code == 409 and r.json()["detail"] == "team is not empty"
    r = client.delete(f"/api/organizations/{org['org']['id']}", headers=admin)
    assert r.status_code == 409 and r.json()["detail"] == "organization is not empty"
    api.delete(f"/teams/{org['linux']['id']}")

    empty = api.post("/organizations", {"name": f"Empty {uuid.uuid4().hex[:6]}"})
    api.delete(f"/organizations/{empty['id']}")


# --- owners ---------------------------------------------------------------------------


def test_owner_from_team_or_organization(api, org):
    by_team = project(api, {"team_id": org["linux"]["id"]})
    assert by_team["organization_id"] == org["org"]["id"] and by_team["team_id"] == org["linux"]["id"]
    by_org = project(api, {"organization_id": org["org"]["id"]})
    assert by_org["organization_id"] == org["org"]["id"] and by_org["team_id"] is None
    both = project(api, {"organization_id": org["org"]["id"], "team_id": org["network"]["id"]})
    assert both["team_id"] == org["network"]["id"]


def test_owner_rejected(api, org, other, client, admin):
    for owner in (
        {},
        {"team_id": str(uuid.uuid4())},
        {"organization_id": str(uuid.uuid4())},
        {"organization_id": other["org"]["id"], "team_id": org["linux"]["id"]},
    ):
        body = {"name": "p", "path": "/tmp", **owner}
        r = client.post("/api/projects", json=body, headers=admin)  # bypasses the test default
        assert r.status_code == 422, (owner, r.text)


def test_names_are_unique_per_owner(api, org):
    for owner in (
        {"team_id": org["linux"]["id"]},
        {"team_id": org["network"]["id"]},
        {"organization_id": org["org"]["id"]},
    ):
        api.post("/inventories", {"name": "prod", **owner})
    api.post("/inventories", {"name": "prod", "team_id": org["linux"]["id"]}, expect=409)
    api.post("/inventories", {"name": "prod", "organization_id": org["org"]["id"]}, expect=409)


def test_moving_objects_between_owners(api, org, other):
    cred = api.post(
        "/credentials", {"name": "c", "username": "u", "ssh_private_key": KEY, "team_id": org["linux"]["id"]}
    )
    moved = api.patch(f"/credentials/{cred['id']}", {"team_id": org["network"]["id"]})
    assert moved["team_id"] == org["network"]["id"]
    shared = api.patch(f"/credentials/{cred['id']}", {"team_id": None})
    assert shared["team_id"] is None and shared["organization_id"] == org["org"]["id"]
    api.patch(f"/credentials/{cred['id']}", {"team_id": other["team"]["id"]}, expect=422)
    api.patch(f"/credentials/{cred['id']}", {"organization_id": other["org"]["id"]}, expect=422)


def test_list_filters(api, org, other):
    project(api, {"team_id": org["linux"]["id"]}, name="linux-p")
    project(api, {"organization_id": org["org"]["id"]}, name="shared-p")
    project(api, {"team_id": other["team"]["id"]}, name="other-p")
    in_org = {p["name"] for p in api.get(f"/projects?organization={org['org']['id']}")}
    assert in_org == {"linux-p", "shared-p", "Glodrik built-in"}
    assert [p["name"] for p in api.get(f"/projects?team={org['linux']['id']}")] == ["linux-p"]


# --- references never cross organizations ----------------------------------------------


def test_inventory_references_stay_in_the_organization(api, org, other):
    inv = api.post("/inventories", {"name": "inv", "team_id": org["linux"]["id"]})
    foreign_cred = api.post(
        "/credentials", {"name": "c", "username": "u", "ssh_private_key": KEY, "team_id": other["team"]["id"]}
    )
    foreign_gw = api.post("/gateways", {"name": "gw", "address": "192.0.2.1", "team_id": other["team"]["id"]})
    host = {"name": "h", "address": "192.0.2.10"}
    r = api.post(f"/inventories/{inv['id']}/hosts", {**host, "credential_id": foreign_cred["id"]}, expect=422)
    assert "another organization" in r["detail"]
    api.post(f"/inventories/{inv['id']}/hosts", {**host, "gateway_id": foreign_gw["id"]}, expect=422)
    api.post(f"/inventories/{inv['id']}/groups", {"name": "g", "credential_id": foreign_cred["id"]}, expect=422)
    # Another team's or the organization's objects are fine (grants come in step 2).
    shared_gw = api.post("/gateways", {"name": "gw", "address": "192.0.2.2", "organization_id": org["org"]["id"]})
    h = api.post(f"/inventories/{inv['id']}/hosts", {**host, "gateway_id": shared_gw["id"]})
    api.patch(f"/inventories/{inv['id']}/hosts/{h['id']}", {"credential_id": foreign_cred["id"]}, expect=422)
    api.post(
        "/gateways",
        {"name": "gw2", "address": "192.0.2.3", "via_id": foreign_gw["id"], "team_id": org["network"]["id"]},
        expect=422,
    )


def test_template_references_stay_in_the_organization(api, org, other):
    team = {"team_id": org["linux"]["id"]}
    inv = api.post("/inventories", {"name": "inv", **team})
    p = project(api, team)
    foreign_inv = api.post("/inventories", {"name": "inv", "team_id": other["team"]["id"]})
    foreign_p = project(api, {"team_id": other["team"]["id"]})
    base = {
        "name": "t",
        "playbook": "site.yml",
        "limit": "all",
        "execution_environment_id": ee_for(api, inv["id"]),
        **team,
    }
    api.post("/templates", {**base, "inventory_id": foreign_inv["id"], "project_id": p["id"]}, expect=422)
    api.post("/templates", {**base, "inventory_id": inv["id"], "project_id": foreign_p["id"]}, expect=422)
    t = api.post("/templates", {**base, "inventory_id": inv["id"], "project_id": p["id"]})
    api.patch(f"/templates/{t['id']}", {"inventory_id": foreign_inv["id"]}, expect=422)
    # Moving it to the other organization only works together with references there.
    api.patch(f"/templates/{t['id']}", {"team_id": other["team"]["id"]}, expect=422)
    moved = api.patch(
        f"/templates/{t['id']}",
        {
            "team_id": other["team"]["id"],
            "inventory_id": foreign_inv["id"],
            "project_id": foreign_p["id"],
            "execution_environment_id": ee_for(api, foreign_inv["id"]),
        },
    )
    assert moved["team_id"] == other["team"]["id"]


# --- folders and templates in teams --------------------------------------------------------


@pytest.fixture
def tree(api, org):
    """Linux: Patching/Monthly with a template in each; Network: empty."""
    team = {"team_id": org["linux"]["id"]}
    inv = api.post("/inventories", {"name": "inv", "organization_id": org["org"]["id"]})
    p = project(api, {"organization_id": org["org"]["id"]})
    patching = api.post("/folders", {"name": "Patching", **team})
    monthly = api.post("/folders", {"name": "Monthly", "parent_id": patching["id"]})
    base = {
        "playbook": "site.yml",
        "limit": "all",
        "execution_environment_id": ee_for(api, inv["id"]),
        "inventory_id": inv["id"],
        "project_id": p["id"],
    }
    t1 = api.post("/templates", {"name": "Patch", "folder_id": patching["id"], **base})
    t2 = api.post("/templates", {"name": "Patch", "folder_id": monthly["id"], **base})
    top = api.post("/templates", {"name": "Top", **team, **base})
    return {**org, "patching": patching, "monthly": monthly, "t1": t1, "t2": t2, "top": top, "base": base}


def test_folders_belong_to_teams(api, tree, client, admin):
    assert tree["patching"]["team_id"] == tree["monthly"]["team_id"] == tree["linux"]["id"]
    assert tree["t2"]["team_id"] == tree["linux"]["id"]
    r = client.post("/api/folders", json={"name": "x"}, headers=admin)
    assert r.status_code == 422 and "team_id" in r.json()["detail"]
    # A parent in another team contradicts team_id.
    api.post(
        "/folders", {"name": "x", "parent_id": tree["patching"]["id"], "team_id": tree["network"]["id"]}, expect=422
    )
    # Top-level names are per team.
    api.post("/folders", {"name": "Patching", "team_id": tree["network"]["id"]})
    api.post("/folders", {"name": "Patching", "team_id": tree["linux"]["id"]}, expect=409)


def test_template_folder_must_be_in_its_team(api, tree):
    api.post(
        "/templates",
        {"name": "x", "folder_id": tree["patching"]["id"], "team_id": tree["network"]["id"], **tree["base"]},
        expect=422,
    )
    api.post("/templates", {"name": "Top", "team_id": tree["network"]["id"], **tree["base"]})  # other team: ok


def test_moving_a_folder_to_another_team_takes_its_contents(api, tree):
    moved = api.patch(f"/folders/{tree['patching']['id']}", {"team_id": tree["network"]["id"]})
    assert moved["team_id"] == tree["network"]["id"] and moved["parent_id"] is None
    assert api.get(f"/folders/{tree['monthly']['id']}")["team_id"] == tree["network"]["id"]
    for t in ("t1", "t2"):
        assert api.get(f"/templates/{tree[t]['id']}")["team_id"] == tree["network"]["id"]
    assert api.get(f"/templates/{tree['top']['id']}")["team_id"] == tree["linux"]["id"]  # not in the folder


def test_moving_a_folder_into_another_teams_folder(api, tree):
    target = api.post("/folders", {"name": "Imported", "team_id": tree["network"]["id"]})
    moved = api.patch(f"/folders/{tree['monthly']['id']}", {"parent_id": target["id"]})
    assert moved["team_id"] == tree["network"]["id"] and moved["path"] == ["Imported", "Monthly"]
    assert api.get(f"/templates/{tree['t2']['id']}")["team_id"] == tree["network"]["id"]
    assert api.get(f"/templates/{tree['t1']['id']}")["team_id"] == tree["linux"]["id"]


def test_folders_dont_move_across_organizations(api, tree, other):
    api.patch(f"/folders/{tree['patching']['id']}", {"team_id": other["team"]["id"]}, expect=422)
    api.patch(f"/folders/{tree['patching']['id']}", {"team_id": None}, expect=422)


def test_renaming_keeps_the_place(api, tree):
    renamed = api.patch(f"/folders/{tree['monthly']['id']}", {"name": "Weekly"})
    assert renamed["parent_id"] == tree["patching"]["id"] and renamed["team_id"] == tree["linux"]["id"]
    same = api.patch(f"/folders/{tree['monthly']['id']}", {"team_id": tree["linux"]["id"]})
    assert same["parent_id"] == tree["patching"]["id"]  # same team: stays where it is


def test_moving_templates(api, tree):
    clash = api.patch(f"/templates/{tree['t1']['id']}", {"folder_id": tree["monthly"]["id"]}, expect=409)
    assert clash["detail"] == "name already exists"  # a "Patch" is there already
    t = tree["top"]
    other_top = api.patch(f"/templates/{t['id']}", {"team_id": tree["network"]["id"]})
    assert other_top["team_id"] == tree["network"]["id"] and other_top["folder_id"] is None
    back = api.patch(f"/templates/{t['id']}", {"folder_id": tree["monthly"]["id"]})
    assert back["team_id"] == tree["linux"]["id"] and back["folder_path"] == ["Patching", "Monthly"]
    api.patch(
        f"/templates/{t['id']}", {"folder_id": tree["monthly"]["id"], "team_id": tree["network"]["id"]}, expect=422
    )
    top = api.patch(f"/templates/{t['id']}", {"folder_id": None})
    assert top["team_id"] == tree["linux"]["id"] and top["folder_id"] is None


def test_folder_and_template_filters(api, tree):
    linux = {f["name"] for f in api.get(f"/folders?team={tree['linux']['id']}")}
    assert linux == {"Patching", "Monthly"}
    assert api.get(f"/folders?team={tree['network']['id']}") == []
    assert len(api.get(f"/folders?organization={tree['org']['id']}")) == 2
    top = api.get(f"/templates?folder=top&team={tree['linux']['id']}")
    assert [t["name"] for t in top] == ["Run commands", "Top"]
    assert len(api.get(f"/templates?organization={tree['org']['id']}")) == 5  # with each team's Run commands
    assert [t["name"] for t in api.get(f"/templates?team={tree['network']['id']}")] == ["Run commands"]


# --- jobs ------------------------------------------------------------------------------


def test_jobs_belong_to_the_templates_team(api, setup, database_url, default_team):
    job = api.post(f"/templates/{setup['template']['id']}/launch", {})
    assert job["team_id"] == default_team["id"] and job["organization_id"] == default_team["organization_id"]
    assert job["id"] in {j["id"] for j in api.get(f"/jobs?team={default_team['id']}")}
    assert job["id"] not in {j["id"] for j in api.get(f"/jobs?team={uuid.uuid4()}")}
    engine = create_engine(database_url)
    with engine.connect() as c:
        row = c.execute(text("SELECT organization_id, team_id FROM stats.jobs WHERE id = :id"), {"id": job["id"]}).one()
        assert str(row.team_id) == default_team["id"]
        names = c.execute(text("SELECT name FROM stats.teams WHERE id = :id"), {"id": default_team["id"]}).scalar()
        assert names == "Default"
    engine.dispose()


def test_summaries_and_histories(api, org):
    """The organization's and a team's Details: what they hold, and their recent changes; a group's roles."""
    o, linux = org["org"], org["linux"]
    project(api, {"team_id": linux["id"]})
    project(api, {"organization_id": o["id"]}, name="shared")
    api.post("/folders", {"team_id": linux["id"], "name": "web"})
    summary = api.get(f"/organizations/{o['id']}/summary")
    assert (summary["teams"], summary["projects"], summary["folders"], summary["groups"]) == (2, 3, 1, 0)
    team = api.get(f"/teams/{linux['id']}/summary")
    assert (team["projects"], team["folders"], team["teams"]) == (1, 1, None)
    api.patch(f"/teams/{linux['id']}", {"description": "the Linux people"})
    assert api.get(f"/teams/{linux['id']}/history")["items"][0]["action"] == "team.updated"
    api.patch(f"/organizations/{o['id']}", {"description": "ours"})
    assert api.get(f"/organizations/{o['id']}/history")["items"][0]["action"] == "organization.updated"
    group = api.post("/groups", {"organization_id": o["id"], "name": "ops"})
    api.post("/grants", {"group_id": group["id"], "role": "operator", "scope_type": "team", "scope_id": linux["id"]})
    roles = api.get(f"/groups/{group['id']}/grants")
    assert [(r["scope_type"], r["scope_name"], r["role"]) for r in roles] == [("team", "Linux", "operator")]
    assert api.get(f"/organizations/{o['id']}/history?topic=access")["items"] == []
    assert api.get(f"/teams/{linux['id']}/history?topic=access")["items"][0]["object_type"] == "grant"
    assert api.get(f"/groups/{group['id']}/history")["items"][-1]["action"] == "user_group.created"


def test_members(api, org, database_url):
    """The Members tab: who is in the organization through its groups or roles of their own, removing them, and
    the users list naming each one's organizations."""
    o, linux = org["org"], org["linux"]
    n = uuid.uuid4().hex[:6]
    ann = api.post("/users", {"username": f"ann-{n}", "password": "a long password!", "name": "Ann"})
    bob = api.post("/users", {"username": f"bob-{n}", "password": "a long password!"})
    api.post("/users", {"username": f"eve-{n}", "password": "a long password!"})  # not a member
    ops = api.post("/groups", {"organization_id": o["id"], "name": "ops"})
    api.post(f"/groups/{ops['id']}/members", {"username": ann["username"]})
    api.post("/grants", {"username": ann["username"], "role": "admin", "scope_type": "team", "scope_id": linux["id"]})
    api.post(
        "/grants", {"username": bob["username"], "role": "viewer", "scope_type": "organization", "scope_id": o["id"]}
    )
    members = {x["username"]: x for x in api.get(f"/organizations/{o['id']}/members")}
    assert set(members) == {ann["username"], bob["username"]}
    assert [(g["name"], g["source"]) for g in members[ann["username"]]["groups"]] == [("ops", "local")]
    assert [(r["scope_name"], r["role"]) for r in members[ann["username"]]["roles"]] == [("Linux", "admin")]
    assert members[bob["username"]]["roles"][0]["scope_type"] == "organization"
    users = {u["username"]: u for u in api.get("/users")}
    assert users[ann["username"]]["organizations"] == [o["name"]]
    assert users[f"eve-{n}"]["organizations"] == []

    api.delete(f"/organizations/{o['id']}/members/{ann['id']}")
    assert {x["username"] for x in api.get(f"/organizations/{o['id']}/members")} == {bob["username"]}
    assert api.get(f"/groups/{ops['id']}/members") == []
    api.delete(f"/organizations/{o['id']}/members/{ann['id']}", expect=404)

    # A member through the directory stays: the next sign-in would put them back.
    engine = create_engine(database_url)
    with engine.begin() as c:
        c.execute(
            text("INSERT INTO user_group_members (user_group_id, user_id, source) VALUES (:g, :u, 'oidc')"),
            {"g": ops["id"], "u": bob["id"]},
        )
    engine.dispose()
    api.delete(f"/organizations/{o['id']}/members/{bob['id']}", expect=409)


def test_a_reference_wrong_from_before_doesnt_block_others(api, org, database_url):
    """References set before they had to stay with their owner (2026-11-28): a team's Galaxy credential among the
    organization's servers. Changing the organization's default machine credential still works; adding it to the
    Galaxy servers again is refused."""
    o, linux = org["org"], org["linux"]
    galaxy = api.post(
        "/credentials",
        {"name": "galaxy", "kind": "galaxy", "url": "https://galaxy.ansible.com/", "team_id": linux["id"]},
    )
    machine = api.post(
        "/credentials", {"name": "machine", "username": "deploy", "password": "x", "organization_id": o["id"]}
    )
    engine = create_engine(database_url)
    with engine.begin() as c:
        c.execute(
            text("UPDATE organizations SET galaxy_credential_ids = CAST(:ids AS jsonb) WHERE id = :id"),
            {"ids": f'["{galaxy["id"]}"]', "id": o["id"]},
        )
    engine.dispose()
    out = api.patch(f"/organizations/{o['id']}", {"default_credential_id": machine["id"]})
    assert out["default_credential_id"] == machine["id"]
    # Kept while it stays as it is; taken out, it can't be added again, and the refusal says why, a line each.
    api.patch(f"/organizations/{o['id']}", {"galaxy_credential_ids": [galaxy["id"]]})
    # Another of the servers moved to the organization: only that one is checked.
    published = api.post(
        "/credentials",
        {"name": "published", "kind": "galaxy", "url": "https://hub.corp/api/galaxy/", "team_id": linux["id"]},
    )
    engine = create_engine(database_url)
    with engine.begin() as c:
        c.execute(
            text("UPDATE organizations SET galaxy_credential_ids = CAST(:ids AS jsonb) WHERE id = :id"),
            {"ids": f'["{galaxy["id"]}", "{published["id"]}"]', "id": o["id"]},
        )
    engine.dispose()
    api.patch(f"/credentials/{published['id']}", {"team_id": None})
    # Moved back to a team: refused, naming what holds it.
    refused = api.patch(f"/credentials/{published['id']}", {"team_id": linux["id"]}, expect=422)
    assert refused["detail"] == (
        "Can't save credential published, because:\n- credential published belongs to team "
        f"Linux and isn't shared with the whole organization (organization {o['name']}'s "
        "Galaxy servers)"
    )
    api.patch(f"/organizations/{o['id']}", {"galaxy_credential_ids": []})
    refused = api.patch(f"/organizations/{o['id']}", {"galaxy_credential_ids": [galaxy["id"]]}, expect=422)
    assert refused["detail"] == (
        f"Can't save organization {o['name']}, because:\n- credential galaxy belongs to team "
        "Linux and isn't shared with the whole organization"
    )
