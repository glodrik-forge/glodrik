# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Resources, validation, credential secrecy and the job spec."""

from __future__ import annotations

import sys
import uuid
from pathlib import Path

import pytest

from conftest import sign_in
from test_users import PASSWORD, make_user  # noqa: F401 - a fixture

KEY = "-----BEGIN OPENSSH PRIVATE KEY-----\nAAAA\n-----END OPENSSH PRIVATE KEY-----\n"
WORKER_SRC = Path(__file__).resolve().parents[2] / "worker" / "src"


def uid() -> str:
    return uuid.uuid4().hex[:8]


@pytest.fixture
def api(client, admin, default_team):
    class Api:
        team = default_team

        def post(self, path, json, expect=201):
            json = with_owner(path, json, default_team["id"])
            r = client.post(f"/api{path}", json=json, headers=admin)
            assert r.status_code == expect, r.text
            return r.json()

        def patch(self, path, json, expect=200):
            r = client.patch(f"/api{path}", json=json, headers=admin)
            assert r.status_code == expect, r.text
            return r.json()

        def get(self, path, expect=200):
            r = client.get(f"/api{path}", headers=admin)
            if expect is None:  # whatever it is: None if it's not there
                return r.json() if r.status_code == 200 else None
            assert r.status_code == expect, r.text
            return r.json()

        def delete(self, path, expect=204):
            r = client.delete(f"/api{path}", headers=admin)
            assert r.status_code == expect, r.text
            return r.json() if r.content else None

    return Api()


OWNED = (
    "/credentials",
    "/gateways",
    "/inventories",
    "/projects",
    "/notifiers",
    "/execution-environments",
    "/namespaces",
    "/remote-sources",
)
_EES: dict = {}


def ee_for(api, inventory_id: str, image: str = "ee:latest") -> str:
    """An execution environment of the inventory's organization (owned by it: every member may use it), for
    templates."""
    org = api.get(f"/inventories/{inventory_id}")["organization_id"]
    if (org, image) not in _EES or api.get(f"/execution-environments/{_EES[org, image]}", expect=None) is None:
        _EES[org, image] = api.post(
            "/execution-environments", {"name": f"ee-{uid()}", "organization_id": org, "image": image}
        )["id"]
    return _EES[org, image]


def with_owner(path: str, body, team_id: str):
    """Tests create objects in the "Default" team unless they say otherwise."""
    if not isinstance(body, dict) or "team_id" in body or "organization_id" in body:
        return body
    if (
        path in OWNED
        or (path == "/folders" and not body.get("parent_id"))
        or (path == "/templates" and not body.get("folder_id"))
    ):
        return {**body, "team_id": team_id}
    return body


@pytest.fixture
def setup(api, tmp_path):
    """A small inventory like the lab's: two targets behind a gateway, a delegate with a password."""
    deploy = api.post("/credentials", {"name": f"deploy-{uid()}", "username": "deploy", "ssh_private_key": KEY})
    ops = api.post(
        "/credentials",
        {"name": f"ops-{uid()}", "username": "ops", "password": "s3cret-pw", "become_password": "s3cret-pw"},
    )
    outer = api.post("/gateways", {"name": f"outer-{uid()}", "address": "10.0.0.1"})
    dmz = api.post("/gateways", {"name": f"DMZ jump host [{uid()}]", "address": "10.1.0.1", "via_id": outer["id"]})
    inv = api.post("/inventories", {"name": f"inv-{uid()}"})
    i = inv["id"]
    api.post(f"/inventories/{i}/hosts", {"name": "target9", "address": "10.2.0.21", "vars": {"location": "vienna"}})
    api.post(f"/inventories/{i}/hosts", {"name": "target8", "address": "10.2.0.22"})
    api.post(f"/inventories/{i}/hosts", {"name": "delegate", "address": "10.2.0.30", "credential_id": ops["id"]})
    api.post(
        f"/inventories/{i}/groups", {"name": "targets", "hosts": ["target9", "target8"], "credential_id": deploy["id"]}
    )
    backend = api.post(
        f"/inventories/{i}/groups",
        {"name": "backend", "hosts": ["delegate"], "children": ["targets"], "gateway_id": dmz["id"], "priority": 5},
    )
    (tmp_path / "site.yml").write_text("- hosts: all\n")
    project = api.post("/projects", {"name": f"proj-{uid()}", "path": str(tmp_path)})
    template = api.post(
        "/templates",
        {
            "name": f"tmpl-{uid()}",
            "project_id": project["id"],
            "playbook": "site.yml",
            "inventory_id": i,
            "execution_environment_id": ee_for(api, i),
            "limit": "targets",
            "delegate_hosts": ["delegate"],
            "extra_vars": {"a": 1},
            "prompts": ["extra_vars"],
        },
    )
    return dict(
        deploy=deploy, ops=ops, outer=outer, dmz=dmz, inv=inv, backend=backend, project=project, template=template
    )


# --- credentials -----------------------------------------------------------------


def test_credential_usage_and_history(api, setup):
    """Where a credential is set, as what (its details page, and why it can't be deleted); its changes."""
    ops, deploy = setup["ops"], setup["deploy"]
    api.patch(f"/templates/{setup['template']['id']}", {"credential_id": ops["id"]})
    usage = api.get(f"/credentials/{ops['id']}/usage")
    found = {(u["kind"], u["name"], u["role"]) for u in usage["uses"]}
    assert ("host", "delegate", "machine credential") in found
    assert ("template", setup["template"]["name"], "machine credential") in found and usage["hidden"] == 0
    host = next(u for u in usage["uses"] if u["kind"] == "host")
    assert host["inventory_id"] == setup["inv"]["id"]
    assert {(u["kind"], u["name"]) for u in api.get(f"/credentials/{deploy['id']}/usage")["uses"]} == {
        ("group", "targets")
    }
    api.delete(f"/credentials/{ops['id']}", expect=409)  # still set
    listed = {c["id"]: c["use_count"] for c in api.get("/credentials")}
    assert listed[ops["id"]] == 2 and listed[deploy["id"]] == 1
    api.patch(f"/credentials/{deploy['id']}", {"name": f"deploy-renamed-{uid()}"})
    history = api.get(f"/credentials/{deploy['id']}/history")["items"]
    assert [e["action"] for e in history][:2] == ["credential.updated", "credential.created"]
    assert api.get(f"/credentials/{deploy['id']}/history?topic=access")["items"] == []


def test_credential_secrets_never_returned(api, setup, client, admin):
    cred = setup["ops"]
    assert cred["has_password"] and cred["has_become_password"] and not cred["has_ssh_private_key"]
    for r in (
        client.get("/api/credentials", headers=admin),
        client.get(f"/api/credentials/{cred['id']}", headers=admin),
    ):
        assert "s3cret-pw" not in r.text and "PRIVATE KEY" not in r.text


def test_credential_stored_encrypted(setup, settings):
    from sqlalchemy import create_engine, text

    engine = create_engine(settings.database_url)
    with engine.connect() as c:
        blob = c.execute(text("select secret from credentials where id = :id"), {"id": setup["ops"]["id"]}).scalar_one()
    engine.dispose()
    assert b"s3cret-pw" not in blob and blob[:1] == b"\x01"


def test_credential_secret_update_and_clear(api, setup):
    c = setup["ops"]
    out = api.patch(f"/credentials/{c['id']}", {"ssh_private_key": KEY, "become_password": None})
    assert out["has_ssh_private_key"] and out["has_password"] and not out["has_become_password"]
    # Clearing the last way to log in is refused.
    api.patch(f"/credentials/{c['id']}", {"ssh_private_key": None, "password": None}, expect=422)


def test_credential_needs_key_or_password(api):
    api.post("/credentials", {"name": f"x-{uid()}", "username": "u"}, expect=422)
    api.post("/credentials", {"name": f"x-{uid()}", "username": "u", "ssh_private_key": "nope"}, expect=422)


def test_credential_in_use_cannot_be_deleted(api, setup):
    api.delete(f"/credentials/{setup['deploy']['id']}", expect=409)


# --- validation ------------------------------------------------------------------


@pytest.mark.parametrize("var", ["ansible_host", "ansible_user", "ansible_password", "ansible_ssh_common_args"])
def test_reserved_vars_rejected(api, setup, var):
    i = setup["inv"]["id"]
    api.post(f"/inventories/{i}/hosts", {"name": f"h{uid()}", "address": "10.9.9.9", "vars": {var: "x"}}, expect=422)


@pytest.mark.parametrize("path", ["/projects", "/inventories", "/credentials", "/gateways"])
def test_free_names(api, path, tmp_path):
    """Names as people write them, as in AAP; trimmed, without control characters."""
    name = f"[AAP] Controller: Configure AAP Controller [@main] - localhost / {uid()}"
    body = {
        "/projects": {"path": str(tmp_path)},
        "/credentials": {"username": "u", "password": "p"},
        "/gateways": {"address": "10.0.0.9"},
    }.get(path, {})
    assert api.post(path, {**body, "name": f"  {name} "})["name"] == name
    api.post(path, {**body, "name": "a\tb"}, expect=422)
    api.post(path, {**body, "name": " "}, expect=422)
    api.post(path, {**body, "name": "x" * 128}, expect=422)


@pytest.mark.parametrize("name", ["a b", "*", "glodrik-gw-x", "-oProxyCommand=x"])
def test_bad_host_names_rejected(api, setup, name):
    api.post(f"/inventories/{setup['inv']['id']}/hosts", {"name": name, "address": "10.9.9.9"}, expect=422)


def test_unknown_references_rejected(api, setup):
    i = setup["inv"]["id"]
    api.post(
        f"/inventories/{i}/hosts",
        {"name": f"h{uid()}", "address": "10.9.9.9", "credential_id": str(uuid.uuid4())},
        expect=422,
    )
    api.post(f"/inventories/{i}/groups", {"name": f"g{uid()}", "hosts": ["nope"]}, expect=422)
    api.patch(f"/templates/{setup['template']['id']}", {"delegate_hosts": ["nope"]}, expect=422)


def test_delegate_hosts_are_patterns(api, setup):
    """Names of hosts or groups, or Ansible patterns (resolved in the job's EE); plain names must exist."""
    t = setup["template"]["id"]
    ok = ["delegate", "backend", "all", "deleg*", "~^del", "targets:&backend", "!target8"]
    assert api.patch(f"/templates/{t}", {"delegate_hosts": ok})["delegate_hosts"] == ok
    for bad in ["nogroup", "a,b", "a b", "~(", "-x", ""]:
        api.patch(f"/templates/{t}", {"delegate_hosts": [bad]}, expect=422)


def test_group_cycle_rejected(api, setup):
    i = setup["inv"]["id"]
    targets = next(g for g in api.get(f"/inventories/{i}/groups") if g["name"] == "targets")
    api.patch(f"/inventories/{i}/groups/{targets['id']}", {"children": ["backend"]}, expect=422)


def test_gateway_loop_rejected(api, setup):
    api.patch(f"/gateways/{setup['outer']['id']}", {"via_id": setup["dmz"]["id"]}, expect=422)


def test_gateway_in_use_not_deleted(api, setup):
    """A gateway hosts, groups or other gateways connect through stays, saying why; an unused one goes."""
    for gw in (setup["outer"], setup["dmz"]):
        r = api.delete(f"/gateways/{gw['id']}", expect=409)
        assert (
            r["detail"] == "hosts, groups, inventories or other gateways connect through it, or it's in a gateway group"
        )
    spare = api.post("/gateways", {"name": f"spare-{uid()}", "address": "10.9.0.1"})
    api.delete(f"/gateways/{spare['id']}")
    api.get(f"/gateways/{spare['id']}", expect=404)


def test_duplicate_name_conflicts(api, setup):
    api.post("/inventories", {"name": setup["inv"]["name"]}, expect=409)


def test_playbook_outside_project_rejected(api, setup):
    api.patch(f"/templates/{setup['template']['id']}", {"playbook": "../x.yml"}, expect=422)


def test_needs_a_session(client, worker):
    assert client.get("/api/credentials").status_code == 401
    assert client.get("/api/credentials", headers=worker).status_code == 403


# --- jobs and the spec ---------------------------------------------------------------


def test_launch_and_spec(api, setup, client, worker, admin):
    job = api.post(f"/templates/{setup['template']['id']}/launch", {"extra_vars": {"b": 2}})
    assert job["status"] == "pending" and job["limit"] == "targets" and job["launched_by"] == "admin"
    assert job["extra_vars"] == {"a": 1, "b": 2}

    # Only the worker gets the spec.
    assert client.get(f"/api/internal/jobs/{job['id']}/spec", headers=admin).status_code == 403
    r = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker)
    assert r.status_code == 200, r.text
    spec = r.json()

    deploy, ops, dmz, outer = setup["deploy"], setup["ops"], setup["dmz"], setup["outer"]
    assert spec["job_id"] == job["id"] and spec["delegate_hosts"] == ["delegate"]
    # Credentials by id: two owners may have one of the same name.
    assert spec["credentials"][deploy["id"]]["ssh_private_key"] == KEY
    assert spec["credentials"][ops["id"]]["password"] == "s3cret-pw"
    # Gateways by id too: their names are free text (spaces don't fit an SSH host alias).
    assert spec["gateways"][dmz["id"]]["gateway"] == outer["id"]
    assert spec["gateways"][outer["id"]]["gateway"] is None
    assert spec["inventory"]["hosts"]["delegate"]["credential"] == ops["id"]
    assert spec["default_credential"] is None and spec["default_credential_from"] is None
    assert spec["scope"] == "inventory" and job["strict_scope"] is False  # connections on demand by default
    backend = spec["inventory"]["groups"]["backend"]
    assert backend["children"] == ["targets"] and backend["gateway"] == dmz["id"] and backend["priority"] == 5


def test_jobs_given_a_credential(api, setup, client, worker):
    """A job's spec records the credentials it holds: a credential's Jobs tab lists the jobs given it."""
    job = api.post(f"/templates/{setup['template']['id']}/launch", {})
    unused = api.post("/credentials", {"name": f"unused-{uid()}", "username": "nobody", "password": "pw"})
    assert api.get(f"/job-runs?credential={setup['deploy']['id']}")["total"] == 0  # recorded with the spec
    for _ in range(2):  # fetched again: recorded once
        assert client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).status_code == 200
    for cred in (setup["deploy"], setup["ops"]):
        runs = api.get(f"/job-runs?credential={cred['id']}")
        assert [r["id"] for r in runs["items"]] == [job["id"]]
    assert api.get(f"/job-runs?credential={unused['id']}")["total"] == 0
    api.get(f"/job-runs?credential={uuid.uuid4()}", expect=404)


@pytest.mark.skipif(not WORKER_SRC.exists(), reason="worker/ not checked out next to api/")
def test_spec_accepted_by_worker(api, setup, client, worker):
    job = api.post(f"/templates/{setup['template']['id']}/launch", {})
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    sys.path.insert(0, str(WORKER_SRC))
    try:
        from glodrik_worker.spec import parse, resolve
    finally:
        sys.path.remove(str(WORKER_SRC))
    parsed = parse(spec)
    cred, gw = resolve(parsed, "target9")
    assert cred.name == setup["deploy"]["id"] and gw.name == setup["dmz"]["id"]


def test_strict_scope(api, setup, client, worker):
    """A template's strict scope goes to its jobs: only the matched hosts and declared delegates."""
    t = setup["template"]
    assert api.patch(f"/templates/{t['id']}", {"strict_scope": True})["strict_scope"] is True
    job = api.post(f"/templates/{t['id']}/launch", {})
    assert job["strict_scope"] is True
    assert client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()["scope"] == "strict"
    api.patch(f"/templates/{t['id']}", {"strict_scope": False})
    assert api.get(f"/jobs/{job['id']}")["strict_scope"] is True  # what it ran with


def test_default_credentials(api, setup, client, worker):
    """Hosts without a credential of their own or from their groups get the template's, else the team's
    default, else the organization's default; all of them machine credentials the user may use."""
    t, inv = setup["template"], setup["inv"]["id"]
    api.post(f"/inventories/{inv}/hosts", {"name": "bare", "address": "10.2.0.40"})
    team = api.get(f"/teams/{t['team_id']}")
    org_id = team["organization_id"]
    mk = lambda name: api.post("/credentials", {"name": f"{name}-{uid()}", "username": name, "ssh_private_key": KEY})  # noqa: E731
    tpl, team_cred = mk("tpl"), mk("team")
    # The organization's default is every team's: one the organization owns.
    org_cred = api.post(
        "/credentials", {"name": f"org-{uid()}", "username": "org", "ssh_private_key": KEY, "organization_id": org_id}
    )
    api.patch(f"/organizations/{org_id}", {"default_credential_id": team_cred["id"]}, expect=422)

    def spec():
        job = api.post(f"/templates/{t['id']}/launch", {})
        return client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()

    try:
        api.patch(f"/organizations/{org_id}", {"default_credential_id": org_cred["id"]})
        s = spec()
        assert (s["default_credential"], s["default_credential_from"]) == (org_cred["id"], "organization")
        assert s["credentials"][org_cred["id"]]["username"] == "org"
        assert api.get(f"/organizations/{org_id}")["default_credential_id"] == org_cred["id"]

        api.patch(f"/teams/{team['id']}", {"default_credential_id": team_cred["id"]})
        assert spec()["default_credential_from"] == "team"
        assert api.get(f"/teams/{team['id']}")["default_credential_id"] == team_cred["id"]

        assert api.patch(f"/templates/{t['id']}", {"credential_id": tpl["id"]})["credential_id"] == tpl["id"]
        s = spec()
        assert (s["default_credential"], s["default_credential_from"]) == (tpl["id"], "template")
        assert org_cred["id"] not in s["credentials"]  # only the one that applies

        # Only machine credentials, and one in use can't be deleted.
        scm = api.post("/credentials", {"name": f"git-{uid()}", "kind": "scm", "password": "t0ken"})
        for path, field in (
            (f"/templates/{t['id']}", "credential_id"),
            (f"/teams/{team['id']}", "default_credential_id"),
            (f"/organizations/{org_id}", "default_credential_id"),
        ):
            assert "machine credential" in api.patch(path, {field: scm["id"]}, expect=422)["detail"]
        api.delete(f"/credentials/{tpl['id']}", expect=409)
    finally:
        api.patch(f"/templates/{t['id']}", {"credential_id": None})
        api.patch(f"/teams/{team['id']}", {"default_credential_id": None})
        api.patch(f"/organizations/{org_id}", {"default_credential_id": None})
    assert spec()["default_credential"] is None


def test_job_survives_template_deletion(api, setup, client, worker):
    job = api.post(f"/templates/{setup['template']['id']}/launch", {})
    api.delete(f"/templates/{setup['template']['id']}")
    out = api.get(f"/jobs/{job['id']}")
    assert out["template_id"] is None and out["template_name"] == setup["template"]["name"]
    assert client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).status_code == 409


def test_inventories_count_hosts_and_groups(api, setup):
    inv = setup["inv"]
    assert api.get(f"/inventories/{inv['id']}")["host_count"] == 3
    listed = next(i for i in api.get(f"/inventories?organization={inv['organization_id']}") if i["id"] == inv["id"])
    assert (listed["host_count"], listed["group_count"]) == (3, 2)
    empty = api.post("/inventories", {"name": f"empty-{uid()}"})
    assert (empty["host_count"], empty["group_count"]) == (0, 0)


def test_project_usage(api, setup):
    """A project's templates and inventory sources, with what each runs from it; while any uses it, it stays."""
    p, inv = setup["project"], setup["inv"]
    src = api.post(f"/inventories/{inv['id']}/sources", {"name": "git", "project_id": p["id"], "path": "hosts.yml"})
    usage = api.get(f"/projects/{p['id']}/usage")
    assert [(u["kind"], u["id"], u["path"]) for u in usage["uses"]] == [
        ("template", setup["template"]["id"], "site.yml"),
        ("inventory_source", src["id"], "hosts.yml"),
    ]
    assert usage["uses"][1]["name"] == f"{inv['name']}: git" and usage["uses"][1]["inventory_id"] == inv["id"]
    assert usage["hidden"] == 0
    api.delete(f"/projects/{p['id']}", expect=409)


def test_inventory_usage(api, setup, client, admin, make_user):  # noqa: F811
    """The templates using an inventory, as far as the user sees them; the others counted."""
    inv, t = setup["inv"], setup["template"]
    assert api.get(f"/inventories/{inv['id']}/usage") == {
        "uses": [{"id": t["id"], "name": t["name"], "playbook": "site.yml"}],
        "hidden": 0,
    }
    other = api.post("/inventories", {"name": f"unused-{uid()}"})
    assert api.get(f"/inventories/{other['id']}/usage") == {"uses": [], "hidden": 0}
    user = make_user()
    client.post(
        "/api/grants",
        headers=admin,
        json={"user_id": user["id"], "role": "viewer", "scope_type": "inventory", "scope_id": inv["id"]},
    )
    headers = sign_in(client, user["username"], PASSWORD)
    assert client.get(f"/api/inventories/{inv['id']}/usage", headers=headers).json() == {"uses": [], "hidden": 1}
    assert client.get(f"/api/inventories/{other['id']}/usage", headers=headers).status_code == 404


def test_clone_a_credential(api, setup, client):
    from glodrik_api import crypto
    from glodrik_api import models as m

    def secrets(c):
        with client.app.state.sessions() as session:
            row = session.get(m.Credential, uuid.UUID(c["id"]))
            return crypto.decrypt(client.app.state.settings.secret_key, row.id, row.secret)

    team = setup["deploy"]["team_id"]
    hub = api.post(
        "/credentials",
        {
            "name": f"hub-{uuid.uuid4().hex[:6]}",
            "team_id": team,
            "kind": "galaxy",
            "url": "https://hub.example.com/api/galaxy/content/published/",
            "password": "hubtoken",
        },
    )

    def clone(of, expect=201, **kw):
        body = {"name": f"c-{uuid.uuid4().hex[:6]}", "team_id": team, "clone_of": of["id"], "kind": of["kind"], **kw}
        return api.post("/credentials", body, expect=expect)

    # Another path of the same server: the token comes along.
    other = clone(hub, url="https://HUB.example.com/api/galaxy/content/validated/")
    assert other["id"] != hub["id"] and other["has_password"] and secrets(other) == {"password": "hubtoken"}
    assert clone(hub, url=hub["url"], password="new") and secrets(hub) == {"password": "hubtoken"}
    assert not clone(hub, url=hub["url"], password=None)["has_password"]
    # Another server, also as the token's: not with the stored token.
    for moved in (
        {"url": "https://evil.example.com/api/galaxy/content/published/"},
        {"url": "http://hub.example.com/x/"},
        {"url": "https://hub.example.com:8443/x/"},
        {"url": hub["url"], "auth_url": "https://evil.example.com/token"},
    ):
        clone(hub, expect=422, **moved)
    moved = clone(hub, url="https://evil.example.com/", password="typed")
    assert secrets(moved) == {"password": "typed"}
    # Neither another type nor another owner.
    clone(hub, expect=422, kind="netbox", url=hub["url"])
    clone(hub, expect=422, url=hub["url"], team_id=None, organization_id=hub["organization_id"])
    env = api.post(
        "/credentials",
        {
            "name": f"env-{uuid.uuid4().hex[:6]}",
            "team_id": team,
            "kind": "environment",
            "environment": [{"name": "A", "value": "1"}, {"name": "B", "value": "2"}],
        },
    )
    c = clone(env, environment=[{"name": "A"}, {"name": "B", "value": "3"}])
    assert secrets(c) == {"environment": {"A": "1", "B": "3"}}
    clone(env, expect=422, environment=[{"name": "C"}])


def test_another_server_needs_the_secrets_again(api, setup):
    team = setup["deploy"]["team_id"]

    def make(kind, **kw):
        body = {"name": f"{kind}-{uuid.uuid4().hex[:6]}", "team_id": team, "kind": kind, **kw}
        return f"/credentials/{api.post('/credentials', body)['id']}"

    hub = make("galaxy", url="https://hub.example.com/a/", password="hubtoken")
    api.patch(hub, {"url": "https://HUB.example.com/b/", "name": f"b-{uuid.uuid4().hex[:6]}"})
    for moved in (
        {"url": "https://evil.example.com/a/"},
        {"url": "http://hub.example.com/a/"},
        {"url": "https://hub.example.com:8443/a/"},
        {"auth_url": "https://evil.example.com/token"},
    ):
        api.patch(hub, moved, expect=422)
    assert api.get(hub)["url"] == "https://HUB.example.com/b/"
    api.patch(hub, {"url": "https://new.example.com/", "password": "typed"})
    api.patch(hub, {"url": "https://other.example.com/", "password": None})  # removed: nothing to send
    api.patch(hub, {"url": "https://third.example.com/"})
    api.patch(hub, {"auth_url": "https://sso.example.com/token", "password": "typed"})
    api.patch(hub, {"auth_url": None})  # one server fewer
    satellite = make("foreman", url="https://sat.example.com", username="u", password="pw")
    api.patch(satellite, {"url": "https://evil.example.com"}, expect=422)
    api.patch(satellite, {"username": "v"})
    proxy = make("proxy", url="http://proxy:3128")  # no login stored
    api.patch(proxy, {"url": "http://proxy2:3128"})


def test_clone_needs_edit(api, setup, client, admin):
    """Someone who may only use a credential can't clone it."""
    deploy = setup["deploy"]
    reader = f"u-{uuid.uuid4().hex[:6]}"
    user = api.post("/users", {"username": reader, "password": "a-long-password"})
    api.post("/grants", {"scope_type": "credential", "scope_id": deploy["id"], "role": "use", "user_id": user["id"]})
    r = client.post(
        "/api/credentials",
        json={"name": "stolen", "team_id": deploy["team_id"], "clone_of": deploy["id"], "username": "x"},
        headers=sign_in(client, reader, "a-long-password"),
    )
    assert r.status_code in (403, 404), r.text


def test_ensure_gateway(client, admin, default_team, capsys):
    """The installer registers the gateways it sets up: created once, then updated or left alone."""
    from glodrik_api.__main__ import ensure_gateway

    def mine() -> list[dict]:
        return [g for g in client.get("/api/gateways", headers=admin).json() if g["name"] == name]

    name = f"gw-{uid()}"
    ensure_gateway(name, "10.9.0.1", 2222, "Default", None)
    assert f"created gateway {name}" in capsys.readouterr().out
    [gw] = mine()
    assert (gw["team_id"], gw["address"], gw["port"]) == (None, "10.9.0.1", 2222)
    ensure_gateway(name, "10.9.0.1", 2222, "Default", None)
    assert "already set up" in capsys.readouterr().out
    ensure_gateway(name, "10.9.0.2", 2223, "Default", None)
    assert f"updated gateway {name}" in capsys.readouterr().out
    assert [(g["address"], g["port"]) for g in mine()] == [("10.9.0.2", 2223)]

    ensure_gateway(name, "10.9.0.1", 2222, "Default", "Default")
    assert f"created gateway {name}" in capsys.readouterr().out
    assert sorted(str(g["team_id"]) for g in mine()) == sorted(["None", default_team["id"]])

    for args in [("bad address!", "Default", None), ("10.9.0.1", "Nowhere", None), ("10.9.0.1", "Default", "Nobody")]:
        with pytest.raises(SystemExit):
            ensure_gateway(name, args[0], 2222, args[1], args[2])
    for g in mine():
        assert client.delete(f"/api/gateways/{g['id']}", headers=admin).status_code == 204


# --- Windows ---------------------------------------------------------------------

CLIENT_CERTIFICATE = "-----BEGIN CERTIFICATE-----\nAAAA\n-----END CERTIFICATE-----\n" + (
    "-----BEGIN PRIVATE KEY-----\nAAAA\n-----END PRIVATE KEY-----\n"  # gitleaks:allow
)


def test_windows_credentials(api):
    def make(expect=201, **body):
        return api.post("/credentials", {"name": f"win-{uid()}", "platform": "windows", **body}, expect=expect)

    plain = make(username="LAB\\ops user", password="pw")
    assert (plain["platform"], plain["username"]) == ("windows", "LAB\\ops user")
    assert not any(plain["connection"].values())
    full = make(
        username="ops@LAB.EXAMPLE.COM",
        password="pw",
        connection={"type": "winrm", "port": 5985, "protocol": "http", "auth": "kerberos", "cert_validation": False},
    )
    assert full["connection"]["auth"] == "kerberos" and full["connection"]["port"] == 5985
    path = f"/credentials/{full['id']}"
    changed = api.patch(path, {"connection": {"type": "ssh", "shell_type": "powershell"}})["connection"]
    assert {k: v for k, v in changed.items() if v is not None} == {"type": "ssh", "shell_type": "powershell"}
    cert = make(client_certificate=CLIENT_CERTIFICATE, connection={"auth": "certificate"})
    assert cert["has_client_certificate"] and cert["username"] == "" and "AAAA" not in str(cert)

    for body, why in (
        ({"password": "pw"}, "username: required"),
        ({"username": "a", "connection": {"auth": "ntlm"}, "client_certificate": CLIENT_CERTIFICATE}, "password"),
        ({"username": "a", "password": "pw", "connection": {"auth": "certificate"}}, "client_certificate: required"),
        ({"client_certificate": CLIENT_CERTIFICATE, "connection": {"type": "ssh"}}, "SSH needs"),
        ({"client_certificate": "x"}, "PEM with the certificate"),
        ({"username": "a", "password": "pw", "connection": {"auth": "magic"}}, "auth"),
        ({"username": "a", "password": "pw", "certificates": "nope"}, "not PEM certificates"),
        ({"username": 'a"b', "password": "pw"}, "username"),
    ):
        assert why in str(make(expect=422, **body)), body


def test_unix_credentials_have_a_port_only(api, setup):
    assert setup["deploy"]["platform"] == "unix"
    c = api.patch(f"/credentials/{setup['deploy']['id']}", {"connection": {"port": 2200}})
    assert c["connection"]["port"] == 2200
    body = {"name": f"x-{uid()}", "username": "u", "password": "p"}
    kerberos = {"auth": "kerberos", "domain_controllers": ["dc1.lab.test"]}
    refused = api.post(
        "/credentials",
        {**body, "platform": "windows", "password": "pw", "username": "LAB\\ops", "connection": kerberos},
        expect=422,
    )
    assert "user@domain" in str(refused)
    for more in ({"connection": {"auth": "ntlm"}}, {"client_certificate": CLIENT_CERTIFICATE}, {"username": "L\\u"}):
        api.post("/credentials", {**body, **more}, expect=422)
    token = {"name": f"x-{uid()}", "kind": "registry", "url": "https://quay.io", "username": "u", "password": "p"}
    assert "only for machine" in str(api.post("/credentials", {**token, "platform": "windows"}, expect=422))


@pytest.mark.skipif(not WORKER_SRC.exists(), reason="worker/ not checked out next to api/")
def test_windows_spec_accepted_by_worker(api, setup, client, worker):
    """What the API sends, as the worker reads it; and the gateway may forward to what the worker works out."""
    from glodrik_api import jobspec
    from glodrik_api import models as m

    hosts = f"/inventories/{setup['inv']['id']}/hosts"
    cred = api.post(
        "/credentials",
        {
            "name": f"win-{uid()}",
            "platform": "windows",
            "username": "ops",
            "password": "pw",
            "connection": {"type": "winrm", "port": 5999, "auth": "ntlm", "domain_controllers": ["dc1.lab.test"]},
        },
    )
    api.post(f"/inventories/{setup['inv']['id']}/groups", {"name": "win", "vars": {"ansible_psrp_port": 6001}})
    api.post(hosts, {"name": "w1", "address": "10.2.0.40", "credential_id": cred["id"]})
    api.post(hosts, {"name": "w2", "address": "10.2.0.41", "credential_id": cred["id"], "port": 5985})
    job = api.post(f"/templates/{setup['template']['id']}/launch", {})
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    sys.path.insert(0, str(WORKER_SRC))
    try:
        from glodrik_worker import connection
        from glodrik_worker.spec import connection_settings, parse
    finally:
        sys.path.remove(str(WORKER_SRC))
    parsed = parse(spec)
    w1, w2 = (connection_settings(parsed, h) for h in ("w1", "w2"))
    assert (w1["connection"], w1["auth"], connection.port(w1)) == ("winrm", "ntlm", 5999)
    assert connection.port(w2) == 5985 and connection.port(connection_settings(parsed, "target9")) == 22

    with client.app.state.sessions() as session:
        allowed = jobspec.allowed_destinations(session, session.get(m.Job, uuid.UUID(job["id"])))
    assert {"10.2.0.40:5999", "10.2.0.40:6001", "10.2.0.40:5986", "10.2.0.41:5985", "10.2.0.21:22"} <= allowed
    assert not {"10.2.0.41:22", "10.2.0.40:3389"} & allowed
    assert w1["domain_controllers"] == ["dc1.lab.test"]
    assert "dc1.lab.test:88" in allowed  # another host has a gateway
