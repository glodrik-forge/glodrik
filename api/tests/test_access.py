# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Groups, grants and what each role may do (access.py, step 2 of permissions)."""

from __future__ import annotations

import uuid

import pytest

from conftest import sign_in
from test_resources import api  # noqa: F401 - fixture

PASSWORD = "a long password!"
KEY = "-----BEGIN OPENSSH PRIVATE KEY-----\nx\n-----END OPENSSH PRIVATE KEY-----\n"


class As:
    """API calls as one user; returns (status, body)."""

    def __init__(self, client, headers):
        self.client, self.headers = client, headers

    def __call__(self, method, path, body=None):
        r = self.client.request(method, f"/api{path}", headers=self.headers, json=body)
        return r.status_code, (r.json() if r.content else None)

    def get(self, path):
        code, body = self("GET", path)
        assert code == 200, (path, code, body)
        return body


@pytest.fixture
def world(api, client):
    """Organization "Acme" with teams Linux and Network, each with inventory, project, credential,
    folders and templates; an organization-owned gateway and inventory; groups; users; and a second
    organization. Returns ids and an As() per user."""
    n = uuid.uuid4().hex[:6]
    org = api.post("/organizations", {"name": f"Acme {n}"})
    o = org["id"]
    linux = api.post("/teams", {"organization_id": o, "name": "Linux"})
    network = api.post("/teams", {"organization_id": o, "name": "Network"})
    w = {"org": o, "linux": linux["id"], "network": network["id"]}
    for team in ("linux", "network"):
        t = {"team_id": w[team]}
        w[f"{team}_inv"] = api.post("/inventories", {"name": "inv", **t})["id"]
        api.post(f"/inventories/{w[f'{team}_inv']}/hosts", {"name": f"{team}1", "address": "192.0.2.1"})
        w[f"{team}_proj"] = api.post("/projects", {"name": "proj", "path": "/tmp", **t})["id"]
        w[f"{team}_cred"] = api.post("/credentials", {"name": "cred", "username": "u", "ssh_private_key": KEY, **t})[
            "id"
        ]
    w["shared_gw"] = api.post("/gateways", {"name": "gw", "address": "192.0.2.9", "organization_id": o})["id"]
    w["shared_inv"] = api.post("/inventories", {"name": "shared", "organization_id": o})["id"]
    w["ee"] = api.post("/execution-environments", {"name": "ee", "image": "ee:latest", "organization_id": o})["id"]
    patching = api.post("/folders", {"name": "Patching", "team_id": w["linux"]})
    monthly = api.post("/folders", {"name": "Monthly", "parent_id": patching["id"]})
    other_folder = api.post("/folders", {"name": "Hardening", "team_id": w["linux"]})
    w.update(patching=patching["id"], monthly=monthly["id"], hardening=other_folder["id"])

    def template(name, place, team):
        return api.post(
            "/templates",
            {
                "name": name,
                **place,
                "project_id": w[f"{team}_proj"],
                "inventory_id": w[f"{team}_inv"],
                "playbook": "site.yml",
                "limit": "all",
                "execution_environment_id": w["ee"],
            },
        )["id"]

    w["t_top"] = template("Top", {"team_id": w["linux"]}, "linux")
    w["t_patch"] = template("Patch", {"folder_id": w["patching"]}, "linux")
    w["t_monthly"] = template("Monthly", {"folder_id": w["monthly"]}, "linux")
    w["t_harden"] = template("Harden", {"folder_id": w["hardening"]}, "linux")
    w["t_net"] = template("Switches", {"team_id": w["network"]}, "network")

    groups = {
        name: api.post("/groups", {"organization_id": o, "name": name})["id"]
        for name in ("linux-ro", "linux-op", "linux-rw", "linux-admins", "net-rw", "auditors", "patchers")
    }
    w["groups"] = groups
    grants = [
        ("linux-ro", "viewer", "team", w["linux"]),
        ("linux-op", "operator", "team", w["linux"]),
        ("linux-rw", "editor", "team", w["linux"]),
        ("linux-admins", "admin", "team", w["linux"]),
        ("net-rw", "editor", "team", w["network"]),
        ("auditors", "viewer", "organization", o),
        ("patchers", "editor", "folder", w["patching"]),
    ]
    for group, role, kind, scope in grants:
        api.post("/grants", {"group_id": groups[group], "role": role, "scope_type": kind, "scope_id": scope})

    users = {}
    for name, group in (
        ("ro", "linux-ro"),
        ("op", "linux-op"),
        ("rw", "linux-rw"),
        ("ladmin", "linux-admins"),
        ("netrw", "net-rw"),
        ("auditor", "auditors"),
        ("patcher", "patchers"),
        ("outsider", None),
    ):
        username = f"{name}-{n}"
        api.post("/users", {"username": username, "password": PASSWORD})
        if group:
            api.post(f"/groups/{groups[group]}/members", {"username": username})
        users[name] = As(client, sign_in(client, username, PASSWORD))
        users[name].username = username
    w["as"] = users
    other = api.post("/organizations", {"name": f"Other {n}"})
    w["other_org"] = other["id"]
    w["other_team"] = api.post("/teams", {"organization_id": other["id"], "name": "Linux"})["id"]
    return w


# --- seeing --------------------------------------------------------------------------------


def names(items):
    return sorted(i["name"] for i in items)


def test_viewers_see_their_team(world):
    ro = world["as"]["ro"]
    assert names(ro.get("/teams")) == ["Linux"]
    assert names(ro.get(f"/templates?organization={world['org']}")) == [
        "Harden",
        "Monthly",
        "Patch",
        "Run commands",
        "Top",
    ]
    assert names(ro.get("/folders")) == ["Hardening", "Monthly", "Patching"]
    assert names(ro.get("/inventories")) == ["inv", "shared"]  # the team's, and the organization's
    assert ro.get("/gateways")[0]["access"] == ["use", "view"]  # organization-owned: members may use
    assert names(ro.get("/organizations")) == [n for n in names(ro.get("/organizations"))]
    assert len(ro.get("/organizations")) == 1
    code, _ = ro("GET", f"/templates/{world['t_net']}")
    assert code == 404  # another team's: not even there
    assert ro("GET", f"/teams/{world['network']}")[0] == 404
    assert ro.get(f"/templates/{world['t_top']}")["access"] == ["view"]


def test_auditors_see_the_whole_organization_but_change_nothing(world):
    auditor = world["as"]["auditor"]
    assert names(auditor.get("/teams")) == ["Linux", "Network"]
    assert len(auditor.get(f"/templates?organization={world['org']}")) == 7  # with the teams' Run commands
    assert auditor("POST", f"/templates/{world['t_net']}/launch", {})[0] == 403
    assert auditor("PATCH", f"/templates/{world['t_net']}", {"name": "x"})[0] == 403
    assert auditor("POST", "/folders", {"name": "x", "team_id": world["network"]})[0] == 403


def test_outsiders_see_nothing(world):
    outsider = world["as"]["outsider"]
    for path in (
        "/organizations",
        "/teams",
        "/templates",
        "/folders",
        "/inventories",
        "/gateways",
        "/jobs",
        f"/groups?organization={world['org']}",
    ):
        assert outsider.get(path) == [], path
    assert outsider("GET", f"/inventories/{world['shared_inv']}")[0] == 404
    assert outsider("GET", f"/grants?scope_type=team&scope_id={world['linux']}")[0] == 404


def test_folder_grants_cover_their_subtree_only(world):
    patcher = world["as"]["patcher"]
    assert names(patcher.get("/teams")) == ["Linux"]  # to navigate there
    assert patcher.get(f"/teams/{world['linux']}")["access"] == []  # but no role on the team itself
    assert names(patcher.get("/folders")) == ["Monthly", "Patching"]
    assert names(patcher.get(f"/templates?organization={world['org']}")) == ["Monthly", "Patch"]
    assert patcher("GET", f"/templates/{world['t_harden']}")[0] == 404
    code, _ = patcher("POST", "/folders", {"name": "Weekly", "parent_id": world["patching"]})
    assert code == 201
    assert patcher("POST", "/folders", {"name": "x", "team_id": world["linux"]})[0] == 403  # team top level
    assert patcher("PATCH", f"/folders/{world['monthly']}", {"parent_id": world["hardening"]})[0] == 404
    assert patcher("GET", f"/grants?scope_type=team&scope_id={world['linux']}")[0] == 403


# --- running and editing ---------------------------------------------------------------------


def test_launching_needs_operator(world):
    ro, op = world["as"]["ro"], world["as"]["op"]
    assert ro("POST", f"/templates/{world['t_top']}/launch", {})[0] == 403
    code, job = op("POST", f"/templates/{world['t_top']}/launch", {})
    assert code == 201 and job["launched_by"] == op.username
    # Operators launch without use on what's behind the template, and can't change it.
    assert op.get(f"/inventories/{world['linux_inv']}")["access"] == ["run", "view"]
    assert op("PATCH", f"/templates/{world['t_top']}", {"limit": "x"})[0] == 403
    # The job shows for the team's viewers, not for others.
    assert ro.get(f"/jobs/{job['id']}")["id"] == job["id"]
    assert job["id"] in {j["id"] for j in ro.get("/jobs")}
    assert world["as"]["netrw"]("GET", f"/jobs/{job['id']}")[0] == 404
    assert job["id"] not in {j["id"] for j in world["as"]["netrw"].get("/jobs")}
    assert ro("GET", f"/jobs/{job['id']}/events")[0] == 200


def test_editors_create_in_their_team_with_what_they_may_use(world):
    rw = world["as"]["rw"]
    base = {
        "name": "New",
        "team_id": world["linux"],
        "playbook": "x.yml",
        "limit": "all",
        "execution_environment_id": world["ee"],
        "project_id": world["linux_proj"],
    }
    code, t = rw("POST", "/templates", {**base, "inventory_id": world["linux_inv"]})
    assert code == 201 and t["access"] == ["edit", "run", "use", "view"]
    code, _ = rw("POST", "/templates", {**base, "name": "Shared", "inventory_id": world["shared_inv"]})
    assert code == 201  # the organization's inventory: every member may use it
    code, body = rw("POST", "/templates", {**base, "name": "Net", "inventory_id": world["network_inv"]})
    assert code == 422 and body["detail"] == "inventory_id: not found"  # the network team's: invisible
    assert rw("POST", "/templates", {**base, "team_id": world["network"], "inventory_id": world["linux_inv"]})[0] == 404
    # Hosts need use on their credential and gateway.
    host = {"name": "h2", "address": "192.0.2.2"}
    assert (
        rw(
            "POST",
            f"/inventories/{world['linux_inv']}/hosts",
            {**host, "credential_id": world["linux_cred"], "gateway_id": world["shared_gw"]},
        )[0]
        == 201
    )
    assert (
        rw(
            "POST",
            f"/inventories/{world['linux_inv']}/hosts",
            {**host, "name": "h3", "credential_id": world["network_cred"]},
        )[0]
        == 422
    )
    # Creating owned objects: in the team yes, for the organization no.
    assert rw("POST", "/projects", {"name": "p2", "path": "/tmp", "team_id": world["linux"]})[0] == 201
    assert rw("POST", "/projects", {"name": "p3", "path": "/tmp", "organization_id": world["org"]})[0] == 403
    assert rw("PATCH", f"/gateways/{world['shared_gw']}", {"port": 2200})[0] == 403


def test_references_stay_with_their_owner(world, api):
    """A team's template may use another team's project only once it's shared with the team: not even a system
    admin links it otherwise. Unsharing it while it's used is refused."""
    body = {
        "name": "Mixed",
        "team_id": world["linux"],
        "playbook": "x.yml",
        "limit": "all",
        "execution_environment_id": world["ee"],
        "project_id": world["network_proj"],
        "inventory_id": world["linux_inv"],
    }
    refused = api.post("/templates", body, expect=422)
    assert "isn't shared with team" in str(refused)
    share = api.post(
        "/grants",
        {"grantee_team_id": world["linux"], "role": "use", "scope_type": "project", "scope_id": world["network_proj"]},
    )
    assert (share["grantee_team_id"], share["grantee_team_name"]) == (world["linux"], "Linux")
    t = api.post("/templates", body)
    rw = world["as"]["rw"]  # the Linux editors: use on it through their team
    assert rw("PATCH", f"/templates/{t['id']}", {"limit": "linux1"})[0] == 200
    api.delete(f"/grants/{share['id']}", expect=422)  # Mixed uses it
    assert rw("PATCH", f"/templates/{t['id']}", {"project_id": world["linux_proj"]})[0] == 200
    api.delete(f"/grants/{share['id']}", expect=204)
    assert rw("PATCH", f"/templates/{t['id']}", {"project_id": world["network_proj"]})[0] in (404, 422)
    # Moving the template to a team it isn't shared with: refused while it uses the Linux team's inventory.
    api.patch(f"/templates/{t['id']}", {"team_id": world["network"]}, expect=422)


def test_sharing_with_a_team(world, api):
    """The network team shares its credential with the Linux team: its people may use it in the team's things.
    A grant to the Linux editors alone doesn't let the Linux team's inventory refer to it."""
    rw = world["as"]["rw"]
    host = {"name": "h4", "address": "192.0.2.4", "credential_id": world["network_cred"]}
    assert rw("GET", f"/credentials/{world['network_cred']}")[0] == 404
    api.post(
        "/grants",
        {
            "group_id": world["groups"]["linux-rw"],
            "role": "use",
            "scope_type": "credential",
            "scope_id": world["network_cred"],
        },
    )
    assert rw("POST", f"/inventories/{world['linux_inv']}/hosts", host)[0] == 422
    for bad in ({"role": "editor"}, {"scope_type": "template", "scope_id": world["t_top"]}):
        api.post(
            "/grants",
            {
                "grantee_team_id": world["linux"],
                "role": "use",
                "scope_type": "credential",
                "scope_id": world["network_cred"],
                **bad,
            },
            expect=422,
        )
    api.post(
        "/grants",
        {
            "grantee_team_id": world["network"],
            "role": "use",
            "scope_type": "credential",
            "scope_id": world["network_cred"],
        },
        expect=422,
    )  # its own team
    api.post(
        "/grants",
        {
            "grantee_team_id": world["linux"],
            "role": "use",
            "scope_type": "credential",
            "scope_id": world["network_cred"],
        },
    )
    cred = rw.get(f"/credentials/{world['network_cred']}")
    assert cred["access"] == ["use", "view"] and "ssh_private_key" not in cred
    assert cred["shared_team_ids"] == [world["linux"]]  # for the forms' pickers
    assert rw("POST", f"/inventories/{world['linux_inv']}/hosts", host)[0] == 201
    assert rw("PATCH", f"/credentials/{world['network_cred']}", {"username": "x"})[0] == 403  # use isn't manage


def test_moving_needs_edit_on_both_sides(world):
    rw, netrw = world["as"]["rw"], world["as"]["netrw"]
    assert rw("PATCH", f"/templates/{world['t_top']}", {"team_id": world["network"]})[0] == 404
    assert rw("PATCH", f"/folders/{world['hardening']}", {"parent_id": world["patching"]})[0] == 200
    assert netrw("PATCH", f"/projects/{world['network_proj']}", {"team_id": world["linux"]})[0] == 404
    assert rw("PATCH", f"/projects/{world['linux_proj']}", {"team_id": None})[0] == 403  # to the organization


# --- managing grants, groups and teams ---------------------------------------------------------


def test_team_admins_grant_within_their_team(world):
    ladmin = world["as"]["ladmin"]
    code, g = ladmin(
        "POST",
        "/grants",
        {
            "username": world["as"]["outsider"].username,
            "role": "viewer",
            "scope_type": "folder",
            "scope_id": world["hardening"],
        },
    )
    assert code == 201 and g["scope_type"] == "folder" and g["user_id"]
    assert names(world["as"]["outsider"].get("/folders")) == ["Hardening"]
    assert world["as"]["outsider"].get("/organizations")[0]["id"] == world["org"]  # now a member
    # Not on the organization, nor another team.
    assert (
        ladmin(
            "POST",
            "/grants",
            {
                "group_id": world["groups"]["auditors"],
                "role": "viewer",
                "scope_type": "organization",
                "scope_id": world["org"],
            },
        )[0]
        == 403
    )
    assert (
        ladmin(
            "POST",
            "/grants",
            {
                "group_id": world["groups"]["auditors"],
                "role": "viewer",
                "scope_type": "team",
                "scope_id": world["network"],
            },
        )[0]
        == 404
    )
    # Team admins don't manage groups or teams.
    assert ladmin("POST", f"/groups/{world['groups']['linux-ro']}/members", {"username": "x"})[0] == 403
    assert ladmin("POST", "/teams", {"organization_id": world["org"], "name": "x"})[0] == 403
    assert ladmin("PATCH", f"/teams/{world['linux']}", {"description": "Linux servers"})[0] == 200
    code, _ = ladmin("DELETE", f"/grants/{g['id']}")
    assert code == 204 and world["as"]["outsider"].get("/folders") == []


def test_grants_list_and_inheritance(world):
    ro = world["as"]["ro"]
    direct = ro.get(f"/grants?scope_type=folder&scope_id={world['monthly']}")
    assert direct == []
    everything = ro.get(f"/grants?scope_type=folder&scope_id={world['monthly']}&inherited=true")
    found = {(g["group_name"], g["role"], g["scope_type"], g["inherited"]) for g in everything}
    assert ("patchers", "editor", "folder", True) in found
    assert ("linux-ro", "viewer", "team", True) in found and ("auditors", "viewer", "organization", True) in found
    assert all(g["group_name"] != "net-rw" for g in everything)
    # Names for the permissions view: the scope a role comes from, and a group's member count.
    patchers = next(g for g in everything if g["group_name"] == "patchers")
    assert patchers["scope_name"] and isinstance(patchers["group_member_count"], int)
    assert patchers["user_display_name"] is None
    # System admins have every role without a grant: listed as inherited admins, not with the direct grants.
    admins = [g for g in everything if g["scope_type"] == "system"]
    assert admins and all(g["role"] == "admin" and g["inherited"] and g["username"] for g in admins)
    assert not any(g["scope_type"] == "system" for g in direct)


def test_grant_rules(world, api):
    g = {"role": "viewer", "scope_type": "team", "scope_id": world["linux"]}
    other_group = api.post("/groups", {"organization_id": world["other_org"], "name": "x"})
    r = api.post("/grants", {**g, "group_id": other_group["id"]}, expect=422)
    assert "organization" in r["detail"]
    api.post("/grants", {**g, "group_id": world["groups"]["linux-ro"]}, expect=409)  # already there
    api.post("/grants", {**g, "username": "nobody-here"}, expect=422)
    api.post("/grants", {**g, "group_id": world["groups"]["auditors"], "username": "x"}, expect=422)
    api.post("/grants", {**g, "role": "owner", "group_id": world["groups"]["auditors"]}, expect=422)


def test_organization_admins_manage_teams_and_groups(world, api):
    boss = api.post("/users", {"username": f"boss-{uuid.uuid4().hex[:6]}", "password": PASSWORD})
    api.post(
        "/grants", {"user_id": boss["id"], "role": "admin", "scope_type": "organization", "scope_id": world["org"]}
    )
    from conftest import sign_in as login

    b = As(world["as"]["ro"].client, login(world["as"]["ro"].client, boss["username"], PASSWORD))
    code, team = b("POST", "/teams", {"organization_id": world["org"], "name": "Windows"})
    assert code == 201 and team["access"] == ["admin", "edit", "run", "test", "use", "view"]
    code, group = b("POST", "/groups", {"organization_id": world["org"], "name": "win-rw"})
    assert code == 201
    assert b("POST", f"/groups/{group['id']}/members", {"username": world["as"]["op"].username})[0] == 201
    assert (
        b("POST", "/grants", {"group_id": group["id"], "role": "editor", "scope_type": "team", "scope_id": team["id"]})[
            0
        ]
        == 201
    )
    assert "Windows" in names(world["as"]["op"].get("/teams"))  # membership counts at once
    assert b("POST", "/teams", {"organization_id": world["other_org"], "name": "x"})[0] == 404
    assert b("POST", "/organizations", {"name": "x"})[0] == 403  # system admins only
    assert b("GET", "/users")[0] == 403
    assert b("DELETE", f"/groups/{group['id']}/members/{boss['id']}")[0] == 204  # not a member: no-op
    assert b("DELETE", f"/teams/{team['id']}")[0] == 204


def test_removing_a_member_takes_access_away(world, api):
    ro = world["as"]["ro"]
    user_id = next(m["user_id"] for m in api.get(f"/groups/{world['groups']['linux-ro']}/members"))
    api.delete(f"/groups/{world['groups']['linux-ro']}/members/{user_id}")
    assert ro.get("/teams") == [] and ro.get("/organizations") == []


def test_deleting_a_scope_deletes_its_grants(world, api):
    api.delete(f"/templates/{world['t_patch']}")
    api.delete(f"/templates/{world['t_monthly']}")
    api.delete(f"/folders/{world['monthly']}")
    api.delete(f"/folders/{world['patching']}")
    assert world["as"]["patcher"].get("/teams") == []
    grants = api.get(f"/grants?scope_type=organization&scope_id={world['org']}")
    assert [g["group_name"] for g in grants] == ["auditors"]


def test_seeing_isnt_using(world, api):
    """Viewers of another team see its objects but can't attach them; use is its own capability."""
    rw = world["as"]["rw"]
    api.post(
        "/grants",
        {"group_id": world["groups"]["linux-rw"], "role": "viewer", "scope_type": "team", "scope_id": world["network"]},
    )
    assert rw.get(f"/inventories/{world['network_inv']}")["access"] == ["view"]
    code, body = rw(
        "POST",
        "/templates",
        {
            "name": "Net",
            "team_id": world["linux"],
            "playbook": "x.yml",
            "limit": "all",
            "execution_environment_id": world["ee"],
            "project_id": world["linux_proj"],
            "inventory_id": world["network_inv"],
        },
    )
    assert code == 403 and "use" in body["detail"]
    code, _ = rw(
        "POST",
        f"/inventories/{world['linux_inv']}/hosts",
        {"name": "h5", "address": "192.0.2.5", "credential_id": world["network_cred"]},
    )
    assert code == 403


def test_grant_page_batch_and_candidates(world, api):
    """The grant access page: whom a team admin can find, and several grants at once, all or none."""
    ladmin, w = world["as"], world
    proj = w["linux_proj"]
    users = w["as"]
    n = users["ro"].username.split("-", 1)[1]
    # Members of the organization by part of their name; outsiders only by their exact username.
    code, found = ladmin["ladmin"]("GET", f"/grants/candidates?scope_type=project&scope_id={proj}&q={n}")
    assert code == 200
    names_found = {u["username"] for u in found}
    assert users["ro"].username in names_found and users["netrw"].username in names_found
    assert users["outsider"].username not in names_found
    code, found = ladmin["ladmin"](
        "GET", f"/grants/candidates?scope_type=project&scope_id={proj}&q={users['outsider'].username}"
    )
    assert [u["username"] for u in found] == [users["outsider"].username] and set(found[0]) == {
        "id",
        "username",
        "name",
    }
    # Without q: the first members by username, never outsiders.
    code, first = ladmin["ladmin"]("GET", f"/grants/candidates?scope_type=project&scope_id={proj}")
    assert (
        code == 200 and 0 < len(first) <= 10 and [u["username"] for u in first] == sorted(u["username"] for u in first)
    )
    assert users["outsider"].username not in {u["username"] for u in first}
    # Only admins of the scope may look.
    assert users["rw"]("GET", f"/grants/candidates?scope_type=project&scope_id={proj}&q={n}")[0] == 403

    batch = {
        "scope_type": "project",
        "scope_id": proj,
        "grants": [
            {"username": users["outsider"].username, "role": "viewer"},
            {"group_id": w["groups"]["net-rw"], "role": "use"},
        ],
    }
    code, made = ladmin["ladmin"]("POST", "/grants/batch", batch)
    assert code == 201 and {g["role"] for g in made} == {"viewer", "use"}
    counts = {g["name"]: g["member_count"] for g in api.get(f"/groups?organization={w['org']}")}
    assert counts["net-rw"] == 1 and counts["linux-ro"] == 1
    # All or none: one already has a role here, so neither of these is added.
    again = {
        **batch,
        "grants": [
            {"group_id": w["groups"]["auditors"], "role": "viewer"},
            {"username": users["outsider"].username, "role": "use"},
        ],
    }
    code, body = ladmin["ladmin"]("POST", "/grants/batch", again)
    assert code == 409, body
    direct = [g for g in api.get(f"/grants?scope_type=project&scope_id={proj}") if not g["inherited"]]
    assert {g["group_name"] or g["username"] for g in direct} == {users["outsider"].username, "net-rw"}
    code, _ = ladmin["ladmin"](
        "POST", "/grants/batch", {**batch, "grants": [{"username": "nobody-here", "role": "viewer"}]}
    )
    assert code == 422
    code, _ = ladmin["ladmin"](
        "POST",
        "/grants/batch",
        {
            **batch,
            "grants": [
                {"group_id": w["groups"]["patchers"], "role": "viewer"},
                {"group_id": w["groups"]["patchers"], "role": "use"},
            ],
        },
    )
    assert code == 422
    assert users["rw"]("POST", "/grants/batch", batch)[0] == 403
