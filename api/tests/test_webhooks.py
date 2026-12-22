# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sync on push (docs: design/projects.md, "Sync on push"): GitHub, GitLab, Gitea and Forgejo webhooks."""

from __future__ import annotations

import hashlib
import hmac
import json

import pytest

from test_projects import C1, finish_sync, git, scm  # noqa: F401 - fixtures
from test_resources import api, setup, uid  # noqa: F401 - fixtures


def push(ref="refs/heads/main", default="main", after="a" * 40, provider="github", **extra) -> dict:
    if provider == "gitlab":
        return {"ref": ref, "after": after, "project": {"default_branch": default}, **extra}
    return {"ref": ref, "after": after, "repository": {"default_branch": default}, **extra}


def send(client, project_id, secret, payload, provider="github", event=None, sign=True):
    body = json.dumps(payload).encode()
    digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest() if sign else "0" * 64
    headers = {"Content-Type": "application/json"}
    if provider == "github":
        headers |= {"X-GitHub-Event": event or "push", "X-Hub-Signature-256": f"sha256={digest}"}
    elif provider == "gitlab":
        headers |= {"X-Gitlab-Event": event or "Push Hook", "X-Gitlab-Token": secret if sign else "wrong"}
    else:
        headers |= {f"X-{provider.capitalize()}-Event": event or "push", f"X-{provider.capitalize()}-Signature": digest}
    return client.post(f"/api/webhooks/projects/{project_id}", content=body, headers=headers)


def make_secret(api, project_id, name="github") -> str:
    made = api.post(f"/projects/{project_id}/webhook-secrets", {"name": name}, expect=201)
    assert made["name"] == name and len(made["secret"]) >= 40 and made["created_by"]
    return made["secret"]


@pytest.fixture
def hooked(api, git):
    p = git["project"]
    api.patch(f"/projects/{p['id']}", {"sync_on_push": True})
    secret = make_secret(api, p["id"])
    got = api.get(f"/projects/{p['id']}")
    assert (got["sync_on_push"], got["webhook_secret_count"]) == (True, 1)
    hooks = api.get(f"/projects/{p['id']}/webhook-secrets")
    assert hooks["path"] == f"/api/webhooks/projects/{p['id']}" and hooks["secrets"][0]["last_used_at"] is None
    assert "secret" not in json.dumps(hooks["secrets"]) and secret not in json.dumps(got)  # never again
    return {"project": p, "secret": secret}


@pytest.mark.parametrize("provider", ["github", "gitlab", "gitea", "forgejo"])
def test_push_syncs(client, api, worker, hooked, provider):
    p, secret = hooked["project"], hooked["secret"]
    r = send(client, p["id"], secret, push(provider=provider), provider)
    assert r.status_code == 202, r.text
    assert r.json()["result"] == "sync started"
    job = api.get(f"/jobs/{r.json()['job_id']}")
    assert (job["kind"], job["launched_by"]) == ("project_sync", f"push ({provider})")
    # Another push while it's pending: nothing new.
    assert (
        send(client, p["id"], secret, push(provider=provider), provider).json()["result"] == "a sync is pending already"
    )
    finish_sync(client, worker, job["id"])


def test_refused_and_ignored(client, api, hooked):
    p, secret = hooked["project"], hooked["secret"]
    assert send(client, p["id"], secret, push(), sign=False).status_code == 403
    assert send(client, p["id"], "other-secret", push(), "gitlab").status_code == 403
    assert send(client, p["id"], secret, push(), "gitea", sign=False).status_code == 403
    assert client.post(f"/api/webhooks/projects/{p['id']}", content=b"{}").status_code == 400  # no provider
    assert send(client, p["id"], secret, {}, event="ping").json() == {"result": "pong"}
    assert send(client, p["id"], secret, push(), event="issues").json()["result"] == "ignored: not a push"
    other = send(client, p["id"], secret, push(ref="refs/heads/feature"))
    assert other.status_code == 202 and other.json()["result"].startswith("ignored: refs/heads/feature")
    deleted = send(client, p["id"], secret, push(after="0" * 40))
    assert "ignored" in deleted.json()["result"]
    assert api.get(f"/projects/{p['id']}")["sync_status"] is None  # nothing started
    # A second secret: both work (rotation, mirrors); the one used is marked.
    second = make_secret(api, p["id"], "gitea-mirror")
    api.post(f"/projects/{p['id']}/webhook-secrets", {"name": "gitea-mirror"}, expect=409)  # names are unique
    assert send(client, p["id"], second, {}, "gitea", event="ping").json() == {"result": "pong"}
    used = {w["name"]: w["last_used_at"] for w in api.get(f"/projects/{p['id']}/webhook-secrets")["secrets"]}
    assert used["github"] and used["gitea-mirror"]
    # Renamed: the secret stays; names stay unique.
    mirror = next(w for w in api.get(f"/projects/{p['id']}/webhook-secrets")["secrets"] if w["name"] == "gitea-mirror")
    api.patch(f"/projects/{p['id']}/webhook-secrets/{mirror['id']}", {"name": "github"}, expect=409)
    assert api.patch(f"/projects/{p['id']}/webhook-secrets/{mirror['id']}", {"name": "forgejo"})["name"] == "forgejo"
    assert send(client, p["id"], second, {}, "forgejo", event="ping").json() == {"result": "pong"}
    # Removed: it stops working, the other one doesn't.
    first = next(w for w in api.get(f"/projects/{p['id']}/webhook-secrets")["secrets"] if w["name"] == "github")
    api.delete(f"/projects/{p['id']}/webhook-secrets/{first['id']}")
    assert send(client, p["id"], secret, {}, event="ping").status_code == 403
    assert send(client, p["id"], second, {}, event="ping").status_code == 202
    # Turned off: refused, the secrets kept.
    api.patch(f"/projects/{p['id']}", {"sync_on_push": False})
    assert send(client, p["id"], second, push()).status_code == 404
    assert api.get(f"/projects/{p['id']}")["webhook_secret_count"] == 1


def test_default_branch_and_tags(client, api, git):
    p = api.post("/projects", {"name": f"g-{uid()}", "url": "https://git.example.com/x.git", "sync_on_push": True})
    secret = make_secret(api, p["id"])
    assert "ignored" in send(client, p["id"], secret, push(ref="refs/heads/dev", default="trunk")).json()["result"]
    assert (
        send(client, p["id"], secret, push(ref="refs/heads/trunk", default="trunk")).json()["result"] == "sync started"
    )
    tagged = api.post(
        "/projects",
        {"name": f"t-{uid()}", "url": "https://git.example.com/x.git", "branch": "v1.0", "sync_on_push": True},
    )
    secret = make_secret(api, tagged["id"])
    assert send(client, tagged["id"], secret, push(ref="refs/tags/v1.0")).json()["result"] == "sync started"


def test_push_during_a_sync_syncs_again(client, api, worker, hooked):
    p, secret = hooked["project"], hooked["secret"]
    first = send(client, p["id"], secret, push()).json()["job_id"]
    assert client.post(f"/api/internal/jobs/{first}/start", json={"worker": "w"}, headers=worker).status_code == 200
    r = send(client, p["id"], secret, push(after="b" * 40))
    assert r.json() == {"result": "syncs again after the running sync", "job_id": first}
    r = client.post(
        f"/api/internal/jobs/{first}/finish",
        headers=worker,
        json={"status": "successful", "project_revision": C1, "playbooks": ["site.yml"]},
    )
    assert r.status_code == 200, r.text
    project = api.get(f"/projects/{p['id']}")
    assert project["sync_status"] == "pending" and project["sync_job_id"] != first
    assert api.get(f"/jobs/{project['sync_job_id']}")["launched_by"] == "push (during the last sync)"
    finish_sync(client, worker, project["sync_job_id"])
    assert api.get(f"/projects/{p['id']}")["sync_status"] == "successful"  # and no third one


def test_secrets_need_admin(client, api, git):
    """Making and removing secrets needs admin (a secret lets a git server start syncs, as a role would);
    turning sync on push on needs edit, as other settings."""
    import uuid as _uuid

    from conftest import sign_in

    p = git["project"]
    n = _uuid.uuid4().hex[:6]
    user = api.post("/users", {"username": f"u-{n}", "password": "correct horse battery"})
    other = sign_in(client, f"u-{n}", "correct horse battery")
    url = f"/api/projects/{p['id']}/webhook-secrets"
    assert client.post(url, json={"name": "x"}, headers=other).status_code in (403, 404)
    api.post("/grants", {"user_id": user["id"], "role": "editor", "scope_type": "project", "scope_id": p["id"]})
    assert client.post(url, json={"name": "x"}, headers=other).status_code == 403
    own = api.post(f"/projects/{p['id']}/webhook-secrets", {"name": "admins-own"}, expect=201)
    assert client.patch(f"{url}/{own['id']}", json={"name": "y"}, headers=other).status_code == 403
    assert client.delete(f"{url}/{own['id']}", headers=other).status_code == 403
    api.delete(f"/projects/{p['id']}/webhook-secrets/{own['id']}")
    assert client.get(url, headers=other).status_code == 200  # names and dates, no secrets
    assert client.patch(f"/api/projects/{p['id']}", json={"sync_on_push": True}, headers=other).status_code == 200
    local = api.post("/projects", {"name": f"l-{uid()}", "path": "/tmp"})
    api.post(f"/projects/{local['id']}/webhook-secrets", {"name": "x"}, expect=409)
    api.post("/projects", {"name": f"l2-{uid()}", "path": "/tmp", "sync_on_push": True}, expect=422)
    for i in range(10):
        api.post(f"/projects/{p['id']}/webhook-secrets", {"name": f"s{i}"}, expect=201)
    api.post(f"/projects/{p['id']}/webhook-secrets", {"name": "s10"}, expect=409)  # at most 10


def test_bitbucket_push_syncs(client, api, worker, hooked):
    p, secret = hooked["project"], hooked["secret"]
    payload = {"changes": [{"refId": "refs/heads/main", "toHash": "a" * 40, "type": "UPDATE"}]}
    body = json.dumps(payload).encode()
    digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    headers = {
        "Content-Type": "application/json",
        "X-Event-Key": "repo:refs_changed",
        "X-Hub-Signature": f"sha256={digest}",
    }
    r = client.post(f"/api/webhooks/projects/{p['id']}", content=body, headers=headers)
    assert r.status_code == 202 and r.json()["result"] == "sync started", r.text
    finish_sync(client, worker, r.json()["job_id"])
    headers["X-Hub-Signature"] = "sha256=" + "0" * 64
    assert client.post(f"/api/webhooks/projects/{p['id']}", content=body, headers=headers).status_code == 403
