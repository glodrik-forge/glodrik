# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A template's application credentials (docs: design/credentials-and-jump-hosts.md, Application credentials):
environment and NetBox credentials whose variables and files reach the playbook's environment."""

from __future__ import annotations

import uuid

from test_resources import api, setup  # noqa: F401 - fixtures


def uid() -> str:
    return uuid.uuid4().hex[:6]


def env_cred(api, entries):
    return api.post("/credentials", {"name": f"app-{uid()}", "kind": "environment", "environment": entries})


def test_template_application_credentials(api, setup, client, admin, worker):
    satellite = env_cred(
        api,
        [
            {"name": "SATELLITE_TOKEN", "value": "sat-s3cret"},
            {"name": "IPA_KEYTAB", "file": True, "value": "keytab-bytes"},
        ],
    )
    nb = api.post(
        "/credentials",
        {"name": f"nb-{uid()}", "kind": "netbox", "url": "https://netbox.example.com", "password": "nb-tok3n"},
    )
    t = setup["template"]
    assert t["application_credential_ids"] == []
    t = api.patch(f"/templates/{t['id']}", {"application_credential_ids": [satellite["id"], nb["id"]]})
    assert set(t["application_credential_ids"]) == {satellite["id"], nb["id"]}
    # Other changes keep them.
    assert set(api.patch(f"/templates/{t['id']}", {"limit": "targets"})["application_credential_ids"]) == {
        satellite["id"],
        nb["id"],
    }
    # The job's spec: the variables, and the files by their variable.
    job = api.post(f"/templates/{t['id']}/launch", {})
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert spec["environment"] == {
        "SATELLITE_TOKEN": "sat-s3cret",
        "NETBOX_API": "https://netbox.example.com",
        "NETBOX_TOKEN": "nb-tok3n",
    }
    assert spec["files"] == {"IPA_KEYTAB": "keytab-bytes"}
    # In the audit log by name.
    entries = client.get("/api/audit", params={"action": "template.updated", "object": t["id"]}, headers=admin).json()
    assert any(
        sorted(e["changes"].get("application_credentials", {}).get("added") or [])
        == sorted([satellite["name"], nb["name"]])
        for e in entries["items"]
    )
    # In use: not deleted.
    assert client.delete(f"/api/credentials/{nb['id']}", headers=admin).status_code == 409
    t = api.patch(f"/templates/{t['id']}", {"application_credential_ids": []})
    api.delete(f"/credentials/{nb['id']}")
    job = api.post(f"/templates/{t['id']}/launch", {})
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert spec["environment"] == {} and spec["files"] == {}


def test_the_platform_collections_connection_is_allowed(api):
    names = ("URL", "TOKEN", "USERNAME", "PASSWORD", "VALIDATE_CERTS", "CA_FILE")
    entries = [{"name": f"GLODRIK_{x}", "value": "x"} for x in names]
    api.post("/credentials", {"name": f"app-{uid()}", "kind": "environment", "environment": entries})


def test_bad_template_application_credentials(api, setup):
    path = f"/templates/{setup['template']['id']}"
    a = env_cred(api, [{"name": "SATELLITE_TOKEN", "value": "x"}])
    b = env_cred(api, [{"name": "SATELLITE_TOKEN", "value": "y"}])
    api.patch(path, {"application_credential_ids": [a["id"], b["id"]]}, expect=422)  # both set SATELLITE_TOKEN
    api.patch(path, {"application_credential_ids": [a["id"], a["id"]]}, expect=422)
    api.patch(path, {"application_credential_ids": [setup["deploy"]["id"]]}, expect=422)  # a machine credential
    api.patch(path, {"application_credential_ids": [str(uuid.uuid4())]}, expect=422)
    api.patch(path, {"application_credential_ids": None}, expect=422)
    # Glodrik's own variables can't be part of a credential.
    api.post(
        "/credentials",
        {"name": f"app-{uid()}", "kind": "environment", "environment": [{"name": "GLODRIK_JOB", "value": "0"}]},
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
            "application_credential_ids": [a["id"]],
        },
    )
    assert t2["application_credential_ids"] == [a["id"]]
