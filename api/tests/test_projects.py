"""Git projects: source control credentials, syncs as jobs, jobs running a recorded commit, launching again."""

from __future__ import annotations

import sys
import uuid

import pytest

from conftest import sign_in
from test_resources import KEY, WORKER_SRC, api, setup, uid  # noqa: F401 - fixtures

C1, C2 = "1" * 40, "2" * 40


def finish_sync(client, worker, job_id, status="successful", revision=C1, playbooks=("site.yml",)):
    assert client.post(f"/api/internal/jobs/{job_id}/start", json={"worker": "w"}, headers=worker).status_code == 200
    r = client.post(f"/api/internal/jobs/{job_id}/finish", headers=worker,
                    json={"status": status, "rc": 0, "event_count": 0, "project_revision": revision,
                          "playbooks": list(playbooks)})
    assert r.status_code == 200, r.text


@pytest.fixture
def scm(api):
    return api.post("/credentials", {"name": f"git-{uid()}", "kind": "scm", "username": "bot", "password": "t0ken"})


@pytest.fixture
def git(api, setup, scm):
    project = api.post("/projects", {"name": f"git-{uid()}", "url": "https://git.example.com/infra.git",
                                     "branch": "main", "credential_id": scm["id"]})
    template = api.post("/templates", {"name": f"git-{uid()}", "project_id": project["id"], "playbook": "site.yml",
                                       "inventory_id": setup["inv"]["id"], "ee_image": "ee:latest",
                                       "limit": "targets", "extra_vars": {"a": 1}})
    return {"project": project, "template": template}


# --- credentials -----------------------------------------------------------------------


def test_scm_credentials(api, scm, setup):
    assert scm["kind"] == "scm" and scm["has_password"] and not scm["has_become_password"]
    key = api.post("/credentials", {"name": f"git-{uid()}", "kind": "scm", "ssh_private_key": KEY,
                                    "ssh_key_passphrase": "pp"})
    assert key["username"] == "" and key["has_ssh_key_passphrase"]
    api.post("/credentials", {"name": f"x-{uid()}", "kind": "scm", "password": "p", "become_password": "b"}, expect=422)
    api.post("/credentials", {"name": f"x-{uid()}", "kind": "scm", "password": "p", "ssh_key_passphrase": "p"},
             expect=422)
    api.post("/credentials", {"name": f"x-{uid()}", "kind": "ssh", "ssh_private_key": KEY}, expect=422)  # no user
    api.post("/credentials", {"name": f"x-{uid()}", "kind": "ssh", "username": "u", "ssh_private_key": KEY,
                              "ssh_key_passphrase": "p"}, expect=422)
    api.post("/credentials", {"name": f"x-{uid()}", "kind": "git", "password": "p"}, expect=422)
    # Hosts and groups only take machine credentials.
    i = setup["inv"]["id"]
    api.post(f"/inventories/{i}/hosts", {"name": f"h-{uid()}", "address": "10.0.0.5", "credential_id": scm["id"]},
             expect=422)


# --- projects --------------------------------------------------------------------------


def test_project_validation(api, scm, setup):
    p = api.post("/projects", {"name": f"g-{uid()}", "url": "git@github.com:acme/infra.git"})
    assert p["kind"] == "git" and p["revision"] is None and p["playbooks"] == [] and p["path"] is None
    assert api.post("/projects", {"name": f"l-{uid()}", "path": "/srv"})["kind"] == "local"
    for bad in ("-uupload-pack=touch /tmp/x", "ext::sh -c touch", "file:///etc", "/srv/repo", "https://a b"):
        api.post("/projects", {"name": f"g-{uid()}", "url": bad}, expect=422)
    api.post("/projects", {"name": f"g-{uid()}", "url": "https://h/r.git", "branch": "-x"}, expect=422)
    api.post("/projects", {"name": f"g-{uid()}", "kind": "git"}, expect=422)  # no url
    api.post("/projects", {"name": f"g-{uid()}", "url": "https://h/r.git", "path": "/srv"}, expect=422)
    api.post("/projects", {"name": f"g-{uid()}", "url": "https://h/r.git",
                           "credential_id": setup["deploy"]["id"]}, expect=422)  # machine credential
    api.patch(f"/projects/{p['id']}", {"url": None}, expect=422)
    assert api.patch(f"/projects/{p['id']}", {"branch": "v1.2", "credential_id": scm["id"]})["branch"] == "v1.2"


def test_sync_is_a_job(api, git, client, worker, admin):
    p = git["project"]
    job = api.post(f"/projects/{p['id']}/sync", {})
    assert job["kind"] == "project_sync" and job["project_id"] == p["id"] and job["template_id"] is None
    assert job["template_name"] == p["name"]
    assert api.get(f"/projects/{p['id']}")["sync_status"] == "pending"
    api.post(f"/projects/{p['id']}/sync", {}, expect=409)  # one at a time

    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert spec["kind"] == "project_sync"
    assert spec["project"] == {"id": p["id"], "url": p["url"], "branch": "main",
                               "credential": {"kind": "scm", "username": "bot", "password": "t0ken"}}
    assert "inventory" not in spec and "credentials" not in spec

    finish_sync(client, worker, job["id"], playbooks=["site.yml", "deploy/app.yml"])
    p = api.get(f"/projects/{p['id']}")
    assert (p["revision"], p["sync_status"], p["playbooks"]) == (C1, "successful", ["site.yml", "deploy/app.yml"])
    assert p["synced_at"] and p["sync_job_id"] == job["id"]
    assert api.get(f"/jobs/{job['id']}")["project_revision"] == C1

    # A failed sync keeps the last good commit.
    job2 = api.post(f"/projects/{p['id']}/sync", {})
    finish_sync(client, worker, job2["id"], status="failed", revision=None, playbooks=[])
    p = api.get(f"/projects/{p['id']}")
    assert (p["revision"], p["sync_status"], p["sync_job_id"]) == (C1, "failed", job2["id"])
    assert "t0ken" not in client.get(f"/api/projects/{p['id']}", headers=admin).text


def test_local_projects_arent_synced(api, setup):
    api.post(f"/projects/{setup['project']['id']}/sync", {}, expect=409)


def test_jobs_run_the_synced_commit(api, git, client, worker):
    t, p = git["template"], git["project"]
    api.post(f"/templates/{t['id']}/launch", {}, expect=409)  # never synced
    finish_sync(client, worker, api.post(f"/projects/{p['id']}/sync", {})["id"])
    job = api.post(f"/templates/{t['id']}/launch", {"limit": "target9", "extra_vars": {"b": 2}})
    assert (job["project_id"], job["project_revision"]) == (p["id"], C1)
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert spec["project_id"] == p["id"] and spec["project_revision"] == C1 and "project_dir" not in spec
    assert "t0ken" not in str(spec)  # the source control credential never reaches playbook jobs

    # A newer sync; launching again picks the job's own commit or the latest one.
    finish_sync(client, worker, api.post(f"/projects/{p['id']}/sync", {})["id"], revision=C2)
    same = api.post(f"/jobs/{job['id']}/relaunch", {"revision": "same"})
    latest = api.post(f"/jobs/{job['id']}/relaunch", {"revision": "latest"})
    assert same["project_revision"] == C1 and latest["project_revision"] == C2
    assert same["limit"] == "target9" and same["extra_vars"] == {"a": 1, "b": 2}
    assert api.post(f"/jobs/{job['id']}/relaunch", {})["project_revision"] == C1  # same by default
    api.post(f"/jobs/{job['id']}/relaunch", {"revision": "oldest"}, expect=422)

    # The playbook has to be in the last sync.
    api.patch(f"/templates/{t['id']}", {"playbook": "missing.yml"}, expect=422)
    assert api.patch(f"/templates/{t['id']}", {"playbook": "site.yml", "name": t["name"] + "x"})


def test_relaunch_same_commit_needs_the_same_project(api, git, client, worker, setup):
    t, p = git["template"], git["project"]
    finish_sync(client, worker, api.post(f"/projects/{p['id']}/sync", {})["id"])
    job = api.post(f"/templates/{t['id']}/launch", {})
    api.patch(f"/templates/{t['id']}", {"project_id": setup["project"]["id"]})
    api.post(f"/jobs/{job['id']}/relaunch", {"revision": "same"}, expect=409)
    out = api.post(f"/jobs/{job['id']}/relaunch", {"revision": "latest"})
    assert out["project_id"] == setup["project"]["id"] and out["project_revision"] is None


def test_relaunching_a_sync_syncs_again(api, git, client, worker):
    job = api.post(f"/projects/{git['project']['id']}/sync", {})
    finish_sync(client, worker, job["id"])
    again = api.post(f"/jobs/{job['id']}/relaunch", {})
    assert again["kind"] == "project_sync" and again["id"] != job["id"]


@pytest.mark.skipif(not WORKER_SRC.exists(), reason="sindri-worker not checked out next to sindri-api")
def test_specs_accepted_by_worker(api, git, client, worker):
    p = git["project"]
    sync = api.post(f"/projects/{p['id']}/sync", {})
    sync_spec = client.get(f"/api/internal/jobs/{sync['id']}/spec", headers=worker).json()
    finish_sync(client, worker, sync["id"])
    job = api.post(f"/templates/{git['template']['id']}/launch", {})
    job_spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    sys.path.insert(0, str(WORKER_SRC))
    try:
        from sindri_worker.spec import JobSpec, SyncSpec, parse_any
    finally:
        sys.path.remove(str(WORKER_SRC))
    s = parse_any(sync_spec)
    assert isinstance(s, SyncSpec) and s.credential.password == "t0ken" and s.secrets() == ["t0ken"]
    j = parse_any(job_spec)
    assert isinstance(j, JobSpec) and j.project_revision == C1 and j.project_dir is None


# --- permissions -------------------------------------------------------------------------


def test_sync_permissions(api, client, worker):
    """Syncing needs use on the project; whoever sees the project sees its syncs."""
    n = uuid.uuid4().hex[:6]
    org = api.post("/organizations", {"name": f"Git {n}"})["id"]
    team = api.post("/teams", {"organization_id": org, "name": "Linux"})["id"]
    other = api.post("/teams", {"organization_id": org, "name": "Other"})["id"]
    team_proj = api.post("/projects", {"name": "infra", "url": "https://h/infra.git", "team_id": team})["id"]
    org_proj = api.post("/projects", {"name": "shared", "url": "https://h/shared.git", "organization_id": org})["id"]
    other_proj = api.post("/projects", {"name": "other", "url": "https://h/other.git", "team_id": other})["id"]
    password = "correct horse battery"
    users = {}
    for name, role in (("viewer", "viewer"), ("op", "operator"), ("editor", "editor")):
        username = f"git-{name}-{n}"
        user = api.post("/users", {"username": username, "password": password})
        api.post("/grants", {"user_id": user["id"], "role": role, "scope_type": "team", "scope_id": team})
        users[name] = sign_in(client, username, password)

    def call(who, method, path):
        return client.request(method, f"/api{path}", headers=users[who])

    assert call("viewer", "POST", f"/projects/{team_proj}/sync").status_code == 403
    assert call("op", "POST", f"/projects/{team_proj}/sync").status_code == 403
    job = call("editor", "POST", f"/projects/{team_proj}/sync")
    assert job.status_code == 201, job.text
    # Organization projects: every member may use them, so also sync them.
    shared = call("op", "POST", f"/projects/{org_proj}/sync")
    assert shared.status_code == 201
    assert call("editor", "POST", f"/projects/{other_proj}/sync").status_code == 404
    other_sync = api.post(f"/projects/{other_proj}/sync", {})

    for who in ("viewer", "op", "editor"):
        seen = {j["id"] for j in call(who, "GET", "/jobs").json()}
        assert {job.json()["id"], shared.json()["id"]} <= seen and other_sync["id"] not in seen
        assert call(who, "GET", f"/jobs/{other_sync['id']}").status_code == 404
    # Launching again needs use too.
    finish_sync(client, worker, job.json()["id"])
    assert call("viewer", "POST", f"/jobs/{job.json()['id']}/relaunch").status_code == 403
