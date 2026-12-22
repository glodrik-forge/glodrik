# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Launch by webhook: a generic caller's or a git server's
request launches the template for its team; a git server's job reports its result to the commit (commit_status.py)."""

from __future__ import annotations

import hashlib
import hmac
import json
import urllib.request

import pytest

from fake_teams import FakeTeams
from glodrik_api import commit_status, webhooks
from test_projects import C1, finish_sync, scm  # noqa: F401 - fixtures
from test_resources import api, setup, uid  # noqa: F401 - fixtures


@pytest.fixture
def server():
    s = FakeTeams(status=201)
    yield s
    s.close()


@pytest.fixture
def state(client):
    return client.app.state


@pytest.fixture
def hooked(api, setup, scm, server):
    """A git project on the fake server (allowing a branch per template) and its template."""
    project = api.post(
        "/projects",
        {
            "name": f"git-{uid()}",
            "url": f"{server.base}/team/repo.git",
            "branch": "main",
            "credential_id": scm["id"],
            "allow_branch_override": True,
        },
    )
    template = api.post(
        "/templates",
        {
            "name": f"hook-{uid()}",
            "project_id": project["id"],
            "playbook": "site.yml",
            "inventory_id": setup["inv"]["id"],
            "execution_environment_id": setup["template"]["execution_environment_id"],
            "limit": "all",
            "extra_vars": {"a": 1},
        },
    )
    return {"project": project, "template": template, "scm": scm}


def turn_on(api, template, source, credential_id=None, name=None) -> str:
    """Launch by webhook on, and a new secret of the source; the secret."""
    api.patch(f"/templates/{template['id']}", {"webhook_enabled": True})
    made = api.post(
        f"/templates/{template['id']}/webhook-secrets",
        {"name": name or source, "source": source, "credential_id": credential_id},
        expect=201,
    )
    assert (made["source"], made["credential_id"]) == (source, credential_id)
    out = api.get(f"/templates/{template['id']}/webhook-secrets")
    assert out["webhook_enabled"] and out["path"] == f"/api/webhooks/templates/{template['id']}"
    return made["secret"]


def call(client, template_id, body: bytes | dict, **headers):
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    return client.post(
        f"/api/webhooks/templates/{template_id}",
        content=raw,
        headers={"Content-Type": "application/json", **headers},
    )


def signed(secret: str, body: dict, kind: str, event: str) -> tuple[bytes, dict]:
    raw = json.dumps(body).encode()
    digest = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    headers = {
        "github": {"X-GitHub-Event": event, "X-Hub-Signature-256": f"sha256={digest}"},
        "gitlab": {"X-Gitlab-Event": event, "X-Gitlab-Token": secret},
        "gitea": {"X-Forgejo-Event": event, "X-Forgejo-Signature": digest},
        "bitbucket": {"X-Event-Key": event, "X-Hub-Signature": f"sha256={digest}"},
    }[kind]
    return raw, headers


def spec(client, worker, job_id) -> dict:
    r = client.get(f"/api/internal/jobs/{job_id}/spec", headers=worker)
    assert r.status_code == 200, r.text
    return r.json()


def finish(client, worker, job_id, status="successful"):
    assert client.post(f"/api/internal/jobs/{job_id}/start", json={"worker": "w"}, headers=worker).status_code == 200
    r = client.post(
        f"/api/internal/jobs/{job_id}/finish", headers=worker, json={"status": status, "rc": 0, "event_count": 0}
    )
    assert r.status_code == 200, r.text


def test_generic_callers(client, api, worker, setup):
    t = setup["template"]  # a local project's: a generic webhook needs no git
    api.patch(f"/templates/{t['id']}", {"prompts": [], "extra_vars": {}})
    assert call(client, t["id"], {}).status_code == 404  # no webhook: nothing is looked at
    secret = turn_on(api, t, "generic", name="netbox")
    assert api.get(f"/templates/{t['id']}")["webhook_enabled"] is True
    assert call(client, t["id"], {}, Authorization="Bearer wrong").status_code == 403
    assert call(client, t["id"], {}).status_code == 403

    payload = {"event": "updated", "data": {"name": "{{ lookup('pipe', 'id') }}"}}
    r = call(client, t["id"], payload, Authorization=f"Bearer {secret}")
    assert r.status_code == 202 and r.json()["result"] == "launched", r.text
    job = api.get(f"/jobs/{r.json()['job_id']}")
    info = job["webhook_info"]
    assert job["trigger"] == "webhook" and (info["source"], info["secret"]) == ("generic", "netbox")
    assert info["reports_status"] is False and info["vars"] == []
    # For the template's team, no user.
    assert job["launched_by"] == "webhook (netbox)" and job.get("launched_by_id") is None
    assert job["extra_vars"] == {}  # without a survey or the prompt, the body gives no variables …
    extra = spec(client, worker, job["id"])["extra_vars"]  # … but reaches the job, never as a template
    assert extra["glodrik_webhook_payload"] == {
        "event": {"__ansible_unsafe": "updated"},
        "data": {"name": {"__ansible_unsafe": "{{ lookup('pipe', 'id') }}"}},
    }
    assert extra["glodrik_webhook_event"] == {"__ansible_unsafe": "generic"}

    # NetBox signs with HMAC-SHA512, others with HMAC-SHA256; a body needn't be JSON.
    raw = b"plain text"
    sha512 = hmac.new(secret.encode(), raw, hashlib.sha512).hexdigest()
    r = call(client, t["id"], raw, **{"X-Hook-Signature": sha512})
    assert r.json()["result"] == "launched"
    payload = spec(client, worker, r.json()["job_id"])["extra_vars"]["glodrik_webhook_payload"]
    assert payload == {"__ansible_unsafe": "plain text"}
    sha256 = hmac.new(secret.encode(), b"{}", hashlib.sha256).hexdigest()
    assert call(client, t["id"], b"{}", **{"X-Hub-Signature-256": f"sha256={sha256}"}).json()["result"] == "launched"
    assert call(client, t["id"], b"{}", **{"X-Hook-Signature": "0" * 128}).status_code == 403
    used = api.get(f"/templates/{t['id']}/webhook-secrets")["secrets"][0]
    assert used["last_used_at"] is not None and "secret" not in used

    # Off: refused as if it had never been there.
    api.patch(f"/templates/{t['id']}", {"webhook_enabled": False})
    assert call(client, t["id"], {}, Authorization=f"Bearer {secret}").status_code == 404


def test_body_answers_the_survey(client, api, worker, setup):
    t = setup["template"]
    api.patch(
        f"/templates/{t['id']}",
        {"survey": {"questions": [{"variable": "device", "required": True}]}, "extra_vars": {"a": 1}, "prompts": []},
    )
    secret = turn_on(api, t, "generic", name="satellite")
    bearer = {"Authorization": f"Bearer {secret}"}
    r = call(client, t["id"], {"event": "x"}, **bearer)
    assert r.status_code == 409 and r.json()["detail"].startswith("not launched: survey:"), r.text

    # Keys named like a question answer it; the others are ignored without the prompt for extra variables.
    r = call(client, t["id"], {"device": "{{ 7 * 7 }}", "event": "x"}, **bearer)
    job = api.get(f"/jobs/{r.json()['job_id']}")
    assert job["extra_vars"] == {"a": 1, "device": "{{ 7 * 7 }}"} and job["webhook_info"]["vars"] == ["device"]
    extra = spec(client, worker, job["id"])["extra_vars"]
    assert extra["device"] == {"__ansible_unsafe": "{{ 7 * 7 }}"} and extra["a"] == 1
    finish(client, worker, job["id"])

    # With the survey off, nothing answers it and the body's keys are ignored.
    api.patch(f"/templates/{t['id']}", {"survey_enabled": False})
    r = call(client, t["id"], {"device": "db1", "event": "x"}, **bearer)
    job = api.get(f"/jobs/{r.json()['job_id']}")
    assert job["extra_vars"] == {"a": 1} and job["webhook_info"]["vars"] == []
    finish(client, worker, job["id"])
    api.patch(f"/templates/{t['id']}", {"survey_enabled": True})

    # With the prompt, they're extra variables too; a relaunch keeps them as no template.
    api.patch(f"/templates/{t['id']}", {"prompts": ["extra_vars"]})
    r = call(client, t["id"], {"device": "db1", "event": "x"}, **bearer)
    job = api.get(f"/jobs/{r.json()['job_id']}")
    assert job["extra_vars"] == {"a": 1, "device": "db1", "event": "x"}
    finish(client, worker, job["id"])
    again = api.post(f"/jobs/{job['id']}/relaunch", {}, expect=201)
    extra = spec(client, worker, again["id"])["extra_vars"]
    assert extra["event"] == {"__ansible_unsafe": "x"} and extra["glodrik_webhook_payload"]["device"]
    assert again["webhook_info"] is None and again["launched_by"] == "admin"


def github_push(server, ref="refs/heads/main", after="c" * 40, statuses=None) -> dict:
    return {
        "ref": ref,
        "after": after,
        "repository": {
            "default_branch": "main",
            "statuses_url": statuses or f"{server.base}/api/v3/repos/team/repo/statuses/{{sha}}",
        },
    }


def test_github_push_runs_the_commit_and_reports_its_status(client, api, worker, hooked, server, state):
    t, p = hooked["template"], hooked["project"]
    # A generic secret beside it: each secret has its own source.
    turn_on(api, t, "generic", name="satellite")
    secret = turn_on(api, t, "github", hooked["scm"]["id"])
    raw, headers = signed(secret, github_push(server), "github", "push")
    r = call(client, t["id"], raw, **headers)
    assert r.json()["result"] == "launched", r.text
    job = api.get(f"/jobs/{r.json()['job_id']}")
    info = job["webhook_info"]
    assert (info["event"], info["commit"], info["reports_status"]) == ("push", "c" * 40, True)
    assert job["status"] == "waiting" and job["sync_job_id"]  # it syncs first, without the cache time
    assert api.get(f"/jobs/{job['sync_job_id']}")["launched_by"] == "webhook (github)"

    assert commit_status.send_due(state) == 1
    path, sent_headers, body = server.posts[-1]
    assert path == f"/api/v3/repos/team/repo/statuses/{'c' * 40}"
    assert sent_headers["Authorization"] == "Bearer t0ken"
    assert body["state"] == "pending" and body["context"] == f"glodrik/{t['name']}"
    assert api.get(f"/jobs/{job['id']}")["commit_status"]["status"] == "sent"

    finish_sync(client, worker, job["sync_job_id"], revision=C1)
    assert api.get(f"/jobs/{job['id']}")["project_revision"] == C1
    finish(client, worker, job["id"], "failed")
    commit_status.send_due(state)
    assert server.posts[-1][2]["state"] == "failure"
    assert api.get(f"/jobs/{job['id']}")["commit_status"]["state"] == "failure"
    assert p["id"]


def test_git_events_ignored_or_refused(client, api, hooked, server):
    t = hooked["template"]
    secret = turn_on(api, t, "github")
    for event, body, result in (
        ("ping", {}, "pong"),
        ("issues", {}, "ignored: issues: only pushes and pull requests launch it"),
        ("push", github_push(server, ref="refs/heads/feature"), "ignored: refs/heads/feature isn't main"),
        ("push", github_push(server, after="0" * 40), "ignored: a deleted branch or tag"),
    ):
        raw, headers = signed(secret, body, "github", event)
        assert call(client, t["id"], raw, **headers).json()["result"] == result
    raw, headers = signed("wrong", github_push(server), "github", "push")
    assert call(client, t["id"], raw, **headers).status_code == 403
    # Without a status credential, nothing is reported.
    raw, headers = signed(secret, github_push(server), "github", "push")
    job = api.get(f"/jobs/{call(client, t['id'], raw, **headers).json()['job_id']}")
    assert job["webhook_info"]["reports_status"] is False and job["webhook_info"]["status_error"] is None


def test_status_only_to_the_projects_server(client, api, hooked, server):
    t = hooked["template"]
    secret = turn_on(api, t, "github", hooked["scm"]["id"])
    body = github_push(server, statuses="https://evil.example.com/repos/x/statuses/{sha}")
    raw, headers = signed(secret, body, "github", "push")
    job = api.get(f"/jobs/{call(client, t['id'], raw, **headers).json()['job_id']}")
    assert job["webhook_info"]["reports_status"] is False
    assert job["webhook_info"]["status_error"] == "the repository isn't on the project's git server (127.0.0.1)"
    assert api.get(f"/jobs/{job['id']}")["commit_status"] is None


def github_pr(server, head_repo="team/repo", action="opened") -> dict:
    return {
        "action": action,
        "pull_request": {
            "head": {"ref": "feature", "sha": "d" * 40, "repo": {"full_name": head_repo}},
            "base": {"ref": "main", "repo": {"full_name": "team/repo"}},
        },
        "repository": {"statuses_url": f"{server.base}/api/v3/repos/team/repo/statuses/{{sha}}"},
    }


def test_pull_requests_from_the_same_repository(client, api, hooked, server, worker):
    t = hooked["template"]
    secret = turn_on(api, t, "github")
    raw, headers = signed(secret, github_pr(server, head_repo="someone/fork"), "github", "pull_request")
    assert call(client, t["id"], raw, **headers).json()["result"] == (
        "ignored: a pull request from a fork: its code doesn't run here"
    )
    raw, headers = signed(secret, github_pr(server, action="closed"), "github", "pull_request")
    assert call(client, t["id"], raw, **headers).json()["result"].startswith("ignored: pull request closed")
    raw, headers = signed(secret, github_pr(server), "github", "pull_request")
    r = call(client, t["id"], raw, **headers)
    job = api.get(f"/jobs/{r.json()['job_id']}")
    assert job["webhook_info"]["branch"] == "feature" and job["project_branch"] == "feature"
    sync = api.get(f"/jobs/{job['sync_job_id']}")
    assert sync["project_branch"] == "feature"
    finish_sync(client, worker, sync["id"], revision="d" * 40)
    assert spec(client, worker, job["id"])["extra_vars"]["glodrik_webhook_branch"] == {"__ansible_unsafe": "feature"}

    api.patch(f"/projects/{hooked['project']['id']}", {"allow_branch_override": False})
    raw, headers = signed(secret, github_pr(server, action="synchronize"), "github", "pull_request")
    assert call(client, t["id"], raw, **headers).json()["result"] == (
        "ignored: pull requests need a project that allows a branch per template"
    )


def test_secret_settings(client, api, hooked, setup):
    t = hooked["template"]
    netbox = api.post("/credentials", {"name": f"nb-{uid()}", "kind": "netbox", "url": "https://nb", "password": "x"})
    path = f"/templates/{t['id']}/webhook-secrets"
    scm_id = hooked["scm"]["id"]
    api.post(path, {"name": "x", "source": "generic", "credential_id": scm_id}, expect=422)  # no results
    api.post(path, {"name": "x", "source": "github", "credential_id": netbox["id"]}, expect=422)
    api.post(path, {"name": "x", "source": "bitbucket-cloud"}, expect=422)
    local = setup["template"]  # a local project's
    api.post(f"/templates/{local['id']}/webhook-secrets", {"name": "x", "source": "gitlab"}, expect=422)
    api.post(f"/templates/{local['id']}/webhook-secrets", {"name": "x"}, expect=201)
    secret = turn_on(api, t, "gitlab")
    api.post(path, {"name": "gitlab"}, expect=409)
    made = api.get(path)["secrets"][0]
    changed = api.patch(f"{path}/{made['id']}", {"name": "mirror", "source": "gitlab", "credential_id": scm_id})
    assert (changed["name"], changed["credential_id"]) == ("mirror", scm_id)
    api.patch(f"{path}/{made['id']}", {"name": "mirror", "source": "generic", "credential_id": scm_id}, expect=422)
    api.delete(f"/credentials/{scm_id}", expect=409)  # it reports results

    # A copy keeps the switch, not the secrets.
    copy = api.post(f"/templates/{t['id']}/copy", {"name": f"copy-{uid()}"})
    assert copy["webhook_enabled"] is True and copy["webhook_secret_count"] == 0
    assert api.get(f"/templates/{t['id']}")["webhook_secret_count"] == 1

    # Deleting the last secret stops it.
    api.delete(f"{path}/{made['id']}", expect=204)
    raw, headers = signed(secret, {"ref": "refs/heads/main"}, "gitlab", "Push Hook")
    assert call(client, t["id"], raw, **headers).status_code == 404


def test_runs_when_whoever_set_it_up_is_gone(client, api, setup):
    """Its jobs don't depend on a user: whoever made the secret may be disabled or deleted."""
    t = setup["template"]
    from conftest import sign_in
    from test_access import PASSWORD

    user = api.post("/users", {"username": f"op-{uid()}", "password": PASSWORD})
    api.post("/grants", {"user_id": user["id"], "role": "admin", "scope_type": "template", "scope_id": t["id"]})
    other = sign_in(client, user["username"], PASSWORD)
    made = client.post(
        f"/api/templates/{t['id']}/webhook-secrets", json={"name": "ops", "source": "generic"}, headers=other
    )
    assert made.status_code == 201, made.text
    api.patch(f"/templates/{t['id']}", {"webhook_enabled": True})
    api.patch(f"/users/{user['id']}", {"disabled": True})
    r = call(client, t["id"], {}, Authorization=f"Bearer {made.json()['secret']}")
    assert r.status_code == 202 and r.json()["result"] == "launched", r.text


# --- parsing and requests -------------------------------------------------------------------------


class H(dict):
    def get(self, key, default=None):
        return super().get(key.lower(), default)


def event(kind: str, name: str, body: dict) -> webhooks.Launch:
    header = {"github": "x-github-event", "gitlab": "x-gitlab-event", "gitea": "x-gitea-event"}.get(kind, "x-event-key")
    return webhooks.template_event(kind, H({header: name}), json.dumps(body).encode())


def test_events_of_each_git_server():
    gitlab = event(
        "gitlab",
        "Push Hook",
        {
            "ref": "refs/heads/main",
            "after": "a" * 40,
            "checkout_sha": "a" * 40,
            "project": {
                "id": 7,
                "default_branch": "main",
                "web_url": "https://gitlab.example.com/team/repo",
                "path_with_namespace": "team/repo",
            },
        },
    )
    assert gitlab.status.url == f"https://gitlab.example.com/api/v4/projects/7/statuses/{'a' * 40}"
    mr = event(
        "gitlab",
        "Merge Request Hook",
        {
            "object_attributes": {
                "action": "update",
                "source_project_id": 7,
                "target_project_id": 7,
                "source_branch": "fix",
                "last_commit": {"id": "b" * 40},
            },
            "project": {"id": 7, "web_url": "https://gitlab.example.com/team/repo", "path_with_namespace": "team/repo"},
        },
    )
    assert mr.kind == "ignored"  # an update without oldrev: the title, not the commits
    gitea = event(
        "gitea",
        "pull_request",
        {
            "action": "synchronized",
            "pull_request": {"head": {"ref": "fix", "sha": "e" * 40, "repo_id": 3}, "base": {"repo_id": 3}},
            "repository": {"full_name": "team/repo", "html_url": "https://forgejo.example.com/team/repo"},
        },
    )
    assert (gitea.kind, gitea.branch) == ("launch", "fix")
    assert gitea.status.url == f"https://forgejo.example.com/api/v1/repos/team/repo/statuses/{'e' * 40}"
    dc = {
        "slug": "repo",
        "id": 4,
        "project": {"key": "TEAM"},
        "links": {"self": [{"href": "https://bitbucket.example.com/bb/projects/TEAM/repos/repo/browse"}]},
    }
    bitbucket = event(
        "bitbucket",
        "repo:refs_changed",
        {
            "changes": [
                {"ref": {"id": "refs/heads/old"}, "refId": "refs/heads/old", "toHash": "0" * 40, "type": "DELETE"},
                {"ref": {"id": "refs/heads/main"}, "refId": "refs/heads/main", "toHash": "f" * 40, "type": "UPDATE"},
            ],
            "repository": dc,
        },
    )
    assert (bitbucket.ref, bitbucket.commit, bitbucket.default_branch) == ("refs/heads/main", "f" * 40, None)
    assert bitbucket.status.url == (
        f"https://bitbucket.example.com/bb/rest/api/latest/projects/TEAM/repos/repo/commits/{'f' * 40}/builds"
    )
    assert webhooks.push_matches(bitbucket, "main") and not webhooks.push_matches(bitbucket, None)
    pr = event(
        "bitbucket",
        "pr:from_ref_updated",
        {
            "eventKey": "pr:from_ref_updated",
            "pullRequest": {
                "fromRef": {"displayId": "fix", "latestCommit": "9" * 40, "repository": dc},
                "toRef": {"displayId": "main", "repository": dc},
            },
        },
    )
    assert (pr.kind, pr.branch, pr.commit) == ("launch", "fix", "9" * 40)
    fork = {**dc, "id": 5}
    pr_fork = event(
        "bitbucket",
        "pr:opened",
        {
            "eventKey": "pr:opened",
            "pullRequest": {
                "fromRef": {"displayId": "fix", "latestCommit": "9" * 40, "repository": fork},
                "toRef": {"displayId": "main", "repository": dc},
            },
        },
    )
    assert pr_fork.kind == "ignored"
    assert event("bitbucket", "diagnostics:ping", {}).kind == "ping"


def test_status_requests():
    def req(provider, state, username=None) -> urllib.request.Request:
        return commit_status.request(
            provider, "https://x/y", state, "Deploy", "t1", "https://glodrik/jobs/1", "tok", username
        )

    def body(r: urllib.request.Request) -> dict:
        return json.loads(r.data)

    assert body(req("gitlab", "failure"))["state"] == "failed"
    assert req("gitlab", "pending").get_header("Private-token") == "tok"
    assert req("gitea", "success").get_header("Authorization") == "token tok"
    bb = req("bitbucket", "canceled", "bot")
    assert body(bb) == {
        "state": "FAILED",
        "key": "t1",
        "name": "Glodrik: Deploy",
        "description": "Glodrik job canceled",
        "url": "https://glodrik/jobs/1",
    }
    assert bb.get_header("Authorization").startswith("Basic ")
    assert commit_status.same_server("https://ghe.example.com/api/v3/repos/a/b/statuses/1", "git@ghe.example.com:a/b")
    assert not commit_status.same_server("https://api.ghe.example.com/x", "https://ghe.example.com/a/b.git")
    assert not commit_status.same_server("https://evil.com/x", "https://github.com/a/b.git")
