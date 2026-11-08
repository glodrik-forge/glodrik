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
        headers |= {f"X-{provider.capitalize()}-Event": event or "push",
                    f"X-{provider.capitalize()}-Signature": digest}
    return client.post(f"/api/webhooks/projects/{project_id}", content=body, headers=headers)


@pytest.fixture
def hooked(api, git):
    p = git["project"]
    hook = api.post(f"/projects/{p['id']}/webhook", {}, expect=200)
    assert hook["path"] == f"/api/webhooks/projects/{p['id']}" and len(hook["secret"]) >= 40
    assert api.get(f"/projects/{p['id']}")["webhook_enabled"] is True
    assert "secret" not in json.dumps(api.get(f"/projects/{p['id']}"))  # never again
    return {"project": p, "secret": hook["secret"]}


@pytest.mark.parametrize("provider", ["github", "gitlab", "gitea", "forgejo"])
def test_push_syncs(client, api, worker, hooked, provider):
    p, secret = hooked["project"], hooked["secret"]
    r = send(client, p["id"], secret, push(provider=provider), provider)
    assert r.status_code == 202, r.text
    assert r.json()["result"] == "sync started"
    job = api.get(f"/jobs/{r.json()['job_id']}")
    assert (job["kind"], job["launched_by"]) == ("project_sync", f"push ({provider})")
    # Another push while it's pending: nothing new.
    assert send(client, p["id"], secret, push(provider=provider), provider).json()["result"] == "a sync is pending already"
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
    # Turned off, or a new secret: the old one stops working.
    rotated = api.post(f"/projects/{p['id']}/webhook", {}, expect=200)["secret"]
    assert send(client, p["id"], secret, push()).status_code == 403
    api.delete(f"/projects/{p['id']}/webhook")
    assert send(client, p["id"], rotated, push()).status_code == 404
    assert api.get(f"/projects/{p['id']}")["webhook_enabled"] is False


def test_default_branch_and_tags(client, api, git):
    p = api.post("/projects", {"name": f"g-{uid()}", "url": "https://git.example.com/x.git"})
    secret = api.post(f"/projects/{p['id']}/webhook", {}, expect=200)["secret"]
    assert "ignored" in send(client, p["id"], secret, push(ref="refs/heads/dev", default="trunk")).json()["result"]
    assert send(client, p["id"], secret, push(ref="refs/heads/trunk", default="trunk")).json()["result"] == "sync started"
    tagged = api.post("/projects", {"name": f"t-{uid()}", "url": "https://git.example.com/x.git", "branch": "v1.0"})
    secret = api.post(f"/projects/{tagged['id']}/webhook", {}, expect=200)["secret"]
    assert send(client, tagged["id"], secret, push(ref="refs/tags/v1.0")).json()["result"] == "sync started"


def test_push_during_a_sync_syncs_again(client, api, worker, hooked):
    p, secret = hooked["project"], hooked["secret"]
    first = send(client, p["id"], secret, push()).json()["job_id"]
    assert client.post(f"/api/internal/jobs/{first}/start", json={"worker": "w"}, headers=worker).status_code == 200
    r = send(client, p["id"], secret, push(after="b" * 40))
    assert r.json() == {"result": "syncs again after the running sync", "job_id": first}
    r = client.post(f"/api/internal/jobs/{first}/finish", headers=worker,
                    json={"status": "successful", "project_revision": C1, "playbooks": ["site.yml"]})
    assert r.status_code == 200, r.text
    project = api.get(f"/projects/{p['id']}")
    assert project["sync_status"] == "pending" and project["sync_job_id"] != first
    assert api.get(f"/jobs/{project['sync_job_id']}")["launched_by"] == "push (during the last sync)"
    finish_sync(client, worker, project["sync_job_id"])
    assert api.get(f"/projects/{p['id']}")["sync_status"] == "successful"  # and no third one


def test_webhook_needs_edit(client, api, git):
    import uuid as _uuid
    from conftest import sign_in
    n = _uuid.uuid4().hex[:6]
    api.post("/users", {"username": f"u-{n}", "password": "correct horse battery"})
    other = sign_in(client, f"u-{n}", "correct horse battery")
    assert client.post(f"/api/projects/{git['project']['id']}/webhook", headers=other).status_code in (403, 404)
    local = api.post("/projects", {"name": f"l-{uid()}", "path": "/tmp"})
    api.post(f"/projects/{local['id']}/webhook", {}, expect=409)
