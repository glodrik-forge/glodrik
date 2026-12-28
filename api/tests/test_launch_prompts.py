# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Templates without an inventory, whose launches choose one, and machine credentials' secrets asked at launch."""

from __future__ import annotations

from datetime import UTC, datetime

from glodrik_api.schedules import run_due
from test_access import KEY, world  # noqa: F401 - fixture
from test_prompts import DAILY, other_inventory
from test_resources import api  # noqa: F401 - fixture


def test_a_template_without_an_inventory(world, api, client, worker):
    t = world["t_top"]
    api.patch(f"/templates/{t}", {"inventory_id": None}, expect=422)
    api.patch(f"/templates/{t}", {"prompts": ["inventory"]})
    assert api.patch(f"/templates/{t}", {"inventory_id": None})["inventory_id"] is None
    # The inventory prompt stays while there's none; webhooks and host requests need the template's.
    out = api.patch(f"/templates/{t}", {"prompts": []}, expect=422)
    assert out["detail"] == "inventory_id: required unless the launch prompts for it"
    for switch in ("webhook_enabled", "host_requests_enabled"):
        out = api.patch(f"/templates/{t}", {switch: True}, expect=422)
        assert out["detail"].startswith("inventory_id: webhooks and host requests launch with the template's")

    out = api.post(f"/templates/{t}/launch", {}, expect=422)
    assert out["detail"] == "inventory_id: the template has none, choose one"
    inv = other_inventory(api, world)
    job = api.post(f"/templates/{t}/launch", {"inventory_id": inv})
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert list(spec["inventory"]["hosts"]) == ["linux2"]
    assert api.post(f"/jobs/{job['id']}/relaunch", {})["inventory_id"] == inv
    api.post(f"/templates/{t}/variable-previews", {"host": "linux2"}, expect=409)

    # A schedule chooses one too.
    body = {"name": "Nightly", "template_id": t, "timezone": "UTC", "rule": DAILY, "overlap": "run"}
    out = api.post("/schedules", body, expect=422)
    assert out["detail"] == "inventory_id: the template has none, choose one"
    sch = api.post("/schedules", {**body, "choices": {"inventory_id": inv}})
    run_due(client.app.state, datetime(2030, 1, 1, 3, 0, 5, tzinfo=UTC))
    assert api.get(f"/jobs/{api.get(f'/schedules/{sch["id"]}')['last_job']['id']}")["inventory_id"] == inv

    # A new template may have none from the start.
    body = {
        "name": "Any inventory",
        "team_id": world["linux"],
        "project_id": world["linux_proj"],
        "playbook": "site.yml",
        "limit": "all",
        "execution_environment_id": world["ee"],
    }
    api.post("/templates", body, expect=422)
    assert api.post("/templates", {**body, "prompts": ["inventory"]})["inventory_id"] is None


def test_secrets_asked_at_launch(world, api, client, worker):
    t, linux = world["t_top"], world["linux"]
    asks = api.post(
        "/credentials",
        {
            "name": "asks",
            "username": "u",
            "ssh_private_key": KEY,
            "team_id": linux,
            "ask_at_launch": ["become_password", "password"],
        },
    )
    assert asks["ask_at_launch"] == ["become_password", "password"] and not asks["has_password"]
    # Not both stored and asked; only machine credentials ask.
    out = api.patch(f"/credentials/{asks['id']}", {"password": "pw"}, expect=422)
    assert out["detail"] == "password: asked at launch, so not stored here"
    vault = {"name": "v", "kind": "vault", "password": "x", "team_id": linux, "ask_at_launch": ["password"]}
    api.post("/credentials", vault, expect=422)
    # Asking from now on drops what was stored.
    stored = api.post(
        "/credentials", {"name": "stored", "username": "u", "password": "pw", "become_password": "b", "team_id": linux}
    )
    out = api.patch(f"/credentials/{stored['id']}", {"ask_at_launch": ["become_password"]})
    assert (out["has_password"], out["has_become_password"], out["ask_at_launch"]) == (True, False, ["become_password"])

    # The template's credential asks; so does a host's (the inventory's hosts may all be used).
    api.patch(f"/templates/{t}", {"credential_id": asks["id"]})
    host = api.get(f"/inventories/{world['linux_inv']}/hosts")[0]
    api.patch(f"/inventories/{world['linux_inv']}/hosts/{host['id']}", {"credential_id": stored["id"]})
    asked = api.post(f"/templates/{t}/asked-credentials", {}, expect=200)
    assert [(c["name"], c["ask_at_launch"]) for c in asked] == [
        ("asks", ["become_password", "password"]),
        ("stored", ["become_password"]),
    ]
    # The same before saving, for the form's preview of the launch: a new template, or changes to this one.
    draft = {"team_id": linux, "inventory_id": world["linux_inv"], "credential_id": asks["id"]}
    assert api.post("/templates/asked-credentials", draft, expect=200) == asked
    unsaved = api.post("/templates/asked-credentials", {**draft, "template_id": t, "credential_id": None}, expect=200)
    assert [c["name"] for c in unsaved] == ["stored"]
    vault_id = api.post("/credentials", {"name": "v", "kind": "vault", "password": "x", "team_id": linux})["id"]
    api.post("/templates/asked-credentials", {**draft, "credential_id": vault_id}, expect=422)

    out = api.post(f"/templates/{t}/launch", {}, expect=422)
    assert (
        out["detail"]
        == "credential_secrets: asked at launch: asks (become_password, password); stored (become_password)"
    )
    given = {asks["id"]: {"password": "s3cret", "become_password": "b3come"}, stored["id"]: {"become_password": "x"}}
    api.post(f"/templates/{t}/launch", {"credential_secrets": {**given, world["network_cred"]: {}}}, expect=422)
    job = api.post(f"/templates/{t}/launch", {"credential_secrets": given})
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    creds = spec["credentials"]
    assert (creds[asks["id"]]["password"], creds[asks["id"]]["become_password"]) == ("s3cret", "b3come")
    assert (creds[stored["id"]]["password"], creds[stored["id"]]["become_password"]) == ("pw", "x")
    assert "s3cret" not in str(api.get(f"/jobs/{job['id']}"))

    # A relaunch asks again; the job forgets them when it ends.
    assert [c["name"] for c in api.get(f"/jobs/{job['id']}/asked-credentials")] == ["asks", "stored"]
    api.post(f"/jobs/{job['id']}/relaunch", {}, expect=422)
    again = api.post(f"/jobs/{job['id']}/relaunch", {"credential_secrets": given})
    api.post(f"/jobs/{again['id']}/cancel", {}, expect=200)
    r = client.post(f"/api/internal/jobs/{job['id']}/start", json={"worker": "w"}, headers=worker)
    assert r.status_code == 200, r.text
    r = client.post(f"/api/internal/jobs/{job['id']}/finish", json={"status": "successful", "rc": 0}, headers=worker)
    assert r.status_code == 200, r.text
    r = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker)
    assert r.status_code != 200 or "s3cret" not in r.text

    # Schedules can't ask: their runs fail and say why.
    body = {"name": "Nightly", "template_id": t, "timezone": "UTC", "rule": DAILY, "overlap": "run"}
    sch = api.post("/schedules", body)
    run_due(client.app.state, datetime(2030, 1, 1, 3, 0, 5, tzinfo=UTC))
    error = api.get(f"/schedules/{sch['id']}")["last_error"]
    assert error == "machine credentials ask for secrets at launch, so launch it by hand: asks, stored"


def test_the_preview_of_an_unsaved_template_needs_what_saving_needs(world, api):  # noqa: F811
    """POST /templates/asked-credentials: edit on its place, use on a new inventory and credential."""
    url = "/templates/asked-credentials"
    own = {"team_id": world["linux"], "inventory_id": world["linux_inv"], "credential_id": world["linux_cred"]}
    users = world["as"]
    assert users["rw"]("POST", url, own) == (200, [])
    for user in ("ro", "op", "netrw", "outsider"):
        assert users[user]("POST", url, own)[0] in (403, 404), user
    for theirs in ({"inventory_id": world["network_inv"]}, {"credential_id": world["network_cred"]}):
        assert users["rw"]("POST", url, {**own, **theirs})[0] in (403, 422)
    # A folder's editor: in that folder only, and the template's own inventory needs no use on it, a new one does.
    kept = {"folder_id": world["patching"], "inventory_id": world["linux_inv"], "template_id": world["t_patch"]}
    assert users["patcher"]("POST", url, kept) == (200, [])
    assert users["patcher"]("POST", url, {**kept, "template_id": None})[0] in (403, 422)
    assert users["patcher"]("POST", url, {**kept, "folder_id": world["hardening"]})[0] in (403, 404)
