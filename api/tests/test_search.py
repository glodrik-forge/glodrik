# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Search anything (search.py, docs: design/search.md): one endpoint for the UI's search dialog, over templates,
projects, inventories, hosts, credentials, execution environments and jobs, with the lists' visibility."""

from __future__ import annotations

from conftest import sign_in
from test_resources import api, ee_for, setup, uid  # noqa: F401 - fixtures
from test_users import PASSWORD, make_user  # noqa: F401 - a fixture


def find(api, q, **params):
    query = "&".join(f"{k}={v}" for k, v in {"q": q, **params}.items())
    return {g["kind"]: g for g in api.get(f"/search?{query}")["groups"]}


def names(group):
    return [h["name"] for h in group["hits"]]


def test_every_kind(api, setup):
    tok = uid()
    inv = setup["inv"]["id"]
    api.patch(f"/templates/{setup['template']['id']}", {"name": f"deploy-{tok}"})
    api.patch(f"/projects/{setup['project']['id']}", {"name": f"site-{tok}"})
    api.patch(f"/inventories/{inv}", {"description": f"the {tok} hosts"})
    host = api.post(f"/inventories/{inv}/hosts", {"name": f"web-{tok}", "address": f"web-{tok}.example.com"})
    cred = api.post("/credentials", {"name": f"key-{tok}", "username": "deploy", "password": "pw-123456"})
    env = api.post("/execution-environments", {"name": f"ee-{tok}", "image": f"quay.io/acme/{tok}:1"})
    job = api.post(f"/templates/{setup['template']['id']}/launch", {})

    found = find(api, tok, organization=api.team["organization_id"])
    assert set(found) == {"template", "project", "inventory", "host", "credential", "execution_environment", "job"}
    t = found["template"]["hits"][0]
    assert t["id"] == setup["template"]["id"] and t["detail"] == f"{api.team['name']} · site.yml"
    assert found["project"]["hits"][0]["id"] == setup["project"]["id"]
    assert found["inventory"]["hits"][0]["id"] == inv  # by its description
    h = found["host"]["hits"][0]
    assert (h["id"], h["parent_id"]) == (host["id"], inv)
    assert h["detail"] == f"{setup['inv']['name']} · web-{tok}.example.com"
    c = found["credential"]["hits"][0]
    assert (c["id"], c["type"], c["detail"]) == (cred["id"], "ssh", api.team["name"])
    assert found["execution_environment"]["hits"][0]["id"] == env["id"]
    j = found["job"]["hits"][0]
    assert (j["id"], j["number"], j["name"], j["detail"]) == (job["id"], job["number"], f"deploy-{tok}", "site.yml")
    assert j["type"] == job["status"] and j["time"]
    # A host by its address, a job by its number (with or without #), first.
    assert names(find(api, f"web-{tok}.example")["host"]) == [f"web-{tok}"]
    for q in (f"%23{job['number']}", str(job["number"])):
        assert find(api, q)["job"]["hits"][0]["id"] == job["id"]


def test_ranking_limit_and_total(api):
    tok = uid()
    for name in (f"x-{tok}", f"{tok}-b", f"{tok}-a", tok):
        api.post("/inventories", {"name": name})
    g = find(api, tok)["inventory"]
    assert g["total"] == 4 and names(g) == [tok, f"{tok}-a", f"{tok}-b", f"x-{tok}"]  # exact, prefix, the rest
    g = find(api, tok, limit=2)["inventory"]
    assert g["total"] == 4 and names(g) == [tok, f"{tok}-a"]
    g = find(api, tok, offset=2, limit=2)["inventory"]
    assert g["total"] == 4 and names(g) == [f"{tok}-b", f"x-{tok}"]
    assert find(api, tok, offset=4)["inventory"] == {"kind": "inventory", "total": 4, "hits": []}
    # One kind only (the dialog's "Show more"): the others aren't searched.
    api.post("/credentials", {"name": f"{tok}-key", "username": "x", "password": "pw-123456"})
    assert set(find(api, tok)) == {"inventory", "credential"}
    found = find(api, tok, kind="inventory", offset=1, limit=2)
    assert set(found) == {"inventory"} and names(found["inventory"]) == [f"{tok}-a", f"{tok}-b"]
    assert find(api, tok, kind="template") == {}
    api.get(f"/search?q={tok}&kind=user", expect=422)
    assert find(api, tok.upper())["inventory"]["total"] == 4  # case-insensitive
    api.get(f"/search?q={tok}&limit=21", expect=422)


def test_short_and_literal_queries(api):
    assert api.get("/search?q=a") == {"q": "a", "groups": []}  # one letter: only a job number would do
    assert api.get("/search?q=%20%20") == {"q": "", "groups": []}
    tok = uid()
    api.post("/inventories", {"name": f"{tok}_x"})
    api.post("/inventories", {"name": f"{tok}yx"})
    assert names(find(api, f"{tok}_")["inventory"]) == [f"{tok}_x"]  # LIKE's wildcards are taken literally
    assert "inventory" not in find(api, f"{tok}%")


def test_only_what_the_user_may_see(api, setup, client, make_user):  # noqa: F811
    tok = uid()
    other = api.post("/teams", {"organization_id": api.team["organization_id"], "name": f"other-{uid()}"})
    api.post("/inventories", {"name": f"theirs-{tok}", "team_id": other["id"]})
    api.post("/credentials", {"name": f"theirs-{tok}", "username": "x", "password": "pw-123456",
                              "team_id": other["id"]})
    api.patch(f"/templates/{setup['template']['id']}", {"name": f"ours-{tok}"})
    job = api.post(f"/templates/{setup['template']['id']}/launch", {})
    user = make_user()
    headers = sign_in(client, user["username"], PASSWORD)

    def search(q):
        r = client.get(f"/api/search?q={q}", headers=headers)
        assert r.status_code == 200, r.text
        return {g["kind"]: g for g in r.json()["groups"]}

    assert search(tok) == {}  # no grants: nothing
    # Viewer on the template: the template and its jobs, not the other team's things or the inventory behind it.
    api.post("/grants", {"user_id": user["id"], "role": "viewer", "scope_type": "template",
                         "scope_id": setup["template"]["id"]})
    found = search(tok)
    assert set(found) == {"template", "job"} and found["job"]["hits"][0]["id"] == job["id"]
    assert "inventory" not in search(setup["inv"]["name"]) and "host" not in search("target9")
    # A member of the other team sees its things.
    api.post("/grants", {"user_id": user["id"], "role": "viewer", "scope_type": "team", "scope_id": other["id"]})
    found = search(tok)
    assert names(found["inventory"]) == [f"theirs-{tok}"] and names(found["credential"]) == [f"theirs-{tok}"]


def test_signed_in_only(client):
    assert client.get("/api/search?q=abc").status_code == 401
