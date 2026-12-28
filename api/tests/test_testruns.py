# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Personal API tokens and test runs of a working copy (testruns.py)."""

from __future__ import annotations

import hashlib
import io
import tarfile
import uuid
import zipfile
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, func, select, update
from sqlalchemy.orm import sessionmaker

from conftest import sign_in
from glodrik_api import lifecycle, testruns
from glodrik_api import models as m
from test_users import PASSWORD, make_user  # noqa: F401 - a fixture


def tarball(files: dict[str, bytes], links: dict[str, str] | None = None) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data in files.items():
            ti = tarfile.TarInfo(name)
            ti.size = len(data)
            tar.addfile(ti, io.BytesIO(data))
        for name, target in (links or {}).items():
            ti = tarfile.TarInfo(name)
            ti.type, ti.linkname = tarfile.SYMTYPE, target
            tar.addfile(ti)
    return buf.getvalue()


COPY = tarball({"site.yml": b"- hosts: all\n  tasks: []\n", "roles/x/tasks/main.yml": b"[]\n"})


def upload_info(data: bytes) -> dict:
    return {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}


@pytest.fixture
def inventory(client, admin, default_team):
    r = client.post(
        "/api/inventories", json={"name": f"tr-{uuid.uuid4().hex[:6]}", "team_id": default_team["id"]}, headers=admin
    )
    assert r.status_code == 201, r.text
    inv = r.json()
    client.post(f"/api/inventories/{inv['id']}/hosts", json={"name": "web1", "address": "192.0.2.10"}, headers=admin)
    r = client.post(
        "/api/execution-environments",
        json={"name": f"ee-{uuid.uuid4().hex[:6]}", "image": "quay.io/x/ee:1", "team_id": default_team["id"]},
        headers=admin,
    )
    assert r.status_code == 201, r.text
    inv["ee_id"] = r.json()["id"]
    return inv


def body(inventory, data=COPY, **kw) -> dict:
    return {
        "inventory_id": inventory["id"],
        "playbook": "site.yml",
        "execution_environment_id": inventory["ee_id"],
        "upload": upload_info(data),
        "external": {
            "controller": "laptop",
            "user": "dev",
            "cwd": "/home/dev/ops",
            "git": {"commit": "c" * 40, "dirty": True},
            "junk": 1,
        },
        **kw,
    }


def test_api_tokens(client, admin, make_user, database_url):  # noqa: F811
    user = make_user()
    headers = sign_in(client, user["username"], PASSWORD)
    r = client.post("/api/me/tokens", json={"name": "laptop", "expires_days": 30}, headers=headers)
    assert r.status_code == 201, r.text
    tok = r.json()
    assert tok["token"].startswith("glodrik_pat_") and tok["expires_at"]
    th = {"Authorization": f"Bearer {tok['token']}"}
    # The token acts as its user, everywhere a session does.
    assert client.get("/api/me", headers=th).json()["username"] == user["username"]
    listed = client.get("/api/me/tokens", headers=headers).json()
    assert [t["name"] for t in listed] == ["laptop"] and "token" not in listed[0] and listed[0]["last_used_at"]
    assert client.post("/api/me/tokens", json={"name": "laptop"}, headers=headers).status_code == 409
    # Not another user's, and not the worker's endpoints.
    assert client.delete(f"/api/me/tokens/{tok['id']}", headers=admin).status_code == 404
    assert client.get("/api/internal/jobs/x/spec", headers=th).status_code in (401, 403)
    # Expired, or its user disabled: refused.
    engine = create_engine(database_url)
    with engine.begin() as c:
        c.execute(
            update(m.ApiToken)
            .where(m.ApiToken.id == uuid.UUID(tok["id"]))
            .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
    assert client.get("/api/me", headers=th).status_code == 401
    with engine.begin() as c:
        c.execute(update(m.ApiToken).where(m.ApiToken.id == uuid.UUID(tok["id"])).values(expires_at=None))
    assert client.get("/api/me", headers=th).status_code == 200
    client.patch(f"/api/users/{user['id']}", json={"disabled": True}, headers=admin)
    assert client.get("/api/me", headers=th).status_code == 401
    client.patch(f"/api/users/{user['id']}", json={"disabled": False}, headers=admin)
    headers = sign_in(client, user["username"], PASSWORD)
    # Revoked: refused at once.
    assert client.delete(f"/api/me/tokens/{tok['id']}", headers=headers).status_code == 204
    assert client.get("/api/me", headers=th).status_code == 401
    with sessionmaker(engine)() as s:
        assert s.scalar(select(func.count()).select_from(m.ApiToken).where(m.ApiToken.token_hash == tok["token"])) == 0
    engine.dispose()
    entries = client.get("/api/audit", params={"action": "api_token.created"}, headers=admin).json()["items"]
    assert any(e["object_name"] == user["username"] and e["changes"]["token"] == "laptop" for e in entries)


def test_a_test_run(client, admin, inventory, worker, valkey_client, settings):
    r = client.post(
        "/api/test-runs",
        json=body(inventory, limit="web*", extra_vars={"x": 1}, delegate_hosts=["web1"]),
        headers=admin,
    )
    assert r.status_code == 201, r.text
    job = r.json()
    assert (job["kind"], job["trigger"], job["status"], job["template_id"]) == ("playbook", "cli", "waiting", None)
    assert job["template_name"] == "site.yml" and job["inventory_id"] == inventory["id"] and job["limit"] == "web*"
    assert job["external"]["controller"] == "laptop" and "junk" not in job["external"]
    # The upload: the announced one only, once, by whoever created the run.
    url = f"/api/test-runs/{job['id']}/upload"
    other = tarball({"site.yml": b"other"})
    assert client.put(url, content=other, headers=admin).status_code == 422
    r = client.put(url, content=COPY, headers=admin)
    assert r.status_code == 200, r.text
    job = r.json()
    assert job["status"] == "pending" and job["assigned_worker"] == "w" and job["external"]["upload"]["files"] == 2
    assert client.put(url, content=COPY, headers=admin).status_code == 409
    # The worker's spec: the upload instead of a project, the run's settings as a template's.
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert spec["upload"] == upload_info(COPY) and "project_dir" not in spec and spec["playbook"] == "site.yml"
    assert spec["ee_image"] == "quay.io/x/ee:1" and spec["delegate_hosts"] == ["web1"] and spec["limit"] == "web*"
    assert list(spec["inventory"]["hosts"]) == ["web1"] and spec["extra_vars"] == {"x": 1}
    got = client.get(f"/api/internal/jobs/{job['id']}/upload", headers=worker)
    assert got.status_code == 200 and got.content == COPY
    assert client.get(f"/api/internal/jobs/{job['id']}/upload", headers=admin).status_code == 403
    # Runs, then ends: the upload is gone, its hash stays.
    client.post(f"/api/internal/jobs/{job['id']}/start", json={"worker": "w"}, headers=worker)
    client.post(f"/api/internal/jobs/{job['id']}/finish", json={"status": "successful", "rc": 0}, headers=worker)
    assert client.get(f"/api/internal/jobs/{job['id']}/upload", headers=worker).status_code == 404
    done = client.get(f"/api/jobs/{job['id']}", headers=admin).json()
    assert done["status"] == "successful" and done["external"]["upload"]["sha256"] == upload_info(COPY)["sha256"]
    # Not launched again; filtered as cli; audited.
    assert client.post(f"/api/jobs/{job['id']}/relaunch", json={}, headers=admin).status_code == 409
    runs = client.get("/api/job-runs", params={"trigger": "cli", "id": job["id"]}, headers=admin).json()
    assert runs["total"] == 1
    entries = client.get("/api/audit", params={"action": "job.test_run"}, headers=admin).json()["items"]
    e = next(e for e in entries if e["object_id"] == job["id"])
    assert e["changes"]["sha256"] == upload_info(COPY)["sha256"] and e["changes"]["controller"] == "laptop"
    assert not client.get(
        "/api/audit", params={"action": "template.launched", "object": job["id"]}, headers=admin
    ).json()["items"]


def test_requirements(client, admin, inventory, worker, default_team):
    """The copy's requirements files are installed by default, from the organization's Galaxy servers; the CLI can
    turn it off."""
    org = default_team["organization_id"]
    r = client.post(
        "/api/credentials",
        json={
            "name": f"hub-{uuid.uuid4().hex[:6]}",
            "kind": "galaxy",
            "url": "https://hub.corp/api/galaxy/",
            "password": "hub-t0ken",
            "organization_id": org,
        },
        headers=admin,
    )
    assert r.status_code == 201, r.text
    hub = r.json()
    assert (
        client.patch(
            f"/api/organizations/{org}", json={"galaxy_credential_ids": [hub["id"]]}, headers=admin
        ).status_code
        == 200
    )
    try:
        specs = []
        for kw in ({}, {"install_requirements": False}):
            job = client.post("/api/test-runs", json=body(inventory, **kw), headers=admin).json()
            assert job["external"]["install_requirements"] == kw.get("install_requirements", True)
            assert client.put(f"/api/test-runs/{job['id']}/upload", content=COPY, headers=admin).status_code == 200
            specs.append(client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json())
        on, off = specs
        assert on["install_requirements"] is True
        assert on["galaxy"] == [{"url": "https://hub.corp/api/galaxy/", "auth_url": None, "token": "hub-t0ken"}]
        assert "install_requirements" not in off and "galaxy" not in off
        entries = client.get("/api/audit", params={"action": "job.test_run"}, headers=admin).json()["items"]
        assert entries[0]["changes"]["install_requirements"] is False
    finally:
        client.patch(f"/api/organizations/{org}", json={"galaxy_credential_ids": []}, headers=admin)


def test_who_may_test(client, admin, inventory, make_user, default_team):  # noqa: F811
    user = make_user()
    headers = sign_in(client, user["username"], PASSWORD)

    def grant(role):
        return client.post(
            "/api/grants",
            json={"user_id": user["id"], "role": role, "scope_type": "team", "scope_id": default_team["id"]},
            headers=admin,
        ).json()

    assert client.post("/api/test-runs", json=body(inventory), headers=headers).status_code == 404  # can't see it
    g = grant("editor")  # may edit, launch and use: still no test runs
    r = client.post("/api/test-runs", json=body(inventory), headers=headers)
    assert r.status_code == 403 and "Tester" in r.json()["detail"]
    client.delete(f"/api/grants/{g['id']}", headers=admin)
    grant("tester")
    r = client.post("/api/test-runs", json=body(inventory), headers=headers)
    assert r.status_code == 201, r.text
    job = r.json()
    # Only its creator uploads.
    assert client.put(f"/api/test-runs/{job['id']}/upload", content=COPY, headers=admin).status_code == 404
    assert client.put(f"/api/test-runs/{job['id']}/upload", content=COPY, headers=headers).status_code == 200
    # Its creator cancels it, as would another tester or an admin; a mere viewer can't.
    viewer = make_user()
    client.post(
        "/api/grants",
        json={"user_id": viewer["id"], "role": "viewer", "scope_type": "team", "scope_id": default_team["id"]},
        headers=admin,
    )
    vh = sign_in(client, viewer["username"], PASSWORD)
    assert client.post(f"/api/jobs/{job['id']}/cancel", headers=vh).status_code == 403
    assert client.post(f"/api/jobs/{job['id']}/cancel", headers=headers).json()["status"] == "canceled"


def test_bad_test_runs(client, admin, inventory, default_team):
    org_inv = client.post(
        "/api/inventories",
        json={"name": f"org-{uuid.uuid4().hex[:6]}", "organization_id": default_team["organization_id"]},
        headers=admin,
    ).json()
    org_inv["ee_id"] = inventory["ee_id"]
    r = client.post("/api/test-runs", json=body(org_inv), headers=admin)
    assert r.status_code == 422 and "team_id" in r.json()["detail"]
    assert (
        client.post("/api/test-runs", json=body(org_inv, team_id=default_team["id"]), headers=admin).status_code == 201
    )
    assert client.post("/api/test-runs", json=body(inventory, playbook="../x.yml"), headers=admin).status_code == 422
    assert (
        client.post(
            "/api/test-runs", json=body(inventory, extra_vars={"ansible_user": "root"}), headers=admin
        ).status_code
        == 422
    )
    huge = body(inventory)
    huge["upload"]["size"] = 10**10
    assert client.post("/api/test-runs", json=huge, headers=admin).status_code == 413
    # Archives that would reach outside their directory are refused.
    for files, links in (({"../evil": b"x"}, None), ({"/etc/evil": b"x"}, None), ({}, {"link": "../../etc/passwd"})):
        data = tarball(files, links)
        job = client.post("/api/test-runs", json=body(inventory, data=data), headers=admin).json()
        r = client.put(f"/api/test-runs/{job['id']}/upload", content=data, headers=admin)
        assert r.status_code == 422 and "outside" in r.json()["detail"], r.text
        # That copy never gets better: the run ends at once, with the reason.
        out = client.get(f"/api/jobs/{job['id']}", headers=admin).json()
        assert out["status"] == "error" and "outside" in out["error"]
        assert client.put(f"/api/test-runs/{job['id']}/upload", content=data, headers=admin).status_code == 409
    not_tar = b"plain text"
    job = client.post("/api/test-runs", json=body(inventory, data=not_tar), headers=admin).json()
    r = client.put(f"/api/test-runs/{job['id']}/upload", content=not_tar, headers=admin)
    assert r.status_code == 422 and "tar.gz" in r.json()["detail"]


@pytest.mark.parametrize(
    ("name", "target", "inside"),
    [
        ("tests/roles/web", "../..", True),  # the copy itself, as role repositories have it
        ("roles/web", "../shared/web", True),
        ("link", "site.yml", True),
        ("tests/roles/web", "../../..", False),
        ("tests/roles/web", "../../../wc/x", False),
        ("link", "/etc/passwd", False),
    ],
)
def test_links_in_the_copy(name, target, inside):
    data = tarball({"site.yml": b"x"}, {name: target})
    if inside:
        assert testruns.check_tarball(data, 1000) == 1
    else:
        with pytest.raises(HTTPException, match="link pointing outside"):
            testruns.check_tarball(data, 1000)


def test_content_paths(client, admin, inventory, worker):
    """The copy's directories for Ansible's roles and collections paths reach the worker."""
    paths = {"roles_path": ["tests/roles", "./more/"], "collections_path": ["."]}
    job = client.post("/api/test-runs", json=body(inventory, **paths), headers=admin).json()
    assert client.put(f"/api/test-runs/{job['id']}/upload", content=COPY, headers=admin).status_code == 200
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert spec["roles_path"] == ["tests/roles", "more"] and spec["collections_path"] == ["."]
    for bad in ("../x", "/etc", "a:b", "a\nb", ""):
        r = client.post("/api/test-runs", json=body(inventory, roles_path=[bad]), headers=admin)
        assert r.status_code == 422, bad


def test_uploads_that_never_come_end(client, admin, inventory, database_url):
    job = client.post("/api/test-runs", json=body(inventory), headers=admin).json()
    engine = create_engine(database_url)
    with engine.begin() as c:
        c.execute(
            update(m.Job)
            .where(m.Job.id == uuid.UUID(job["id"]))
            .values(created_at=datetime.now(UTC) - timedelta(minutes=11))
        )
    engine.dispose()
    state = client.app.state
    lifecycle.reap(state.sessions, state.valkey, state.keys)
    out = client.get(f"/api/jobs/{job['id']}", headers=admin).json()
    assert out["status"] == "error" and "never came" in out["error"]


def test_no_notifications(client, admin, inventory, default_team, database_url):
    n = client.post(
        "/api/notifiers",
        headers=admin,
        json={
            "name": f"slack-{uuid.uuid4().hex[:6]}",
            "kind": "slack",
            "team_id": default_team["id"],
            "webhook_url": "https://hooks.slack.com/services/T0001/B0001/secretsecret",
        },
    ).json()
    sub = client.post(
        "/api/notification-subscriptions",
        headers=admin,
        json={
            "notifier_id": n["id"],
            "scope_type": "team",
            "scope_id": default_team["id"],
            "events": ["started", "succeeded", "failed"],
        },
    )
    assert sub.status_code == 201, sub.text
    job = client.post("/api/test-runs", json=body(inventory), headers=admin).json()
    client.put(f"/api/test-runs/{job['id']}/upload", content=COPY, headers=admin)
    client.post(f"/api/jobs/{job['id']}/cancel", headers=admin)
    engine = create_engine(database_url)
    with sessionmaker(engine)() as s:
        assert (
            s.scalar(
                select(func.count()).select_from(m.Notification).where(m.Notification.job_id == uuid.UUID(job["id"]))
            )
            == 0
        )
    engine.dispose()
    client.delete(f"/api/notifiers/{n['id']}", headers=admin)


def test_the_cli_download(client):
    r = client.get("/api/cli/glodrik.pyz")
    assert r.status_code == 200 and r.content.startswith(b"#!/usr/bin/env python3\n")
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        names = z.namelist()
    assert "__main__.py" in names and "glodrik_cli/main.py" in names
