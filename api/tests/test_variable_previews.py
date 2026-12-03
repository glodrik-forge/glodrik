# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Variable previews (docs: design/variables-and-inventory.md, "Variable view"): asked for on a template, put on a
worker's queue, worked out there, read back with the names they refer to."""

from test_resources import api, setup  # noqa: F401 - fixtures


def test_variable_preview_round_trip(api, setup, client, worker):
    t = setup["template"]
    p = api.post(f"/templates/{t['id']}/variable-previews", {"host": "target9"})
    assert p["status"] == "pending" and p["worker"] == "w" and p["host"] == "target9"
    assert p["survey"] is False and p["result"] is None
    # On the worker's own queue, apart from its jobs.
    state = client.app.state
    entries = state.valkey.xrange(state.keys.previews("w"))
    assert any(f[b"preview_id"].decode() == p["id"] for _, f in entries)

    # Only a host of the template's inventory.
    api.post(f"/templates/{t['id']}/variable-previews", {"host": "nowhere"}, expect=422)

    # The worker takes it once: a playbook job's spec, as a launch would run now.
    r = client.post(f"/api/internal/variable-previews/{p['id']}/start", json={"worker": "other"}, headers=worker)
    assert r.status_code == 409
    r = client.post(f"/api/internal/variable-previews/{p['id']}/start", json={"worker": "w"}, headers=worker)
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["host"] == "target9"
    spec = got["spec"]
    assert spec["job_id"] == p["id"] and spec["playbook"] == "site.yml" and spec["extra_vars"] == {"a": 1}
    assert spec["limit"] == "targets" and "target9" in spec["inventory"]["hosts"]
    assert (
        client.post(
            f"/api/internal/variable-previews/{p['id']}/start", json={"worker": "w"}, headers=worker
        ).status_code
        == 409
    )
    assert api.get(f"/templates/{t['id']}/variable-previews/{p['id']}")["status"] == "running"

    # Its answer, with the names of what it refers to.
    result = {
        "ansible": "2.22.0",
        "error": None,
        "warnings": [],
        "plays": [
            {
                "name": "all",
                "hosts": "all",
                "applies": True,
                "error": None,
                "vars": {
                    "location": {
                        "value": "vienna",
                        "templated": False,
                        "replaced": [],
                        "from": {"layer": "inventory: host target9", "path": None, "line": None},
                    }
                },
            }
        ],
        "connection": {
            "credential": {"id": setup["deploy"]["id"], "from": "group targets"},
            "gateway": {"id": setup["dmz"]["id"], "from": "group backend"},
        },
    }
    r = client.post(
        f"/api/internal/variable-previews/{p['id']}/finish", json={"status": "done", "result": result}, headers=worker
    )
    assert r.status_code == 204, r.text
    done = api.get(f"/templates/{t['id']}/variable-previews/{p['id']}")
    assert done["status"] == "done" and done["result"]["plays"][0]["vars"]["location"]["value"] == "vienna"
    assert done["refs"] == {
        setup["deploy"]["id"]: {"name": setup["deploy"]["name"], "kind": "ssh"},
        setup["dmz"]["id"]: {"name": setup["dmz"]["name"], "kind": "gateway"},
    }
    assert (
        client.post(
            f"/api/internal/variable-previews/{p['id']}/finish", json={"status": "failed"}, headers=worker
        ).status_code
        == 409
    )


def test_variable_preview_vaults_and_failure(api, setup, client, worker):
    t = setup["template"]
    vault = api.post(
        "/credentials", {"name": f"vault-{t['id'][:6]}", "kind": "vault", "username": "prod", "password": "vault-pw"}
    )
    api.patch(f"/templates/{t['id']}", {"vault_credential_ids": [vault["id"]]})
    p = api.post(f"/templates/{t['id']}/variable-previews", {"host": "target8"})
    assert [(v["vault_id"], v["name"], v["kind"], v["source"]) for v in p["vaults"]] == [
        ("prod", vault["name"], "vault", "template")
    ]
    r = client.post(f"/api/internal/variable-previews/{p['id']}/start", json={"worker": "w"}, headers=worker)
    assert [v["id"] for v in r.json()["spec"]["vaults"]] == ["prod"]
    client.post(
        f"/api/internal/variable-previews/{p['id']}/finish",
        json={"status": "failed", "error": "Ansible couldn't load the playbook"},
        headers=worker,
    )
    failed = api.get(f"/templates/{t['id']}/variable-previews/{p['id']}")
    assert failed["status"] == "failed" and "couldn't load" in failed["error"]
    api.patch(f"/templates/{t['id']}", {"vault_credential_ids": []})
