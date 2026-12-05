# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""External runs: reporting tokens, the reporting endpoints, the reaper, and the collection's tarball
(external.py, docs: design/external-runs.md). The plugin itself is tested against a real ansible-playbook in the
system tests (test_external_runs.py)."""

from __future__ import annotations

import hashlib
import io
import json
import tarfile
import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, update
from sqlalchemy.orm import sessionmaker

from conftest import sign_in
from glodrik_api import lifecycle
from glodrik_api import models as m
from test_users import PASSWORD, make_user  # noqa: F401 - a fixture


def wait_for(cond, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if v := cond():
            return v
        time.sleep(0.1)
    raise AssertionError("timed out")


@pytest.fixture
def token(client, admin, default_team):
    r = client.post(
        "/api/report-tokens", json={"team_id": default_team["id"], "name": f"ctl-{uuid.uuid4().hex[:6]}"}, headers=admin
    )
    assert r.status_code == 201, r.text
    t = r.json()
    yield {**t, "headers": {"Authorization": f"Bearer {t['token']}"}}
    client.delete(f"/api/report-tokens/{t['id']}", headers=admin)


START = {
    "playbook": "playbooks/site.yml",
    "controller": "ctl1.example.com",
    "user": "ops",
    "cwd": "/srv/ansible",
    "ansible_version": "2.18.1",
    "plugin_version": "1.0.0",
    "check_mode": True,
    "limit": "web*",
    "tags": ["deploy"],
    "inventories": ["inventory/prod"],
    "git": {"commit": "a" * 40, "branch": "main", "remote": "https://git.example.com/ops.git", "dirty": True},
    "a_field_from_a_newer_plugin": 1,
}


def ev(counter, name="runner_on_ok", host="web1", **data):
    return {
        "counter": counter,
        "event": name,
        "stdout": f"ok: [{host}]",
        "event_data": {"host": host, "task": "Deploy", "task_uuid": "t1", "res": {"changed": True}, **data},
    }


def test_tokens_are_shown_once_and_hashed(client, admin, token, database_url):
    assert token["token"].startswith("glodrik_rt_")
    listed = client.get("/api/report-tokens", headers=admin).json()
    mine = next(t for t in listed if t["id"] == token["id"])
    assert "token" not in mine and mine["created_by"] == "admin" and mine["last_used_at"] is None
    engine = create_engine(database_url)
    with sessionmaker(engine)() as s:
        stored = s.get(m.ReportToken, uuid.UUID(token["id"]))
        assert stored.token_hash == hashlib.sha256(token["token"].encode()).hexdigest()
    engine.dispose()
    # Names are unique per team.
    again = client.post("/api/report-tokens", json={"team_id": token["team_id"], "name": token["name"]}, headers=admin)
    assert again.status_code == 409


def test_only_team_admins_manage_tokens(client, admin, token, make_user, default_team):  # noqa: F811
    user = make_user()
    headers = sign_in(client, user["username"], PASSWORD)
    assert client.get("/api/report-tokens", headers=headers).json() == []
    r = client.post("/api/report-tokens", json={"team_id": default_team["id"], "name": "x"}, headers=headers)
    assert r.status_code == 404  # the team isn't theirs to see
    assert client.delete(f"/api/report-tokens/{token['id']}", headers=headers).status_code == 404
    # A viewer of the team sees it, but may not create tokens.
    g = client.post(
        "/api/grants",
        json={"user_id": user["id"], "role": "viewer", "scope_type": "team", "scope_id": default_team["id"]},
        headers=admin,
    ).json()
    r = client.post("/api/report-tokens", json={"team_id": default_team["id"], "name": "x"}, headers=headers)
    assert r.status_code == 403
    # An admin of the team may.
    client.delete(f"/api/grants/{g['id']}", headers=admin)
    client.post(
        "/api/grants",
        json={"user_id": user["id"], "role": "admin", "scope_type": "team", "scope_id": default_team["id"]},
        headers=admin,
    )
    r = client.post(
        "/api/report-tokens", json={"team_id": default_team["id"], "name": f"x-{uuid.uuid4().hex[:4]}"}, headers=headers
    )
    assert r.status_code == 201
    assert any(t["id"] == token["id"] for t in client.get("/api/report-tokens", headers=headers).json())
    client.delete(f"/api/report-tokens/{r.json()['id']}", headers=headers)


def test_a_run(client, admin, token, default_team, settings):
    r = client.post("/api/external/runs", json=START, headers=token["headers"])
    assert r.status_code == 201, r.text
    run = r.json()
    assert run["url"] == (f"{settings.public_url}/jobs/{run['id']}" if settings.public_url else None)
    job = client.get(f"/api/jobs/{run['id']}", headers=admin).json()
    assert (job["kind"], job["status"], job["trigger"], job["team_id"]) == (
        "external",
        "running",
        "external",
        default_team["id"],
    )
    assert job["template_name"] == "site.yml" and job["playbook"] == "playbooks/site.yml" and job["limit"] == "web*"
    assert job["launched_by"] == "ops@ctl1.example.com" and job["template_id"] is None
    x = job["external"]
    assert x["controller"] == "ctl1.example.com" and x["git"]["dirty"] and x["token"] == token["name"]
    assert "a_field_from_a_newer_plugin" not in x

    # Events in batches, as the worker's; a batch again changes nothing; junk is refused.
    events = [ev(1, "playbook_on_start"), ev(2), ev(3, host="web2", res={"changed": False})]
    out = client.post(
        f"/api/external/runs/{run['id']}/events",
        headers=token["headers"],
        json={"events": [*events, {"counter": "x"}, {"counter": 4, "event": "rm -rf"}]},
    ).json()
    assert out == {"accepted": 3, "refused": 2}
    client.post(f"/api/external/runs/{run['id']}/events", headers=token["headers"], json={"events": events[1:]})
    stored = wait_for(
        lambda: (e := client.get(f"/api/jobs/{run['id']}/events", headers=admin).json()) and len(e) == 3 and e
    )
    assert [e["counter"] for e in stored] == [1, 2, 3] and stored[1]["host"] == "web1"
    # An empty batch: still alive.
    assert client.post(f"/api/external/runs/{run['id']}/events", headers=token["headers"], json={}).status_code == 202

    fin = client.post(
        f"/api/external/runs/{run['id']}/finish",
        headers=token["headers"],
        json={"status": "failed", "rc": 2, "event_count": 3},
    )
    assert fin.status_code == 200
    job = client.get(f"/api/jobs/{run['id']}", headers=admin).json()
    assert (job["status"], job["rc"], job["event_count"]) == ("failed", 2, 3) and job["finished_at"]
    # Finished: no more events, no second finish.
    assert client.post(f"/api/external/runs/{run['id']}/events", headers=token["headers"], json={}).status_code == 409
    assert (
        client.post(
            f"/api/external/runs/{run['id']}/finish", headers=token["headers"], json={"status": "successful"}
        ).status_code
        == 409
    )
    # Glodrik can't stop or launch it again.
    assert client.post(f"/api/jobs/{run['id']}/cancel", headers=admin).status_code == 409
    assert client.post(f"/api/jobs/{run['id']}/relaunch", headers=admin, json={}).status_code == 409
    # In the job runs list, with its hosts, and by the "external" filter.
    runs = client.get("/api/job-runs", params={"template": "external", "id": run["id"]}, headers=admin).json()
    assert runs["total"] == 1 and runs["items"][0]["hosts"]["processed"] == 2
    assert client.get("/api/job-runs", params={"template": "sync", "id": run["id"]}, headers=admin).json()["total"] == 0
    # Audited, with the token as the actor.
    entries = client.get("/api/audit", params={"action": "job.reported"}, headers=admin).json()["items"]
    e = next(e for e in entries if e["object_id"] == run["id"])
    assert e["actor_name"] == f"reporting token {token['name']}" and e["changes"]["controller"] == "ctl1.example.com"
    tokens = client.get("/api/report-tokens", headers=admin).json()
    assert next(t for t in tokens if t["id"] == token["id"])["last_used_at"]


def test_tokens_only_reach_their_runs(client, admin, token, default_team):
    run = client.post("/api/external/runs", json=START, headers=token["headers"]).json()
    other = client.post(
        "/api/report-tokens", json={"team_id": default_team["id"], "name": f"o-{uuid.uuid4().hex[:6]}"}, headers=admin
    ).json()
    oh = {"Authorization": f"Bearer {other['token']}"}
    assert client.post(f"/api/external/runs/{run['id']}/events", headers=oh, json={}).status_code == 404
    assert (
        client.post(f"/api/external/runs/{run['id']}/finish", headers=oh, json={"status": "successful"}).status_code
        == 404
    )
    # Nor a playbook job, nor anything else of the API.
    assert client.get("/api/jobs", headers=token["headers"]).status_code == 401
    assert client.get("/api/me", headers=token["headers"]).status_code == 401
    # A user's session, the worker's token or nonsense don't report.
    assert client.post("/api/external/runs", json=START, headers=admin).status_code == 401
    assert (
        client.post("/api/external/runs", json=START, headers={"Authorization": "Bearer glodrik_rt_nope"}).status_code
        == 401
    )
    # A revoked token is refused at once.
    client.delete(f"/api/report-tokens/{other['id']}", headers=admin)
    assert client.post("/api/external/runs", json=START, headers=oh).status_code == 401
    client.post(f"/api/external/runs/{run['id']}/finish", headers=token["headers"], json={"status": "successful"})


def test_quiet_runs_end(client, admin, token, database_url):
    app_state = client.app.state
    run = client.post("/api/external/runs", json=START, headers=token["headers"]).json()
    engine = create_engine(database_url)
    with engine.begin() as c:
        c.execute(
            update(m.Job)
            .where(m.Job.id == uuid.UUID(run["id"]))
            .values(reported_at=datetime.now(UTC) - timedelta(minutes=11))
        )
    engine.dispose()
    lifecycle.reap(app_state.sessions, app_state.valkey, app_state.keys)
    job = client.get(f"/api/jobs/{run['id']}", headers=admin).json()
    assert job["status"] == "error" and "stopped reporting: no word from ctl1.example.com" in job["error"]


def test_events_are_cut_to_size(client, admin, token):
    run = client.post("/api/external/runs", json=START, headers=token["headers"]).json()
    big = ev(1, host="h" * 400, res={"stdout": "x" * 2_000_000})
    assert (
        client.post(f"/api/external/runs/{run['id']}/events", headers=token["headers"], json={"events": [big]}).json()[
            "accepted"
        ]
        == 1
    )
    stored = wait_for(lambda: client.get(f"/api/jobs/{run['id']}/events", headers=admin).json())
    assert len(stored[0]["host"]) == 253
    client.post(f"/api/external/runs/{run['id']}/finish", headers=token["headers"], json={"status": "successful"})


GALAXY_YML = """---
namespace: glodrik
name: report
version: 1.2.3
readme: README.md
authors:
  - Glodrik
dependencies: {}
build_ignore:
  - .github
  - REUSE.toml
  - '*.toml'
...
"""


@pytest.fixture
def collection_dir(tmp_path, monkeypatch):
    """A checkout of the collection's repository, as the image has it."""
    root = tmp_path / "collection"
    for name, text in {
        "galaxy.yml": GALAXY_YML,
        "README.md": "# glodrik.report\n",
        "plugins/callback/report.py": "# the plugin\n",
        "meta/runtime.yml": "---\nrequires_ansible: '>=2.15.0'\n",
        ".github/workflows/ci.yml": "---\n",
        "REUSE.toml": "version = 1\n",
        "ruff.toml": "line-length = 120\n",
        "plugins/callback/__pycache__/report.cpython-315.pyc": "",
        "tests/output/x": "",
    }.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    monkeypatch.setenv("GLODRIK_COLLECTION_DIR", str(root))
    return root


def test_no_collection(client, monkeypatch):
    monkeypatch.delenv("GLODRIK_COLLECTION_DIR", raising=False)
    assert client.get("/api/external/collection").status_code == 404


def test_the_collection(client, collection_dir):
    r = client.get("/api/external/collection")
    assert r.status_code == 200 and r.headers["content-type"] == "application/gzip"
    assert 'filename="glodrik-report-' in r.headers["content-disposition"]
    with tarfile.open(fileobj=io.BytesIO(r.content)) as tar:
        names = tar.getnames()
        manifest = json.load(tar.extractfile("MANIFEST.json"))
        files_raw = tar.extractfile("FILES.json").read()
        files = json.loads(files_raw)
        contents = {n: tar.extractfile(n).read() for n in names if tar.getmember(n).isfile()}
    assert names[:2] == ["MANIFEST.json", "FILES.json"] and "plugins/callback/report.py" in names
    assert sorted(names) == sorted(
        [
            "MANIFEST.json",
            "FILES.json",
            "README.md",
            "meta",
            "meta/runtime.yml",
            "plugins",
            "plugins/callback",
            "plugins/callback/report.py",
        ]
    )  # nor galaxy.yml, nor what build_ignore names
    info = manifest["collection_info"]
    assert (info["namespace"], info["name"], info["version"]) == ("glodrik", "report", "1.2.3")
    assert r.headers["content-disposition"].endswith('glodrik-report-1.2.3.tar.gz"')
    assert manifest["file_manifest_file"]["chksum_sha256"] == hashlib.sha256(files_raw).hexdigest()
    for f in files["files"]:
        if f["ftype"] == "file":
            assert hashlib.sha256(contents[f["name"]]).hexdigest() == f["chksum_sha256"], f["name"]


def test_notifications_describe_external_runs(client, admin, token, default_team):
    """A run's notification (as previewed): an external run, its failed task with the output, its git revision."""
    good = "https://hooks.slack.com/services/T0001/B0001/secretsecret"
    n = client.post(
        "/api/notifiers",
        headers=admin,
        json={
            "name": f"slack-{uuid.uuid4().hex[:6]}",
            "kind": "slack",
            "webhook_url": good,
            "team_id": default_team["id"],
        },
    ).json()
    run = client.post("/api/external/runs", json=START, headers=token["headers"]).json()
    failed = {
        "counter": 3,
        "event": "runner_on_failed",
        "stdout": "fatal: [web1]: FAILED! => {}",
        "event_data": {
            "host": "web1",
            "task": "Deploy",
            "task_uuid": "t1",
            "task_path": "/srv/ansible/site.yml:7",
            "res": {"msg": "it broke"},
            "play": "Web",
        },
    }
    client.post(
        f"/api/external/runs/{run['id']}/events",
        headers=token["headers"],
        json={"events": [ev(1, "playbook_on_start"), ev(2, "playbook_on_task_start"), failed]},
    )
    wait_for(lambda: len(client.get(f"/api/jobs/{run['id']}/events", headers=admin).json()) == 3)
    client.post(
        f"/api/external/runs/{run['id']}/finish",
        headers=token["headers"],
        json={"status": "failed", "rc": 2, "event_count": 3},
    )
    r = client.get(f"/api/notifiers/{n['id']}/preview", params={"job_id": run["id"]}, headers=admin)
    assert r.status_code == 200, r.text
    text = json.dumps(r.json())
    assert "External run failed" in text and "Deploy" in text and "main" in text and "aaaaaaa" in text
    client.delete(f"/api/notifiers/{n['id']}", headers=admin)
