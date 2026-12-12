# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Vault credentials (docs: design/vault.md): the credential kind, templates', test runs' and inventory sources' vault
credentials, a team's and an organization's defaults, and the job spec's vaults."""

from __future__ import annotations

import uuid

from conftest import sign_in
from test_inventory_sources import _finish, _start, _worker_spec, add_source, inv  # noqa: F401 - a fixture
from test_resources import api, setup  # noqa: F401 - fixtures
from test_testruns import COPY, body, inventory  # noqa: F401 - a fixture
from test_users import PASSWORD, make_user  # noqa: F401 - a fixture


def uid() -> str:
    return uuid.uuid4().hex[:6]


def vault_cred(api, vault_id="", password="vault-pw-1", **kw):
    return api.post(
        "/credentials", {"name": f"vault-{uid()}", "kind": "vault", "username": vault_id, "password": password, **kw}
    )


def test_vault_credentials(api, client, admin):
    prod = vault_cred(api, "prod")
    assert (prod["kind"], prod["username"], prod["has_password"]) == ("vault", "prod", True)
    r = client.get(f"/api/credentials/{prod['id']}", headers=admin)
    assert "vault-pw-1" not in r.text
    assert vault_cred(api)["username"] == ""  # the default vault ID
    for bad in (
        {"password": ""},
        {"username": "a@b"},
        {"username": "a,b"},
        {"become_password": "x"},
        {"ssh_private_key": "-----BEGIN OPENSSH PRIVATE KEY-----\n"},
        {"url": "https://example.com"},
    ):
        r = client.post(
            "/api/credentials",
            headers=admin,
            json={"name": f"bad-{uid()}", "kind": "vault", "password": "pw", "team_id": api.team["id"], **bad},
        )
        assert r.status_code == 422, (bad, r.text)


def test_template_vault_credentials(api, setup, client, admin, worker):
    prod, default = vault_cred(api, "prod", "pw-prod-123"), vault_cred(api, "", "pw-default-456")
    t = setup["template"]
    assert t["vault_credential_ids"] == []
    t = api.patch(f"/templates/{t['id']}", {"vault_credential_ids": [prod["id"], default["id"]]})
    assert set(t["vault_credential_ids"]) == {prod["id"], default["id"]}
    assert api.get(f"/templates/{t['id']}")["vault_credential_ids"] == t["vault_credential_ids"]
    # Other changes keep them.
    assert api.patch(f"/templates/{t['id']}", {"limit": "targets"})["vault_credential_ids"] == t["vault_credential_ids"]
    # The job's spec: each with its vault ID ("default" without one) and its password.
    job = api.post(f"/templates/{t['id']}/launch", {})
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert sorted(spec["vaults"], key=lambda v: v["id"]) == [
        {"id": "default", "password": "pw-default-456"},
        {"id": "prod", "password": "pw-prod-123"},
    ]
    # In the audit log by name.
    entries = client.get("/api/audit", params={"action": "template.updated", "object": t["id"]}, headers=admin).json()
    assert any(
        e["changes"].get("vault_credentials", {}).get("added") == sorted([prod["name"], default["name"]])
        for e in entries["items"]
    )
    # In use: not deleted.
    assert client.delete(f"/api/credentials/{prod['id']}", headers=admin).status_code == 409
    t = api.patch(f"/templates/{t['id']}", {"vault_credential_ids": []})
    assert t["vault_credential_ids"] == []
    api.delete(f"/credentials/{prod['id']}")
    job = api.post(f"/templates/{t['id']}/launch", {})
    assert client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()["vaults"] == []


def test_bad_template_vault_credentials(api, setup):
    t = setup["template"]
    prod, prod2 = vault_cred(api, "prod"), vault_cred(api, "prod")
    path = f"/templates/{t['id']}"
    api.patch(path, {"vault_credential_ids": [prod["id"], prod2["id"]]}, expect=422)  # the same vault ID
    api.patch(path, {"vault_credential_ids": [prod["id"], prod["id"]]}, expect=422)
    api.patch(path, {"vault_credential_ids": [setup["deploy"]["id"]]}, expect=422)  # not a vault credential
    api.patch(path, {"vault_credential_ids": [str(uuid.uuid4())]}, expect=422)
    api.patch(path, {"vault_credential_ids": None}, expect=422)
    api.post(
        "/templates",
        {
            "name": f"t-{uid()}",
            "project_id": setup["project"]["id"],
            "playbook": "site.yml",
            "limit": "all",
            "inventory_id": setup["inv"]["id"],
            "execution_environment_id": setup["template"]["execution_environment_id"],
            "vault_credential_ids": [prod["id"], prod2["id"]],
        },
        expect=422,
    )
    t2 = api.post(
        "/templates",
        {
            "name": f"t-{uid()}",
            "project_id": setup["project"]["id"],
            "playbook": "site.yml",
            "limit": "all",
            "inventory_id": setup["inv"]["id"],
            "execution_environment_id": setup["template"]["execution_environment_id"],
            "vault_credential_ids": [prod["id"]],
        },
    )
    assert t2["vault_credential_ids"] == [prod["id"]]


def test_vault_credential_needs_use(api, setup, client, admin, make_user):  # noqa: F811
    """An editor of the template's team may attach only vault credentials they may use: not another team's."""
    other = api.post("/teams", {"organization_id": api.team["organization_id"], "name": f"other-{uid()}"})
    org_cred = api.post(
        "/credentials", {"name": f"vault-{uid()}", "kind": "vault", "password": "pw", "team_id": other["id"]}
    )
    user = make_user()
    client.post(
        "/api/grants",
        headers=admin,
        json={"user_id": user["id"], "role": "editor", "scope_type": "team", "scope_id": api.team["id"]},
    )
    for k in ("project", "inv"):  # the template's own references stay usable
        kind = "projects" if k == "project" else "inventories"
        client.post(
            "/api/grants",
            headers=admin,
            json={
                "user_id": user["id"],
                "role": "user",
                "scope_type": kind[:-1] if k == "project" else "inventory",
                "scope_id": setup[k]["id"],
            },
        )
    headers = sign_in(client, user["username"], PASSWORD)
    r = client.patch(
        f"/api/templates/{setup['template']['id']}", json={"vault_credential_ids": [org_cred["id"]]}, headers=headers
    )
    assert r.status_code in (403, 422), r.text
    # Not even an admin attaches it before it's shared with the template's team; once shared and attached, the
    # editor's other changes keep it.
    api.patch(f"/templates/{setup['template']['id']}", {"vault_credential_ids": [org_cred["id"]]}, expect=422)
    api.post(
        "/grants",
        {"grantee_team_id": api.team["id"], "role": "use", "scope_type": "credential", "scope_id": org_cred["id"]},
    )
    api.patch(f"/templates/{setup['template']['id']}", {"vault_credential_ids": [org_cred["id"]]})
    r = client.patch(f"/api/templates/{setup['template']['id']}", json={"description": "x"}, headers=headers)
    assert r.status_code == 200 and r.json()["vault_credential_ids"] == [org_cred["id"]]


def test_test_run_vault_credentials(api, client, admin, worker, inventory):  # noqa: F811
    prod = vault_cred(api, "prod", "pw-prod-123")
    r = client.post("/api/test-runs", json=body(inventory, vault_credential_ids=[prod["id"]]), headers=admin)
    assert r.status_code == 201, r.text
    job = r.json()
    assert client.put(f"/api/test-runs/{job['id']}/upload", content=COPY, headers=admin).status_code == 200
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert spec["vaults"] == [{"id": "prod", "password": "pw-prod-123"}]
    other = api.post("/credentials", {"name": f"ssh-{uid()}", "username": "u", "password": "p"})
    r = client.post("/api/test-runs", json=body(inventory, vault_credential_ids=[other["id"]]), headers=admin)
    assert r.status_code == 422 and "isn't a vault credential" in r.text


def vaults_of(spec: dict) -> dict:
    return {v["id"]: v["password"] for v in spec["vaults"]}


def test_source_vault_credentials(api, inv, client, admin, worker):  # noqa: F811
    """A source's vault credentials reach its syncs, as for a template; they're checked the same way, listed in the
    credential's usage, in the audit log, and keep the credential from being deleted."""
    prod, default = vault_cred(api, "prod", "pw-prod-123"), vault_cred(api, "", "pw-default-456")
    src = add_source(api, inv, "vaulted", vault_credential_ids=[prod["id"], default["id"]])
    assert set(src["vault_credential_ids"]) == {prod["id"], default["id"]}
    path = f"/inventories/{inv['id']}/sources/{src['id']}"
    assert api.patch(path, {"timeout_seconds": 60})["vault_credential_ids"] == src["vault_credential_ids"]
    prod2 = vault_cred(api, "prod")
    api.patch(path, {"vault_credential_ids": [prod["id"], prod2["id"]]}, expect=422)  # the same vault ID
    api.patch(
        path,
        {
            "vault_credential_ids": [
                api.post("/credentials", {"name": f"ssh-{uid()}", "username": "u", "password": "p"})["id"]
            ]
        },
        expect=422,
    )
    api.patch(path, {"vault_credential_ids": None}, expect=422)

    job = api.post(f"{path}/sync", {})
    try:
        _start(client, worker, job)
        spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
        assert vaults_of(spec) == {"prod": "pw-prod-123", "default": "pw-default-456"}
        parsed = _worker_spec().parse_any(spec)
        assert [v.id for v in parsed.vaults] == [v["id"] for v in spec["vaults"]] and "pw-prod-123" in parsed.secrets()
    finally:
        _finish(client, worker, job, status="failed", rc=1, event_count=0)

    uses = api.get(f"/credentials/{prod['id']}/usage")["uses"]
    assert {
        "kind": "inventory_source",
        "id": src["id"],
        "name": "vaulted",
        "role": "vault",
        "inventory_id": inv["id"],
    } in uses
    assert client.delete(f"/api/credentials/{prod['id']}", headers=admin).status_code == 409
    api.patch(path, {"vault_credential_ids": [default["id"]]})
    entries = client.get(
        "/api/audit", params={"action": "inventory_source.updated", "object": src["id"]}, headers=admin
    ).json()
    assert any(e["changes"].get("vault_credentials", {}).get("removed") == [prod["name"]] for e in entries["items"])
    api.delete(f"/credentials/{prod['id']}", expect=204)


def test_default_vault_credentials(api, setup, inv, client, worker):  # noqa: F811
    """A team's and an organization's defaults: a job gets its own vault credentials, then its team's, then its
    organization's, the first for each vault ID; playbook jobs and inventory syncs alike."""
    t = setup["template"]
    team = api.get(f"/teams/{t['team_id']}")
    org_id = team["organization_id"]
    org_owned = lambda vault_id, pw: vault_cred(api, vault_id, pw, organization_id=org_id)  # noqa: E731
    org_prod, org_shared = org_owned("prod", "pw-org-prod"), org_owned("shared", "pw-org-shared")
    team_prod, team_test = vault_cred(api, "prod", "pw-team-prod"), vault_cred(api, "test", "pw-team-test")
    own_test = vault_cred(api, "test", "pw-own-test")
    # The organization's defaults are every team's: only what the organization owns, each vault ID once.
    api.patch(f"/organizations/{org_id}", {"default_vault_credential_ids": [team_prod["id"]]}, expect=422)
    api.patch(
        f"/organizations/{org_id}",
        {"default_vault_credential_ids": [org_prod["id"], org_owned("prod", "x")["id"]]},
        expect=422,
    )
    api.patch(f"/teams/{team['id']}", {"default_vault_credential_ids": [setup["deploy"]["id"]]}, expect=422)

    def template_vaults():
        job = api.post(f"/templates/{t['id']}/launch", {})
        return vaults_of(client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json())

    src = add_source(api, inv, f"src-{uid()}")

    def sync_vaults():
        job = api.post(f"/inventories/{inv['id']}/sources/{src['id']}/sync", {})
        try:
            _start(client, worker, job)
            return vaults_of(client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json())
        finally:
            _finish(client, worker, job, status="failed", rc=1, event_count=0)

    try:
        o = api.patch(f"/organizations/{org_id}", {"default_vault_credential_ids": [org_prod["id"], org_shared["id"]]})
        assert set(o["default_vault_credential_ids"]) == {org_prod["id"], org_shared["id"]}
        assert template_vaults() == {"prod": "pw-org-prod", "shared": "pw-org-shared"}
        assert sync_vaults() == {"prod": "pw-org-prod", "shared": "pw-org-shared"}

        tm = api.patch(f"/teams/{team['id']}", {"default_vault_credential_ids": [team_prod["id"], team_test["id"]]})
        assert set(tm["default_vault_credential_ids"]) == {team_prod["id"], team_test["id"]}
        assert (
            api.patch(f"/teams/{team['id']}", {"description": "x"})["default_vault_credential_ids"]
            == tm["default_vault_credential_ids"]
        )
        expected = {"prod": "pw-team-prod", "test": "pw-team-test", "shared": "pw-org-shared"}
        assert template_vaults() == expected
        assert sync_vaults() == expected  # the inventory's team

        api.patch(f"/templates/{t['id']}", {"vault_credential_ids": [own_test["id"]]})
        assert template_vaults() == {**expected, "test": "pw-own-test"}

        uses = api.get(f"/credentials/{org_shared['id']}/usage")["uses"]
        assert [(u["kind"], u["role"]) for u in uses] == [("organization", "default vault credential")]
        assert [(u["kind"], u["role"]) for u in api.get(f"/credentials/{team_test['id']}/usage")["uses"]] == [
            ("team", "default vault credential")
        ]
        api.delete(f"/credentials/{org_shared['id']}", expect=409)
    finally:
        api.patch(f"/templates/{t['id']}", {"vault_credential_ids": []})
        api.patch(f"/teams/{team['id']}", {"default_vault_credential_ids": []})
        api.patch(f"/organizations/{org_id}", {"default_vault_credential_ids": []})
    assert template_vaults() == {} and sync_vaults() == {}
