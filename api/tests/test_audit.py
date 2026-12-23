# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The audit log (audit.py): what's recorded, by whom, never secrets, nothing rolled back, append-only,
hash-chained, and who may read it."""

from __future__ import annotations

import csv
import io
import json
import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from conftest import sign_in
from test_resources import api, setup  # noqa: F401 - fixtures

PASSWORD = "a long password!"


def entries(api, **filters) -> list[dict]:
    qs = "&".join(f"{k}={v}" for k, v in filters.items())
    return api.get(f"/audit?limit=500&{qs}")["items"]


def test_object_changes_are_recorded(api, tmp_path):
    n = uuid.uuid4().hex[:6]
    p = api.post("/projects", {"name": f"audited-{n}", "path": str(tmp_path)})
    api.patch(f"/projects/{p['id']}", {"description": "now with a description"})
    api.delete(f"/projects/{p['id']}")
    created, updated, deleted = reversed(entries(api, object=p["id"]))
    assert [created["action"], updated["action"], deleted["action"]] == [
        "project.created",
        "project.updated",
        "project.deleted",
    ]
    for e in (created, updated, deleted):
        assert e["actor_type"] == "user" and e["actor_name"] == "admin" and e["object_name"] == f"audited-{n}"
        assert e["organization_id"] == api.team["organization_id"] and e["team_id"] == api.team["id"]
        assert e["request_id"] and e["user_agent"]
    assert created["changes"]["path"] == str(tmp_path)
    assert updated["changes"] == {"description": {"old": "", "new": "now with a description"}}
    assert deleted["changes"]["name"] == f"audited-{n}"
    # One request, one id; entries of different requests differ.
    assert len({created["request_id"], updated["request_id"], deleted["request_id"]}) == 3


def test_secrets_are_never_recorded(api, client, admin):
    n = uuid.uuid4().hex[:6]
    c = api.post("/credentials", {"name": f"secretive-{n}", "username": "u", "password": "first-s3cret"})
    api.patch(f"/credentials/{c['id']}", {"password": "second-s3cret"})
    u = api.post("/users", {"username": f"pw-{n}", "password": PASSWORD})
    api.patch(f"/users/{u['id']}", {"password": PASSWORD + " again"})
    made, changed = reversed(entries(api, object=c["id"]))
    assert made["changes"]["secret"] == "set" and changed["changes"] == {"secret": "changed"}
    user_changed = entries(api, object=u["id"], action="user.updated")[0]
    assert user_changed["changes"]["password"] == "changed"
    everything = json.dumps(api.get("/audit?limit=500"))
    for secret in ("first-s3cret", "second-s3cret", PASSWORD, "argon2"):
        assert secret not in everything


def test_sign_ins_are_recorded(api, client):
    n = uuid.uuid4().hex[:6]
    u = api.post("/users", {"username": f"signer-{n}", "password": PASSWORD})
    r = client.post("/api/session", json={"username": f"signer-{n}", "password": "wrong password!"})
    assert r.status_code == 401
    headers = sign_in(client, f"signer-{n}", PASSWORD)
    client.delete("/api/session", headers=headers)
    out, made, failed = entries(api, object=u["id"], action="session.")[:3]
    assert failed["action"] == "session.failed" and failed["actor_type"] == "anonymous"
    assert failed["changes"] == {"reason": "wrong username or password"}
    assert made["action"] == "session.created" and made["actor_name"] == f"signer-{n}"
    assert out["action"] == "session.ended" and out["actor_name"] == f"signer-{n}"
    # Unknown users too, by the name tried.
    client.post("/api/session", json={"username": f"nobody-{n}", "password": "whatever it is"})
    assert entries(api, actor=f"nobody-{n}")[0]["action"] == "session.failed"


def test_rolled_back_changes_leave_no_entry(api, tmp_path):
    n = uuid.uuid4().hex[:6]
    api.post("/projects", {"name": f"twice-{n}", "path": str(tmp_path)})
    api.post("/projects", {"name": f"twice-{n}", "path": str(tmp_path)}, expect=409)
    assert [e["action"] for e in entries(api, q=f"twice-{n}")] == ["project.created"]


def test_launches_and_cancels(api, setup):
    t = setup["template"]
    job = api.post(f"/templates/{t['id']}/launch", {"extra_vars": {"b": 2}})
    api.post(f"/jobs/{job['id']}/cancel", {}, expect=200)
    launched = entries(api, object=t["id"], action="template.launched")[0]
    assert launched["changes"]["job"] == job["number"] and launched["changes"]["extra_vars"] == {"a": 1, "b": 2}
    assert launched["parent_id"] == setup["project"]["id"]
    canceled = entries(api, object=job["id"])[0]
    assert canceled["action"] == "job.canceled" and canceled["object_name"] == f"#{job['number']} {t['name']}"
    # A host belongs to its inventory: the inventory's history shows it.
    hosts = [e for e in entries(api, object=setup["inv"]["id"]) if e["object_type"] == "host"]
    assert {e["object_name"] for e in hosts} == {"target9", "target8", "delegate"}


def test_access_changes(api, client, admin):
    n = uuid.uuid4().hex[:6]
    org = api.post("/organizations", {"name": f"Audited {n}"})
    group = api.post("/groups", {"organization_id": org["id"], "name": "ops"})
    u = api.post("/users", {"username": f"member-{n}", "password": PASSWORD})
    api.post(f"/groups/{group['id']}/members", {"username": f"member-{n}"})
    api.delete(f"/groups/{group['id']}/members/{u['id']}")
    api.post(
        "/grants", {"scope_type": "organization", "scope_id": org["id"], "group_id": group["id"], "role": "viewer"}
    )
    log = entries(api, organization=org["id"])
    actions = [e["action"] for e in reversed(log)]
    assert actions == [
        "organization.created",
        "user_group.created",
        "user_group.member_added",
        "user_group.member_removed",
        "grant.created",
    ]
    assert log[0]["object_name"] == "viewer for group ops on organization " + f"Audited {n}"
    assert log[2]["changes"] == {"user": f"member-{n}"}


def test_who_may_read_it(api, client, admin):
    n = uuid.uuid4().hex[:6]
    mine = api.post("/organizations", {"name": f"Mine {n}"})
    other = api.post("/organizations", {"name": f"Other {n}"})
    for o in (mine, other):
        api.post("/teams", {"organization_id": o["id"], "name": "T"})
    u = api.post("/users", {"username": f"orgadmin-{n}", "password": PASSWORD})
    plain = api.post("/users", {"username": f"plain-{n}", "password": PASSWORD})
    api.post("/grants", {"scope_type": "organization", "scope_id": mine["id"], "user_id": u["id"], "role": "admin"})
    api.post(
        "/grants", {"scope_type": "organization", "scope_id": mine["id"], "user_id": plain["id"], "role": "editor"}
    )
    h = sign_in(client, f"orgadmin-{n}", PASSWORD)
    seen = client.get("/api/audit?limit=500", headers=h).json()["items"]
    assert seen and {e["organization_id"] for e in seen} == {mine["id"]}
    assert client.get("/api/audit/verify", headers=h).status_code == 403
    assert client.get("/api/audit", headers=sign_in(client, f"plain-{n}", PASSWORD)).status_code == 403


def test_append_only(settings):
    engine = create_engine(settings.database_url)
    try:
        for sql in ("UPDATE audit_log SET actor_name = 'someone else'", "DELETE FROM audit_log", "TRUNCATE audit_log"):
            with engine.begin() as c, pytest.raises(DBAPIError, match="append-only"):
                c.execute(text(sql))
    finally:
        engine.dispose()


def test_hash_chain_shows_tampering(api, settings):
    assert api.get("/audit/verify")["ok"] is True
    target = entries(api)[-1]  # the oldest this test session wrote
    engine = create_engine(settings.database_url)

    def tamper(name: str) -> None:
        """As someone with the table owner's rights could."""
        with engine.begin() as c:
            c.execute(text("ALTER TABLE audit_log DISABLE TRIGGER audit_log_no_change"))
            c.execute(
                text("UPDATE audit_log SET actor_name = :name WHERE id = :id"), {"name": name, "id": target["id"]}
            )
            c.execute(text("ALTER TABLE audit_log ENABLE TRIGGER audit_log_no_change"))

    try:
        tamper("someone else")
        check = api.get("/audit/verify")
        assert check == {"ok": False, "entries": check["entries"], "broken_at": target["id"], "reason": "entry changed"}
    finally:
        tamper(target["actor_name"])
        engine.dispose()
    assert api.get("/audit/verify")["ok"] is True


def test_filters_and_export(api, client, admin, tmp_path):
    n = uuid.uuid4().hex[:6]
    p = api.post("/projects", {"name": f"exported-{n}", "path": str(tmp_path)})
    api.patch(f"/projects/{p['id']}", {"description": "changed"})
    # Several actions, or all of a kind; entries without an organization (sign-ins) on their own.
    both = entries(api, object=p["id"], action="project.created&action=project.updated")
    assert [e["action"] for e in both] == ["project.updated", "project.created"]
    assert len(entries(api, object=p["id"], action="project.")) == 2
    assert [e["action"] for e in entries(api, object=p["id"], action="*.updated")] == ["project.updated"]
    system_level = api.get("/audit?organization=none&limit=500")
    assert system_level["items"] and all(e["organization_id"] is None for e in system_level["items"])
    assert "project" in api.get(f"/audit?object_type=user&q=exported-{n}")["object_types"]
    r = client.get(f"/api/audit/export?format=jsonl&object={p['id']}", headers=admin)
    lines = [json.loads(x) for x in r.text.splitlines()]
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert [x["action"] for x in lines] == ["project.updated", "project.created"]
    assert lines[0]["changes"] == {"description": {"old": "", "new": "changed"}} and len(lines[0]["hash"]) == 64
    r = client.get(f"/api/audit/export?object={p['id']}", headers=admin)
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert r.headers["content-type"].startswith("text/csv") and len(rows) == 2
    assert json.loads(rows[0]["changes"]) == lines[0]["changes"] and rows[0]["hash"] == lines[0]["hash"]
    # Sorted by a column: oldest first, by action (A to Z and back).
    assert [e["action"] for e in entries(api, object=p["id"], dir="asc")] == ["project.created", "project.updated"]
    assert [e["action"] for e in entries(api, object=p["id"], sort="action", dir="asc")] == [
        "project.created",
        "project.updated",
    ]
    assert [e["action"] for e in entries(api, object=p["id"], sort="action")] == ["project.updated", "project.created"]
    assert client.get("/api/audit?sort=sideways", headers=admin).status_code == 422
    assert client.get("/api/audit?organization=nonsense", headers=admin).status_code == 422
    assert client.get("/api/audit?result=maybe", headers=admin).status_code == 422


def test_project_history(api, client, tmp_path):
    n = uuid.uuid4().hex[:6]
    p = api.post("/projects", {"name": f"history-{n}", "path": str(tmp_path)})
    u = api.post("/users", {"username": f"viewer-{n}", "password": PASSWORD})
    api.post("/grants", {"scope_type": "project", "scope_id": p["id"], "user_id": u["id"], "role": "viewer"})
    api.patch(f"/projects/{p['id']}", {"description": "later"})
    history = api.get(f"/projects/{p['id']}/history")
    assert [e["action"] for e in history["items"]] == ["project.updated", "grant.created", "project.created"]
    assert history["items"][1]["object_name"] == f"viewer for user viewer-{n} on project history-{n}"
    assert [e["action"] for e in api.get(f"/projects/{p['id']}/history?topic=access")["items"]] == ["grant.created"]
    # Everyone who sees the project reads its history; others don't learn it exists.
    h = sign_in(client, f"viewer-{n}", PASSWORD)
    assert client.get(f"/api/projects/{p['id']}/history", headers=h).json()["total"] == 3
    other = api.post("/users", {"username": f"stranger-{n}", "password": PASSWORD})
    h = sign_in(client, other["username"], PASSWORD)
    assert client.get(f"/api/projects/{p['id']}/history", headers=h).status_code == 404


def test_history_leaves_out_syncs(api):
    """Recent changes are configuration: a project's syncs are in the audit log, not in its history."""
    p = api.post("/projects", {"name": f"synced-{uuid.uuid4().hex[:6]}", "url": "https://git.example.com/infra/a.git"})
    api.post(f"/projects/{p['id']}/sync", {})
    assert entries(api, object=p["id"], action="project.synced")
    assert "project.synced" not in [e["action"] for e in api.get(f"/projects/{p['id']}/history?limit=100")["items"]]


def test_template_history(api, client, setup):
    n = uuid.uuid4().hex[:6]
    t = api.post(
        "/templates",
        {
            "name": f"history-{n}",
            "playbook": "site.yml",
            "limit": "all",
            "project_id": setup["project"]["id"],
            "inventory_id": setup["inv"]["id"],
            "execution_environment_id": setup["template"]["execution_environment_id"],
        },
    )
    u = api.post("/users", {"username": f"tviewer-{n}", "password": PASSWORD})
    api.post("/grants", {"scope_type": "template", "scope_id": t["id"], "user_id": u["id"], "role": "viewer"})
    api.patch(f"/templates/{t['id']}", {"description": "later"})
    api.post(f"/templates/{t['id']}/launch", {})  # a run: in the audit log, not in the history
    assert entries(api, object=t["id"], action="template.launched")
    history = api.get(f"/templates/{t['id']}/history")
    assert [e["action"] for e in history["items"]] == ["template.updated", "grant.created", "template.created"]
    assert [e["action"] for e in api.get(f"/templates/{t['id']}/history?topic=access")["items"]] == ["grant.created"]
    h = sign_in(client, f"tviewer-{n}", PASSWORD)
    assert client.get(f"/api/templates/{t['id']}/history", headers=h).json()["total"] == 3
    other = api.post("/users", {"username": f"tstranger-{n}", "password": PASSWORD})
    h = sign_in(client, other["username"], PASSWORD)
    assert client.get(f"/api/templates/{t['id']}/history", headers=h).status_code == 404


def test_own_sign_ins(api, client):
    n = uuid.uuid4().hex[:6]
    api.post("/users", {"username": f"own-{n}", "password": PASSWORD})
    client.post("/api/session", json={"username": f"own-{n}", "password": "not my password"})
    h = sign_in(client, f"own-{n}", PASSWORD)
    mine = client.get("/api/me/sign-ins", headers=h).json()["items"]
    assert [e["action"] for e in mine] == ["session.created", "session.failed"]
    assert all(e["object_name"] == f"own-{n}" for e in mine)


def test_result_actors_and_activity(api, client, admin, tmp_path):
    n = uuid.uuid4().hex[:6]
    org = api.post("/organizations", {"name": f"Activity {n}"})
    api.post("/teams", {"organization_id": org["id"], "name": "T"})
    group = api.post("/groups", {"organization_id": org["id"], "name": "ops"})
    api.post(
        "/grants", {"scope_type": "organization", "scope_id": org["id"], "group_id": group["id"], "role": "viewer"}
    )
    client.post("/api/session", json={"username": f"intruder-{n}", "password": "guessing away"})
    # The current organization and, for system admins, what belongs to none.
    page = api.get(f"/audit?organization={org['id']}&organization=none&limit=500")
    assert {e["organization_id"] for e in page["items"]} == {org["id"], None}
    assert "admin" in page["actors"] and f"intruder-{n}" in page["actors"]
    failed = api.get("/audit?result=failed&limit=500")["items"]
    assert failed and all(e["action"] == "session.failed" for e in failed)
    assert all(e["action"] != "session.failed" for e in api.get("/audit?result=success&limit=500")["items"])
    days = api.get(f"/audit/activity?organization={org['id']}&tz=Europe/Vienna")["days"]
    assert len(days) == 1
    assert {k: v for k, v in days[0].items() if k != "day"} == {
        "configuration": 5,
        "access": 1,
        "authentication": 0,
        "runs": 0,
    }  # organization, team, its Run commands and the built-in project, group; grant
    assert client.get("/api/audit/activity?tz=Nowhere/Else", headers=admin).status_code == 422


def test_one_entry(api, client):
    newest = api.get("/audit?limit=1")["items"][0]
    assert api.get(f"/audit/{newest['id']}") == newest
    api.get("/audit/999999999", expect=404)
    assert api.get("/audit/verify")["ok"] is True  # not taken for an id


def test_inventory_host_and_environment_history(api, client):
    """Every details page has its recent changes: an inventory's (with its hosts, groups and sources, without
    their syncs), a host's own, an execution environment's; each with its access, for whoever sees it."""
    n = uuid.uuid4().hex[:6]
    inv = api.post("/inventories", {"name": f"hist-{n}"})
    host = api.post(f"/inventories/{inv['id']}/hosts", {"name": f"h-{n}", "address": "10.0.0.1"})
    other = api.post(f"/inventories/{inv['id']}/hosts", {"name": f"o-{n}", "address": "10.0.0.2"})
    api.patch(f"/inventories/{inv['id']}/hosts/{host['id']}", {"vars": {"a": 1}})
    u = api.post("/users", {"username": f"iviewer-{n}", "password": PASSWORD})
    api.post("/grants", {"scope_type": "inventory", "scope_id": inv["id"], "user_id": u["id"], "role": "viewer"})
    history = api.get(f"/inventories/{inv['id']}/history?limit=100")["items"]
    assert [e["action"] for e in history] == [
        "grant.created",
        "host.updated",
        "host.created",
        "host.created",
        "inventory.created",
    ]
    assert [e["action"] for e in api.get(f"/inventories/{inv['id']}/history?topic=access")["items"]] == [
        "grant.created"
    ]
    own = api.get(f"/inventories/{inv['id']}/hosts/{host['id']}/history")["items"]
    assert [(e["action"], e["object_id"]) for e in own] == [("host.updated", host["id"]), ("host.created", host["id"])]
    assert other["id"] not in {e["object_id"] for e in own}
    h = sign_in(client, f"iviewer-{n}", PASSWORD)
    assert client.get(f"/api/inventories/{inv['id']}/history", headers=h).json()["total"] == 5
    assert client.get(f"/api/inventories/{inv['id']}/hosts/{host['id']}/history", headers=h).status_code == 200
    stranger = api.post("/users", {"username": f"istranger-{n}", "password": PASSWORD})
    h = sign_in(client, stranger["username"], PASSWORD)
    assert client.get(f"/api/inventories/{inv['id']}/history", headers=h).status_code == 404
    assert client.get(f"/api/inventories/{inv['id']}/hosts/{host['id']}/history", headers=h).status_code == 404

    ee = api.post("/execution-environments", {"name": f"ee-{n}", "image": "quay.io/example/ee:1"})
    api.patch(f"/execution-environments/{ee['id']}", {"description": "later"})
    assert [e["action"] for e in api.get(f"/execution-environments/{ee['id']}/history")["items"]] == [
        "execution_environment.updated",
        "execution_environment.created",
    ]
    assert client.get(f"/api/execution-environments/{ee['id']}/history", headers=h).status_code == 404
