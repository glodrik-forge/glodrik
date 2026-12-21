# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Launch through the API, run on the worker, events stored and streamed."""

from __future__ import annotations

import json
import uuid

import pytest

from conftest import EE, HERE
from test_projects import PASSPHRASE, git  # noqa: F401 - the fixture


@pytest.fixture(scope="module")
def template(api):
    """Templates for localhost playbooks; the inventory's host is never contacted."""
    n = uuid.uuid4().hex[:6]
    inv = api.call("POST", "/inventories", {"name": f"sys-{n}"})
    api.call("POST", f"/inventories/{inv['id']}/hosts", {"name": "unused", "address": "192.0.2.1"})
    proj = api.call("POST", "/projects", {"name": f"sys-{n}", "path": str(HERE / "project")})

    def make(playbook):
        return api.call(
            "POST",
            "/templates",
            {
                "name": f"sys-{n}-{uuid.uuid4().hex[:4]}-{playbook}",
                "project_id": proj["id"],
                "playbook": playbook,
                "limit": "all",
                "prompts": ["extra_vars"],
                "inventory_id": inv["id"],
                "execution_environment_id": api.ee(EE),
            },
        )

    return make


def test_successful_job(api, template):
    t = template("hello.yml")
    job = api.call("POST", f"/templates/{t['id']}/launch", {"extra_vars": {"greeting": "servus"}})
    assert job["status"] == "pending"
    done = api.wait_finished(job["id"])
    assert (done["status"], done["rc"], done["error"]) == ("successful", 0, None), done
    assert done["worker"] == "system-test" and done["ee_digest"].startswith("sha256:")
    assert done["scope"] == []  # localhost needs no connection
    assert done["certificate_issued_at"] is None  # no gateway, no certificate

    events = api.call("GET", f"/jobs/{job['id']}/events")
    assert len(events) == done["event_count"] > 0
    hello = next(e for e in events if e["event"] == "runner_on_ok" and e["task"] == "Say hello")
    assert hello["data"]["event_data"]["res"]["stdout"] == "hello-from-glodrik"
    assert "greeting=servus" in "\n".join(e["stdout"] for e in events)
    assert [e["counter"] for e in events] == sorted(e["counter"] for e in events)

    sse = api.stream(f"/jobs/{job['id']}/events/stream")
    assert sse.count("event: job_event") == len(events)
    assert sse.rstrip().endswith('"status": "successful", "rc": 0}')


def test_run_options_reach_ansible(api, template):
    """Check mode and start at task, as the template sets them, reach ansible-playbook through ansible-runner."""
    t = template("hello.yml")
    api.call("PATCH", f"/templates/{t['id']}", {"check_mode": True, "diff_mode": True})
    done = api.wait_finished(api.call("POST", f"/templates/{t['id']}/launch", {})["id"])
    assert (done["status"], done["check_mode"]) == ("successful", True), done
    results = {e["task"]: e["event"] for e in api.call("GET", f"/jobs/{done['id']}/events") if e.get("task")}
    assert results["Say hello"] == "runner_on_skipped"  # command doesn't run in check mode

    api.call("PATCH", f"/templates/{t['id']}", {"check_mode": False, "start_at_task": "Show a variable"})
    done = api.wait_finished(api.call("POST", f"/templates/{t['id']}/launch", {})["id"])
    assert done["status"] == "successful", done
    tasks = {e["task"] for e in api.call("GET", f"/jobs/{done['id']}/events") if e.get("task")}
    assert "Show a variable" in tasks and "Say hello" not in tasks


def test_failed_job(api, template):
    t = template("fail.yml")
    done = api.wait_finished(api.call("POST", f"/templates/{t['id']}/launch", {})["id"])
    assert (done["status"], done["rc"]) == ("failed", 2)
    events = api.call("GET", f"/jobs/{done['id']}/events")
    assert any(e["event"] == "runner_on_failed" for e in events)


def test_job_that_cannot_run(api, template):
    t = template("hello.yml")
    api.call("PATCH", f"/templates/{t['id']}", {"playbook": "missing.yml"})
    done = api.wait_finished(api.call("POST", f"/templates/{t['id']}/launch", {})["id"])
    assert done["status"] == "error" and "missing.yml" in done["error"]


def test_job_behind_an_unreachable_gateway(api, tmp_path):
    """A job whose hosts connect through a gateway the worker can't reach doesn't start: an error naming the gateway.
    The worker's checks of it (every heartbeat) make it unreachable on the topology."""
    import subprocess
    import time

    n = uuid.uuid4().hex[:6]
    key = tmp_path / "id"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
    cred = api.call(
        "POST", "/credentials", {"name": f"gw-down-{n}", "username": "deploy", "ssh_private_key": key.read_text()}
    )
    gw = api.call("POST", "/gateways", {"name": f"gw-down-{n}", "address": "127.0.0.1", "port": 1})
    inv = api.call("POST", "/inventories", {"name": f"gw-down-{n}"})
    api.call("POST", f"/inventories/{inv['id']}/hosts", {"name": "far", "address": "192.0.2.5"})
    api.call(
        "POST",
        f"/inventories/{inv['id']}/groups",
        {"name": "targets", "hosts": ["far"], "credential_id": cred["id"], "gateway_id": gw["id"]},
    )
    proj = api.call("POST", "/projects", {"name": f"gw-down-{n}", "path": str(HERE / "project")})
    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"gw-down-{n}",
            "project_id": proj["id"],
            "playbook": "reach.yml",
            "limit": "all",
            "prompts": ["extra_vars"],
            "inventory_id": inv["id"],
            "execution_environment_id": api.ee(EE),
        },
    )
    done = api.wait_finished(api.call("POST", f"/templates/{t['id']}/launch", {"extra_vars": {"probe": []}})["id"])
    assert done["status"] == "error", done
    assert f"gateway gw-down-{n} (127.0.0.1:1) can't be reached from this worker: connection refused" in done["error"]
    assert done["certificate_issued_at"] is None
    deadline = time.monotonic() + 60
    while (state := next(g for g in api.call("GET", "/topology")["gateways"] if g["id"] == gw["id"]))[
        "status"
    ] != "down":
        assert time.monotonic() < deadline, state
        time.sleep(2)
    assert [(c["worker"], c["ok"], c["error"]) for c in state["checks"]] == [
        ("system-test", False, "connection refused")
    ]


def test_job_on_a_gateway_group_none_reachable(api, tmp_path):
    """A job on an inventory whose gateway is a group gets a member its worker reaches; with every member down (the
    worker's checks), it doesn't start: an error naming each member and why."""
    import subprocess
    import time

    n = uuid.uuid4().hex[:6]
    key = tmp_path / "id"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
    cred = api.call(
        "POST", "/credentials", {"name": f"pool-{n}", "username": "deploy", "ssh_private_key": key.read_text()}
    )
    members = [
        api.call("POST", "/gateways", {"name": f"pool-{i}-{n}", "address": "127.0.0.1", "port": i}) for i in (1, 2)
    ]
    pool = api.call(
        "POST", "/gateways", {"name": f"pool-{n}", "kind": "group", "member_ids": [g["id"] for g in members]}
    )
    inv = api.call("POST", "/inventories", {"name": f"pool-{n}", "gateway_id": pool["id"]})
    api.call(
        "POST", f"/inventories/{inv['id']}/hosts", {"name": "far", "address": "192.0.2.5", "credential_id": cred["id"]}
    )
    proj = api.call("POST", "/projects", {"name": f"pool-{n}", "path": str(HERE / "project")})
    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"pool-{n}",
            "project_id": proj["id"],
            "playbook": "reach.yml",
            "limit": "all",
            "prompts": ["extra_vars"],
            "inventory_id": inv["id"],
            "execution_environment_id": api.ee(EE),
        },
    )
    deadline = time.monotonic() + 60
    while (state := next(g for g in api.call("GET", "/topology")["gateways"] if g["id"] == pool["id"]))[
        "status"
    ] != "down":
        assert time.monotonic() < deadline, state
        time.sleep(2)
    done = api.wait_finished(api.call("POST", f"/templates/{t['id']}/launch", {"extra_vars": {"probe": []}})["id"])
    assert done["status"] == "error", done
    assert f"gateway group pool-{n}: no member is reachable from worker system-test" in done["error"]
    for g in members:
        assert f"{g['name']}: connection refused" in done["error"]
    assert done["certificate_issued_at"] is None


def test_application_credentials(api, template):
    """A template's application credentials reach the playbook's environment, a file by its path; the values
    are masked in the output."""
    token, key = f"app-tok3n-{uuid.uuid4().hex[:8]}", f"app-key-{uuid.uuid4().hex[:8]}"
    cred = api.call(
        "POST",
        "/credentials",
        {
            "name": f"app-{uuid.uuid4().hex[:6]}",
            "kind": "environment",
            "team_id": api.team["id"],
            "environment": [{"name": "APP_TOKEN", "value": token}, {"name": "APP_KEYFILE", "file": True, "value": key}],
        },
    )
    t = template("application.yml")
    api.call("PATCH", f"/templates/{t['id']}", {"application_credential_ids": [cred["id"]]})
    done = api.wait_finished(api.call("POST", f"/templates/{t['id']}/launch", {})["id"])
    assert done["status"] == "successful", done
    out = "\n".join(e["stdout"] for e in api.call("GET", f"/jobs/{done['id']}/events"))
    assert "token=$masked$" in out and "file=$masked$" in out
    assert token not in out and key not in out


def test_masked_patterns(api, template):
    """What looks like a secret is masked though no credential holds it: the built-in detectors and the settings'
    own patterns, in the stored output and its event data."""
    api.call("PATCH", "/settings", {"mask_patterns": [r"CUST-\d{6}"]})
    try:
        done = api.wait_finished(api.call("POST", f"/templates/{template('patterns.yml')['id']}/launch", {})["id"])
    finally:
        api.call("PATCH", "/settings", {"mask_patterns": []})
    assert done["status"] == "successful", done
    events = api.call("GET", f"/jobs/{done['id']}/events")
    out = json.dumps(events)
    assert "ghp_a1B2" not in out and "hunter2-plain" not in out and "CUST-123456" not in out
    res = {e["task"]: e["data"]["event_data"].get("res", {}) for e in events if e["event"] == "runner_on_ok"}
    assert res["A token in a message"]["msg"] == "using $masked$ to clone"
    assert res["A variable named like a password"]["db_password"] == "$masked$"
    assert res["The settings' own pattern"]["msg"] == "customer $masked$"


def test_key_with_a_passphrase(api, git):  # noqa: F811 - git: the fixture
    """A machine credential's key with a passphrase logs in (to the git server, whose shell then refuses the
    command). With the wrong passphrase the job runs, its host is unreachable and a warning names the credential."""
    n = uuid.uuid4().hex[:6]
    name = f"locked-{n}"
    login = {"name": name, "username": "git", "ssh_private_key": git.key.read_text(), "ssh_key_passphrase": PASSPHRASE}
    cred = api.call("POST", "/credentials", login)
    address, port = git.ssh_url.removeprefix("ssh://git@").split("/")[0].split(":")
    inv = api.call("POST", "/inventories", {"name": name})
    api.call("POST", f"/inventories/{inv['id']}/hosts", {"name": "target", "address": address, "port": int(port)})
    proj = api.call("POST", "/projects", {"name": name, "path": str(HERE / "project")})
    t = api.call(
        "POST",
        "/templates",
        {
            "name": name,
            "project_id": proj["id"],
            "playbook": "login.yml",
            "limit": "all",
            "inventory_id": inv["id"],
            "credential_id": cred["id"],
            "execution_environment_id": api.ee(EE),
        },
    )
    done = api.wait_finished(api.call("POST", f"/templates/{t['id']}/launch", {})["id"])
    out = "\n".join(e["stdout"] for e in api.call("GET", f"/jobs/{done['id']}/events"))
    assert (done["status"], done["warnings"]) == ("successful", []), out
    assert PASSPHRASE not in out

    api.call("PATCH", f"/credentials/{cred['id']}", {"ssh_key_passphrase": "wrong"})
    done = api.wait_finished(api.call("POST", f"/templates/{t['id']}/launch", {})["id"])
    out = "\n".join(e["stdout"] for e in api.call("GET", f"/jobs/{done['id']}/events"))
    assert done["status"] == "failed" and "Permission denied" in out, out
    assert done["warnings"] == [
        f"Credential {name}: the key passphrase doesn't unlock its SSH key, so the key isn't used."
    ]
