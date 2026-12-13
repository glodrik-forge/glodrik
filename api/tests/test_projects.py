# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Git projects: source control credentials, syncs as jobs, jobs running a recorded commit, launching again."""

from __future__ import annotations

import subprocess
import sys
import uuid

import pytest

from conftest import sign_in
from test_resources import KEY, WORKER_SRC, api, setup, uid  # noqa: F401 - fixtures

C1, C2 = "1" * 40, "2" * 40


def finish_sync(client, worker, job_id, status="successful", revision=C1, playbooks=("site.yml",)):
    assert client.post(f"/api/internal/jobs/{job_id}/start", json={"worker": "w"}, headers=worker).status_code == 200
    r = client.post(
        f"/api/internal/jobs/{job_id}/finish",
        headers=worker,
        json={"status": status, "rc": 0, "event_count": 0, "project_revision": revision, "playbooks": list(playbooks)},
    )
    assert r.status_code == 200, r.text


@pytest.fixture
def scm(api):
    return api.post("/credentials", {"name": f"git-{uid()}", "kind": "scm", "username": "bot", "password": "t0ken"})


@pytest.fixture
def git(api, setup, scm):
    project = api.post(
        "/projects",
        {
            "name": f"git-{uid()}",
            "url": "https://git.example.com/infra.git",
            "branch": "main",
            "credential_id": scm["id"],
        },
    )
    template = api.post(
        "/templates",
        {
            "name": f"git-{uid()}",
            "project_id": project["id"],
            "playbook": "site.yml",
            "inventory_id": setup["inv"]["id"],
            "execution_environment_id": setup["template"]["execution_environment_id"],
            "limit": "targets",
            "extra_vars": {"a": 1},
            "prompts": ["limit", "extra_vars"],
        },
    )
    return {"project": project, "template": template}


# --- credentials -----------------------------------------------------------------------


def test_scm_credentials(api, scm, setup):
    assert scm["kind"] == "scm" and scm["has_password"] and not scm["has_become_password"]
    key = api.post(
        "/credentials", {"name": f"git-{uid()}", "kind": "scm", "ssh_private_key": KEY, "ssh_key_passphrase": "pp"}
    )
    assert key["username"] == "" and key["has_ssh_key_passphrase"]
    api.post("/credentials", {"name": f"x-{uid()}", "kind": "scm", "password": "p", "become_password": "b"}, expect=422)
    api.post(
        "/credentials", {"name": f"x-{uid()}", "kind": "scm", "password": "p", "ssh_key_passphrase": "p"}, expect=422
    )
    api.post("/credentials", {"name": f"x-{uid()}", "kind": "ssh", "ssh_private_key": KEY}, expect=422)  # no user
    # Machine credentials' keys may have a passphrase too.
    machine = {"name": f"x-{uid()}", "kind": "ssh", "username": "u", "ssh_key_passphrase": "p"}
    api.post("/credentials", {**machine, "password": "p"}, expect=422)  # for a key only
    login = api.post("/credentials", {**machine, "password": "p", "ssh_private_key": KEY})
    assert login["has_ssh_key_passphrase"]
    api.patch(f"/credentials/{login['id']}", {"ssh_private_key": None}, expect=422)
    login = api.patch(f"/credentials/{login['id']}", {"ssh_private_key": None, "ssh_key_passphrase": None})
    assert not login["has_ssh_key_passphrase"] and login["has_password"]
    api.post("/credentials", {"name": f"x-{uid()}", "kind": "git", "password": "p"}, expect=422)
    # Hosts and groups only take machine credentials.
    i = setup["inv"]["id"]
    api.post(
        f"/inventories/{i}/hosts", {"name": f"h-{uid()}", "address": "10.0.0.5", "credential_id": scm["id"]}, expect=422
    )


@pytest.mark.parametrize("kind", [["ed25519"], ["ecdsa"], ["rsa", "-m", "PEM"], ["rsa", "-m", "PKCS8"]])
def test_missing_key_passphrase(api, tmp_path, kind):
    """A key with a passphrase isn't saved without it: no job could log in."""

    def key(name, passphrase):
        subprocess.run(["ssh-keygen", "-q", "-t", *kind, "-N", passphrase, "-f", str(tmp_path / name)], check=True)
        return (tmp_path / name).read_text()

    locked, plain = key("locked", "secret"), key("plain", "")
    for credential in ({"kind": "ssh", "username": "u"}, {"kind": "scm"}):
        body = {**credential, "name": f"k-{uid()}"}
        for text in (locked, locked.strip(), locked.replace("\n", "\r\n")):
            r = api.post("/credentials", {**body, "ssh_private_key": text}, expect=422)
            assert r["detail"] == "ssh_key_passphrase: the SSH key has a passphrase, enter it too"
        cred = api.post("/credentials", {**body, "ssh_private_key": locked, "ssh_key_passphrase": "secret"})
        api.patch(f"/credentials/{cred['id']}", {"ssh_key_passphrase": None}, expect=422)
        api.patch(f"/credentials/{cred['id']}", {"ssh_private_key": plain, "ssh_key_passphrase": None})
        api.patch(f"/credentials/{cred['id']}", {"ssh_private_key": locked}, expect=422)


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
    api.post("/projects", {"name": f"l-{uid()}", "path": "/srv", "skip_tls_verify": True}, expect=422)  # git only
    api.post(
        "/projects",
        {"name": f"g-{uid()}", "url": "https://h/r.git", "credential_id": setup["deploy"]["id"]},
        expect=422,
    )  # machine credential
    api.patch(f"/projects/{p['id']}", {"url": None}, expect=422)
    assert api.patch(f"/projects/{p['id']}", {"branch": "v1.2", "credential_id": scm["id"]})["branch"] == "v1.2"


def test_sync_is_a_job(api, git, client, worker, admin):
    p = git["project"]
    job = api.post(f"/projects/{p['id']}/sync", {})
    assert job["kind"] == "project_sync" and job["project_id"] == p["id"] and job["template_id"] is None
    assert job["template_name"] == p["name"]
    pending = api.get(f"/projects/{p['id']}")
    assert pending["sync_status"] == "pending" and pending["sync_started_at"] == job["created_at"]  # requested
    api.post(f"/projects/{p['id']}/sync", {}, expect=409)  # one at a time

    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert spec["kind"] == "project_sync"
    # The organization's Library, with a job token (docs: design/library.md#installing); nothing after it.
    (library,) = spec["project"].pop("galaxy")
    assert library["url"].endswith("/api/library/Default/")
    assert library["token"].startswith(f"gldjob_{uuid.UUID(job['id']).hex}_")
    assert spec["project"] == {
        "id": p["id"],
        "url": p["url"],
        "branch": "main",
        "credential": {"kind": "scm", "username": "bot", "password": "t0ken"},
        "track_submodules": False,
        "lfs": False,
        "proxy": None,
        "ca_certificates": None,
        "skip_tls_verify": False,
        "proxy_direct": False,
        "install_requirements": True,
    }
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
    # The list shows when the latest sync started, whatever came of it.
    listed = next(x for x in api.get("/projects") if x["id"] == p["id"])
    assert listed["sync_started_at"] == api.get(f"/jobs/{job2['id']}")["started_at"] != listed["synced_at"]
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


@pytest.mark.skipif(not WORKER_SRC.exists(), reason="worker/ not checked out next to api/")
def test_specs_accepted_by_worker(api, git, client, worker):
    p = git["project"]
    sync = api.post(f"/projects/{p['id']}/sync", {})
    sync_spec = client.get(f"/api/internal/jobs/{sync['id']}/spec", headers=worker).json()
    finish_sync(client, worker, sync["id"])
    job = api.post(f"/templates/{git['template']['id']}/launch", {})
    job_spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    sys.path.insert(0, str(WORKER_SRC))
    try:
        from glodrik_worker.spec import JobSpec, SyncSpec, parse_any
    finally:
        sys.path.remove(str(WORKER_SRC))
    s = parse_any(sync_spec)
    assert isinstance(s, SyncSpec) and s.credential.password == "t0ken" and s.secrets()[0] == "t0ken"
    assert [x[:7] for x in s.secrets()[1:]] == ["gldjob_"]  # the Library's job token is masked too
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


# --- update on launch, a branch per template ------------------------------------------------


def test_update_on_launch(api, git, client, worker):
    t, p = git["template"], git["project"]
    api.patch(f"/projects/{p['id']}", {"update_on_launch": True})
    job = api.post(f"/templates/{t['id']}/launch", {})  # never synced: syncs first instead of refusing
    assert (job["status"], job["project_revision"], job["project_branch"]) == ("waiting", None, "main")
    sync = api.get(f"/jobs/{job['sync_job_id']}")
    assert sync["kind"] == "project_sync" and sync["status"] == "pending"
    assert api.get(f"/projects/{p['id']}")["sync_job_id"] == sync["id"]  # the project's own sync
    # A worker can't take a waiting job.
    assert client.post(f"/api/internal/jobs/{job['id']}/start", json={"worker": "w"}, headers=worker).status_code == 409
    # A second launch waits for the same sync.
    job2 = api.post(f"/templates/{t['id']}/launch", {})
    assert job2["sync_job_id"] == sync["id"]

    finish_sync(client, worker, sync["id"])
    for j in (job, job2):
        j = api.get(f"/jobs/{j['id']}")
        assert (j["status"], j["project_revision"]) == ("pending", C1)
    assert api.get(f"/projects/{p['id']}")["revision"] == C1

    # Without a cache time, every launch syncs; same-commit relaunches don't, latest ones do.
    job3 = api.post(f"/templates/{t['id']}/launch", {})
    assert job3["status"] == "waiting" and job3["sync_job_id"] != sync["id"]
    finish_sync(client, worker, job3["sync_job_id"], status="failed", revision=None, playbooks=[])
    failed = api.get(f"/jobs/{job3['id']}")
    assert failed["status"] == "error" and job3["sync_job_id"] in failed["error"] and failed["finished_at"]
    same = api.post(f"/jobs/{job['id']}/relaunch", {"revision": "same"})
    assert (same["status"], same["project_revision"], same["sync_job_id"]) == ("pending", C1, None)
    latest = api.post(f"/jobs/{job['id']}/relaunch", {"revision": "latest"})
    assert latest["status"] == "waiting"
    finish_sync(client, worker, latest["sync_job_id"], revision=C2)

    # Within the cache time, the last sync's commit is used.
    api.patch(f"/projects/{p['id']}", {"update_cache_seconds": 3600})
    cached = api.post(f"/templates/{t['id']}/launch", {})
    assert (cached["status"], cached["project_revision"], cached["sync_job_id"]) == ("pending", C2, None)
    api.patch(f"/projects/{p['id']}", {"update_cache_seconds": 86401}, expect=422)


def test_branch_per_template(api, git, client, worker, setup):
    t, p = git["template"], git["project"]
    api.patch(f"/templates/{t['id']}", {"branch": "feature/x"}, expect=422)  # not allowed by the project
    api.patch(f"/projects/{p['id']}", {"allow_branch_override": True})
    finish_sync(client, worker, api.post(f"/projects/{p['id']}/sync", {})["id"])
    # The playbook isn't checked against the project's own branch.
    t = api.patch(f"/templates/{t['id']}", {"branch": "feature/x", "playbook": "new.yml"})
    assert t["branch"] == "feature/x"
    api.patch(f"/templates/{t['id']}", {"branch": "-x"}, expect=422)

    job = api.post(f"/templates/{t['id']}/launch", {})
    assert (job["status"], job["project_branch"]) == ("waiting", "feature/x")
    sync = api.get(f"/jobs/{job['sync_job_id']}")
    assert sync["project_branch"] == "feature/x"
    spec = client.get(f"/api/internal/jobs/{sync['id']}/spec", headers=worker).json()
    assert spec["project"]["branch"] == "feature/x"
    # The project's own sync isn't this one and isn't blocked by it.
    assert api.get(f"/projects/{p['id']}")["sync_job_id"] != sync["id"]
    own = api.post(f"/projects/{p['id']}/sync", {})
    assert own["project_branch"] == "main"
    finish_sync(client, worker, own["id"])

    finish_sync(client, worker, sync["id"], revision=C2, playbooks=["new.yml"])
    j = api.get(f"/jobs/{job['id']}")
    assert (j["status"], j["project_revision"]) == ("pending", C2)
    proj = api.get(f"/projects/{p['id']}")
    assert (proj["revision"], proj["playbooks"]) == (C1, ["site.yml"])  # left alone by the branch sync

    # Launching again with the same commit keeps the branch and doesn't sync; syncing the branch again
    # makes a branch sync.
    same = api.post(f"/jobs/{job['id']}/relaunch", {"revision": "same"})
    assert (same["status"], same["project_revision"], same["project_branch"]) == ("pending", C2, "feature/x")
    again = api.post(f"/jobs/{sync['id']}/relaunch", {})
    assert again["kind"] == "project_sync" and again["project_branch"] == "feature/x"
    assert api.post(f"/jobs/{sync['id']}/relaunch", {})["id"] == again["id"]  # already pending

    # Taking the permission away stops launches of such templates.
    api.patch(f"/projects/{p['id']}", {"allow_branch_override": False})
    api.post(f"/templates/{t['id']}/launch", {}, expect=409)
    api.post(f"/jobs/{sync['id']}/relaunch", {}, expect=409)
    # Local projects have neither option.
    api.patch(f"/projects/{setup['project']['id']}", {"update_on_launch": True}, expect=422)


def test_cache_time_needs_update_on_launch(api, git, client, worker):
    """A template's branch is synced on every launch unless the project updates on launch (with a cache time)."""
    t, p = git["template"], git["project"]
    api.patch(f"/projects/{p['id']}", {"allow_branch_override": True, "update_cache_seconds": 3600})
    api.patch(f"/templates/{t['id']}", {"branch": "dev"})
    first = api.post(f"/templates/{t['id']}/launch", {})
    finish_sync(client, worker, first["sync_job_id"])
    second = api.post(f"/templates/{t['id']}/launch", {})
    assert second["status"] == "waiting"  # the cache time is ignored
    finish_sync(client, worker, second["sync_job_id"])
    api.patch(f"/projects/{p['id']}", {"update_on_launch": True})
    cached = api.post(f"/templates/{t['id']}/launch", {})
    assert (cached["status"], cached["project_revision"], cached["sync_job_id"]) == ("pending", C1, None)


# --- submodules, LFS, proxy, certificate authorities ---------------------------------------------


def _ca(name: str) -> str:
    import datetime as dt

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = dt.datetime.now(dt.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + dt.timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    return cert.public_bytes(serialization.Encoding.PEM).decode()


def test_proxy_and_ca_credentials(api, git, client, worker, scm):
    p = git["project"]
    proxy = api.post(
        "/credentials",
        {
            "name": f"proxy-{uid()}",
            "kind": "proxy",
            "url": "http://proxy.corp:3128",
            "username": "CORP\\svc-git",
            "password": "pr0xy",
        },
    )
    assert (proxy["kind"], proxy["url"], proxy["has_password"]) == ("proxy", "http://proxy.corp:3128", True)
    open_proxy = api.post("/credentials", {"name": f"proxy-{uid()}", "kind": "proxy", "url": "https://proxy2:8443"})
    assert not open_proxy["has_password"]  # a proxy without a login
    for bad in (
        {"username": "u", "password": "p"},  # no URL
        {"url": "http://user:pw@proxy:3128"},
        {"url": "socks5://proxy:1080"},
        {"url": "http://p:3128", "username": "u"},
        {"url": "http://p:3128", "password": "p"},
        {"url": "http://p:3128", "username": "u", "password": "p", "ssh_private_key": KEY},
    ):
        api.post("/credentials", {"name": f"x-{uid()}", "kind": "proxy", **bad}, expect=422)
    # Machine credentials keep name-like usernames, and URLs and certificates belong to their kinds.
    api.post("/credentials", {"name": f"x-{uid()}", "kind": "ssh", "username": "CORP\\x", "password": "p"}, expect=422)
    api.post("/credentials", {"name": f"x-{uid()}", "kind": "scm", "password": "p", "url": "http://p:1"}, expect=422)

    ca1, ca2 = _ca("Corp Root"), _ca("Corp Sub")
    ca = api.post("/credentials", {"name": f"ca-{uid()}", "kind": "ca", "certificates": f"junk before\n{ca1}\n{ca2}"})
    assert ca["certificates"] == ca1 + ca2 and not ca["has_password"]
    for bad in (
        {},
        {"certificates": "-----BEGIN CERTIFICATE-----\nAAAA\n"},
        {"certificates": ca1, "password": "p"},
        {"certificates": ca1, "username": "u"},
    ):
        api.post("/credentials", {"name": f"x-{uid()}", "kind": "ca", **bad}, expect=422)
    assert api.patch(f"/credentials/{ca['id']}", {"certificates": ca2})["certificates"] == ca2
    api.patch(f"/credentials/{ca['id']}", {"certificates": "nope"}, expect=422)

    api.patch(f"/projects/{p['id']}", {"proxy_credential_id": scm["id"]}, expect=422)  # wrong kinds
    api.patch(f"/projects/{p['id']}", {"ca_credential_id": proxy["id"]}, expect=422)
    out = api.patch(
        f"/projects/{p['id']}",
        {"proxy_credential_id": proxy["id"], "ca_credential_id": ca["id"], "lfs": True, "track_submodules": True},
    )
    assert (out["proxy_credential_id"], out["ca_credential_id"], out["lfs"]) == (proxy["id"], ca["id"], True)
    assert "pr0xy" not in str(out)

    job = api.post(f"/projects/{p['id']}/sync", {})
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()["project"]
    assert spec["proxy"] == {"url": "http://proxy.corp:3128", "username": "CORP\\svc-git", "password": "pr0xy"}
    assert spec["ca_certificates"] == ca2 and spec["lfs"] and spec["track_submodules"]
    assert spec["skip_tls_verify"] is False  # checked unless the project says otherwise
    finish_sync(client, worker, job["id"])
    # Skipping the certificate check: the project's choice, in its sync's spec.
    assert api.patch(f"/projects/{p['id']}", {"skip_tls_verify": True})["skip_tls_verify"] is True
    skipped = api.post(f"/projects/{p['id']}/sync", {})
    assert client.get(f"/api/internal/jobs/{skipped['id']}/spec", headers=worker).json()["project"]["skip_tls_verify"]
    finish_sync(client, worker, skipped["id"])
    api.patch(f"/projects/{p['id']}", {"skip_tls_verify": False})
    # Connecting directly: not with a proxy credential; without one, not through the worker host's proxy either.
    api.patch(f"/projects/{p['id']}", {"proxy_direct": True}, expect=422)  # the proxy credential is still set
    out = api.patch(f"/projects/{p['id']}", {"proxy_direct": True, "proxy_credential_id": None})
    assert (out["proxy_direct"], out["proxy_credential_id"]) == (True, None)
    direct = api.post(f"/projects/{p['id']}/sync", {})
    assert client.get(f"/api/internal/jobs/{direct['id']}/spec", headers=worker).json()["project"]["proxy_direct"]
    finish_sync(client, worker, direct["id"])
    api.patch(f"/projects/{p['id']}", {"proxy_direct": False, "proxy_credential_id": proxy["id"]})
    # A proxy without a login.
    api.patch(f"/projects/{p['id']}", {"proxy_credential_id": open_proxy["id"]})
    job2 = api.post(f"/projects/{p['id']}/sync", {})
    spec = client.get(f"/api/internal/jobs/{job2['id']}/spec", headers=worker).json()["project"]
    assert spec["proxy"] == {"url": "https://proxy2:8443", "username": None, "password": None}
    # Credentials in use can't be deleted.
    api.delete(f"/credentials/{ca['id']}", expect=409)
    api.delete(f"/credentials/{open_proxy['id']}", expect=409)


def test_jobs_record_submodule_commits(api, git, client, worker):
    t, p = git["template"], git["project"]
    subs1 = [{"path": "roles/common", "commit": C2, "module": "modules/roles/common"}]
    sync = api.post(f"/projects/{p['id']}/sync", {})
    r = client.post(f"/api/internal/jobs/{sync['id']}/start", json={"worker": "w"}, headers=worker)
    bad = {
        "status": "successful",
        "project_revision": C1,
        "playbooks": ["site.yml"],
        "project_submodules": [{"path": "../x", "commit": C2, "module": "modules/x"}],
    }
    assert client.post(f"/api/internal/jobs/{sync['id']}/finish", json=bad, headers=worker).status_code == 422
    r = client.post(
        f"/api/internal/jobs/{sync['id']}/finish", headers=worker, json={**bad, "project_submodules": subs1}
    )
    assert r.status_code == 200, r.text
    assert api.get(f"/projects/{p['id']}")["submodules"] == subs1
    job = api.post(f"/templates/{t['id']}/launch", {})
    assert job["project_submodules"] == subs1
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert spec["project_submodules"] == subs1 and spec["project_lfs"] is False

    # A newer sync with another submodule commit; the same commit keeps the old submodules.
    subs2 = [{**subs1[0], "commit": "3" * 40}]
    sync2 = api.post(f"/projects/{p['id']}/sync", {})
    client.post(f"/api/internal/jobs/{sync2['id']}/start", json={"worker": "w"}, headers=worker)
    client.post(
        f"/api/internal/jobs/{sync2['id']}/finish",
        headers=worker,
        json={"status": "successful", "project_revision": C1, "playbooks": ["site.yml"], "project_submodules": subs2},
    )
    assert api.post(f"/jobs/{job['id']}/relaunch", {"revision": "same"})["project_submodules"] == subs1
    assert api.post(f"/jobs/{job['id']}/relaunch", {"revision": "latest"})["project_submodules"] == subs2


# --- timeouts, the sync queue, copying clones between workers ------------------------------------


def _stream_ids(v, key: str, job_id: str) -> bool:
    return any(f[b"job_id"].decode() == job_id for _, f in v.xrange(key))


def test_syncs_are_dispatched_and_announced(api, git, client, worker, settings, valkey_client):
    from glodrik_api.queue import Keys

    keys = Keys(settings.valkey_prefix)
    t, p = git["template"], git["project"]
    sync = api.post(f"/projects/{p['id']}/sync", {})
    assert sync["assigned_worker"] == "w" and _stream_ids(valkey_client, keys.worker("w"), sync["id"])
    assert sync["timeout_seconds"] == 300  # the project's default

    client.post(f"/api/internal/jobs/{sync['id']}/start", json={"worker": "w"}, headers=worker)
    bad = {"status": "successful", "project_revision": C1, "project_source": "relative/path"}
    assert client.post(f"/api/internal/jobs/{sync['id']}/finish", json=bad, headers=worker).status_code == 422
    r = client.post(
        f"/api/internal/jobs/{sync['id']}/finish",
        headers=worker,
        json={**bad, "playbooks": ["site.yml"], "project_source": "ssh://glodrik@infra01:2222/projects"},
    )
    assert r.status_code == 200, r.text
    announced = [f for _, f in valkey_client.xrange(keys.synced)]
    assert {
        b"project_id": p["id"].encode(),
        b"revision": C1.encode(),
        b"source": b"ssh://glodrik@infra01:2222/projects",
    } in announced

    job = api.post(f"/templates/{t['id']}/launch", {})
    assert _stream_ids(valkey_client, keys.worker("w"), job["id"]) and job["timeout_seconds"] == 0
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert spec["project_source"] == "ssh://glodrik@infra01:2222/projects" and spec["timeout"] == 0


def test_timeouts(api, git, client, worker, settings, valkey_client):
    from datetime import UTC, datetime, timedelta

    from glodrik_api import lifecycle
    from glodrik_api.queue import Keys

    t, p = git["template"], git["project"]
    api.patch(f"/projects/{p['id']}", {"sync_timeout_seconds": 60, "update_on_launch": True})
    api.patch(f"/templates/{t['id']}", {"timeout_seconds": 36000})
    api.patch(f"/projects/{p['id']}", {"sync_timeout_seconds": 86401}, expect=422)
    api.patch(f"/templates/{t['id']}", {"timeout_seconds": -1}, expect=422)

    job = api.post(f"/templates/{t['id']}/launch", {})
    sync_id = job["sync_job_id"]
    assert api.get(f"/jobs/{sync_id}")["timeout_seconds"] == 60
    spec = client.get(f"/api/internal/jobs/{sync_id}/spec", headers=worker).json()
    assert spec["timeout"] == 60
    assert client.post(f"/api/internal/jobs/{sync_id}/start", json={"worker": "w"}, headers=worker).status_code == 200

    sessions, keys = client.app.state.sessions, Keys(settings.valkey_prefix)
    now = datetime.now(UTC)
    lifecycle.reap(sessions, valkey_client, keys, now=now)
    assert api.get(f"/jobs/{sync_id}")["status"] == "running"  # not overdue yet
    assert lifecycle.reap(sessions, valkey_client, keys, now=now + timedelta(seconds=125)) >= 1
    sync = api.get(f"/jobs/{sync_id}")
    assert sync["status"] == "error" and "no result from worker w within 60 s" in sync["error"]
    assert api.get(f"/projects/{p['id']}")["sync_status"] == "error"
    waiting = api.get(f"/jobs/{job['id']}")
    assert waiting["status"] == "error" and sync_id in waiting["error"]
    # The worker reporting later is refused; the project can be synced again.
    r = client.post(f"/api/internal/jobs/{sync_id}/finish", json={"status": "successful"}, headers=worker)
    assert r.status_code == 409
    again = api.post(f"/projects/{p['id']}/sync", {})
    finish_sync(client, worker, again["id"])

    # A playbook job with the template's timeout of 10 hours.
    api.patch(f"/projects/{p['id']}", {"update_on_launch": False})
    long = api.post(f"/templates/{t['id']}/launch", {})
    assert long["timeout_seconds"] == 36000
    client.post(f"/api/internal/jobs/{long['id']}/start", json={"worker": "w"}, headers=worker)
    lifecycle.reap(sessions, valkey_client, keys, now=now + timedelta(hours=9))
    assert api.get(f"/jobs/{long['id']}")["status"] == "running"
    lifecycle.reap(sessions, valkey_client, keys, now=now + timedelta(hours=11))
    assert api.get(f"/jobs/{long['id']}")["status"] == "error"
    # Without a timeout, nothing is reaped.
    api.patch(f"/templates/{t['id']}", {"timeout_seconds": 0})
    endless = api.post(f"/templates/{t['id']}/launch", {})
    client.post(f"/api/internal/jobs/{endless['id']}/start", json={"worker": "w"}, headers=worker)
    lifecycle.reap(sessions, valkey_client, keys, now=now + timedelta(days=30))
    assert api.get(f"/jobs/{endless['id']}")["status"] == "running"


# --- collections and roles from requirements files -----------------------------------------------


C3 = "3" * 40


def test_galaxy_servers_per_organization(api, git, client, worker, default_team):
    p = git["project"]
    org = default_team["organization_id"]
    # The organization's servers serve every team's syncs: credentials the organization owns.
    hub = api.post(
        "/credentials",
        {
            "name": f"hub-{uid()}",
            "kind": "galaxy",
            "url": "https://hub.corp/api/galaxy/",
            "auth_url": "https://sso.corp/auth/realms/x/token",
            "password": "hub-t0ken",
            "organization_id": org,
        },
    )
    assert (hub["url"], hub["auth_url"], hub["has_password"]) == (
        "https://hub.corp/api/galaxy/",
        "https://sso.corp/auth/realms/x/token",
        True,
    )
    public = api.post(
        "/credentials",
        {"name": f"galaxy-{uid()}", "kind": "galaxy", "url": "https://galaxy.ansible.com/", "organization_id": org},
    )
    teams_own = api.post(
        "/credentials", {"name": f"galaxy-{uid()}", "kind": "galaxy", "url": "https://galaxy.ansible.com/"}
    )
    api.patch(f"/organizations/{org}", {"galaxy_credential_ids": [teams_own["id"]]}, expect=422)
    for bad in (
        {},
        {"url": "ftp://x"},
        {"url": "https://h/", "username": "u", "password": "p"},
        {"url": "https://h/", "ssh_private_key": KEY},
    ):
        api.post("/credentials", {"name": f"x-{uid()}", "kind": "galaxy", **bad}, expect=422)
    api.post(
        "/credentials",
        {"name": f"x-{uid()}", "kind": "proxy", "url": "http://p:1", "auth_url": "https://sso/"},
        expect=422,
    )

    out = api.patch(f"/organizations/{org}", {"galaxy_credential_ids": [hub["id"], public["id"]]})
    assert out["galaxy_credential_ids"] == [hub["id"], public["id"]]
    api.patch(f"/organizations/{org}", {"galaxy_credential_ids": [hub["id"], hub["id"]]}, expect=422)
    scm = api.post("/credentials", {"name": f"s-{uid()}", "kind": "scm", "password": "p"})
    api.patch(f"/organizations/{org}", {"galaxy_credential_ids": [scm["id"]]}, expect=422)

    sync = api.post(f"/projects/{p['id']}/sync", {})
    spec = client.get(f"/api/internal/jobs/{sync['id']}/spec", headers=worker).json()["project"]
    assert spec["install_requirements"] is True
    assert spec["galaxy"] == [
        {
            "url": "https://hub.corp/api/galaxy/",
            "auth_url": "https://sso.corp/auth/realms/x/token",
            "token": "hub-t0ken",
        },
        {"url": "https://galaxy.ansible.com/", "auth_url": None, "token": None},
    ]
    assert "hub-t0ken" not in str(api.get(f"/organizations/{org}"))
    api.patch(f"/organizations/{org}", {"galaxy_credential_ids": ["library"]})  # as the migration left it
    finish_sync(client, worker, sync["id"])


def test_jobs_run_the_content_commit(api, git, client, worker):
    """A sync with requirements reports a content commit; jobs record and extract it, launching again with the
    same commit keeps it, a newer sync of the same commit gives a new one."""
    t, p = git["template"], git["project"]

    def sync_with(content):
        job = api.post(f"/projects/{p['id']}/sync", {})
        client.post(f"/api/internal/jobs/{job['id']}/start", json={"worker": "w"}, headers=worker)
        r = client.post(
            f"/api/internal/jobs/{job['id']}/finish",
            headers=worker,
            json={
                "status": "successful",
                "project_revision": C1,
                "playbooks": ["site.yml"],
                "project_content_revision": content,
            },
        )
        assert r.status_code == 200, r.text
        return api.get(f"/jobs/{job['id']}")

    assert sync_with(C2)["project_content_revision"] == C2
    assert api.get(f"/projects/{p['id']}")["content_revision"] == C2
    job = api.post(f"/templates/{t['id']}/launch", {})
    assert (job["project_revision"], job["project_content_revision"]) == (C1, C2)
    spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
    assert spec["project_content_revision"] == C2

    sync_with(C3)  # the same commit, other collection versions
    same = api.post(f"/jobs/{job['id']}/relaunch", {"revision": "same"})
    latest = api.post(f"/jobs/{job['id']}/relaunch", {"revision": "latest"})
    assert (same["project_content_revision"], latest["project_content_revision"]) == (C2, C3)
    # Without requirements, there's no content commit.
    sync_with(None)
    assert api.post(f"/templates/{t['id']}/launch", {})["project_content_revision"] is None
    assert api.patch(f"/projects/{p['id']}", {"install_requirements": False})["install_requirements"] is False


def test_branch_playbooks_and_job_warnings(api, git, client, worker):
    """A template's own branch gets its playbooks from that branch's latest sync; jobs keep their worker's
    warnings (docs: design/projects.md)."""
    t, p = git["template"], git["project"]
    api.get(f"/projects/{p['id']}/playbooks", expect=404)  # never synced
    finish_sync(client, worker, api.post(f"/projects/{p['id']}/sync", {})["id"], playbooks=("site.yml",))
    api.patch(f"/projects/{p['id']}", {"allow_branch_override": True})
    api.patch(f"/templates/{t['id']}", {"branch": "feature"})
    job = api.post(f"/templates/{t['id']}/launch", {})
    finish_sync(client, worker, job["sync_job_id"], revision=C2, playbooks=("site.yml", "feature.yml"))
    own = api.get(f"/projects/{p['id']}/playbooks")
    assert (own["branch"], own["revision"], own["playbooks"]) == ("main", C1, ["site.yml"])
    feature = api.get(f"/projects/{p['id']}/playbooks?branch=feature")
    assert (feature["revision"], feature["playbooks"]) == (C2, ["site.yml", "feature.yml"])
    api.get(f"/projects/{p['id']}/playbooks?branch=other", expect=404)
    # A failed sync of the branch doesn't replace them.
    failed = api.post(f"/projects/{p['id']}/sync", {})
    finish_sync(client, worker, failed["id"], status="failed", revision=None, playbooks=())
    assert api.get(f"/projects/{p['id']}/playbooks")["playbooks"] == ["site.yml"]

    assert client.post(f"/api/internal/jobs/{job['id']}/start", json={"worker": "w"}, headers=worker).status_code == 200
    warning = "1 LFS file isn't on the worker and stays a pointer file: big.bin"
    r = client.post(
        f"/api/internal/jobs/{job['id']}/finish",
        headers=worker,
        json={"status": "successful", "rc": 0, "warnings": [warning]},
    )
    assert r.status_code == 200, r.text
    assert api.get(f"/jobs/{job['id']}")["warnings"] == [warning]
    r = client.post(
        f"/api/internal/jobs/{job['id']}/finish", headers=worker, json={"status": "failed", "warnings": ["x"] * 21}
    )
    assert r.status_code == 422


def test_sync_error_on_the_project(api, git, client, worker):
    p = git["project"]
    sync = api.post(f"/projects/{p['id']}/sync", {})
    assert (
        client.post(f"/api/internal/jobs/{sync['id']}/start", json={"worker": "w"}, headers=worker).status_code == 200
    )
    r = client.post(
        f"/api/internal/jobs/{sync['id']}/finish",
        headers=worker,
        json={"status": "failed", "rc": 2, "error": "Authentication failed (publickey)"},
    )
    assert r.status_code == 200, r.text
    got = api.get(f"/projects/{p['id']}")
    assert (got["sync_status"], got["sync_error"]) == ("failed", "Authentication failed (publickey)")
    finish_sync(client, worker, api.post(f"/projects/{p['id']}/sync", {})["id"])
    assert api.get(f"/projects/{p['id']}")["sync_error"] is None


CATALOG = {
    "playbooks": [
        {
            "path": "site.yml",
            "name": "Apply the complete Linux baseline",
            "plays": [
                {
                    "name": "Apply the complete Linux baseline",
                    "hosts": "all",
                    "become": True,
                    "roles": ["common", {"role": "nginx", "tags": ["web"]}],
                }
            ],
            "plays_more": 0,
            "tags": [{"play": "Apply the complete Linux baseline", "tags": ["always", "web"]}],
            "tags_error": None,
        }
    ],
    "roles": [
        {
            "name": "baseline",
            "path": "roles/baseline",
            "source": "repository",
            "version": None,
            "description": "Linux baseline",
            "meta": {"author": "ops", "dependencies": ["common"]},
            "collection": None,
        },
        {
            "name": "myrole",
            "path": ".glodrik/roles/myrole",
            "source": "requirements",
            "version": "v2.1",
            "description": None,
            "meta": None,
            "collection": None,
        },
        {
            "name": "ansible.posix.firewalld",
            "source": "requirements",
            "version": "1.6.2",
            "path": ".glodrik/collections/ansible_collections/ansible/posix/roles/firewalld",
            "description": None,
            "meta": None,
            "collection": "ansible.posix",
        },
    ],
    "collections": [
        {
            "name": "ansible.posix",
            "path": ".glodrik/collections/ansible_collections/ansible/posix",
            "source": "requirements",
            "version": "1.6.2",
            "description": "POSIX",
        }
    ],
}


def test_automation_content_descriptions_and_project_jobs(api, git, client, worker):
    t, p = git["template"], git["project"]
    api.get(f"/projects/{p['id']}/content", expect=404)
    sync = api.post(f"/projects/{p['id']}/sync", {})
    assert (
        client.post(f"/api/internal/jobs/{sync['id']}/start", json={"worker": "w"}, headers=worker).status_code == 200
    )
    r = client.post(
        f"/api/internal/jobs/{sync['id']}/finish",
        headers=worker,
        json={
            "status": "successful",
            "project_revision": C1,
            "playbooks": ["site.yml"],
            "project_content_revision": C2,
            "catalog": CATALOG,
        },
    )
    assert r.status_code == 200, r.text
    content = api.get(f"/projects/{p['id']}/content")
    assert (content["branch"], content["revision"], content["content_revision"], content["job_id"]) == (
        "main",
        C1,
        C2,
        sync["id"],
    )
    assert content["playbooks"] == CATALOG["playbooks"] and content["roles"] == CATALOG["roles"]
    assert content["collections"][0]["version"] == "1.6.2"
    api.get(f"/projects/{p['id']}/content?branch=other", expect=404)
    # The worker's data is checked: sources, lengths, counts.
    bad = api.post(f"/projects/{p['id']}/sync", {})
    assert client.post(f"/api/internal/jobs/{bad['id']}/start", json={"worker": "w"}, headers=worker).status_code == 200
    for catalog in (
        {"roles": [{**CATALOG["roles"][0], "source": "elsewhere"}]},
        {"playbooks": [{"path": "/etc/passwd"}]},
        {"playbooks": [{"path": "site.yml", "plays": [{}] * 51}]},
        {"playbooks": [{"path": "site.yml", "plays_more": -1}]},
        {"playbooks": [{"path": "site.yml", "tags": [{"play": "p", "tags": ["x" * 101]}]}]},
        {"playbooks": [{"path": "site.yml", "tags_error": "x" * 301}]},
        {"collections": [{**CATALOG["collections"][0], "description": "x" * 301}]},
    ):
        r = client.post(
            f"/api/internal/jobs/{bad['id']}/finish",
            headers=worker,
            json={"status": "successful", "project_revision": C1, "catalog": catalog},
        )
        assert r.status_code == 422, catalog
    r = client.post(
        f"/api/internal/jobs/{bad['id']}/finish",
        headers=worker,  # without a catalog
        json={"status": "successful", "project_revision": C1, "playbooks": ["site.yml"]},
    )
    assert r.status_code == 200, r.text  # the last sync with one stays
    assert api.get(f"/projects/{p['id']}/content")["job_id"] == sync["id"]

    # Descriptions.
    api.patch(f"/projects/{p['id']}", {"description": "RHEL configuration and hardening"})
    assert api.get(f"/projects/{p['id']}")["description"] == "RHEL configuration and hardening"
    api.patch(f"/templates/{t['id']}", {"description": "Weekly patching"})
    assert api.get(f"/templates/{t['id']}")["description"] == "Weekly patching"
    api.patch(f"/templates/{t['id']}", {"description": "x" * 501}, expect=422)
    assert api.post("/projects", {"name": f"d-{uid()}", "path": "/tmp"})["description"] == ""

    # The project's jobs: its syncs and the jobs that ran it.
    job = api.post(f"/templates/{t['id']}/launch", {})
    ids = {j["id"] for j in api.get(f"/jobs?project={p['id']}")}
    assert {sync["id"], bad["id"], job["id"]} <= ids
    other = api.post("/projects", {"name": f"o-{uid()}", "path": "/tmp"})
    assert api.get(f"/jobs?project={other['id']}") == []


def test_sync_step(api, git, client, worker, valkey_client, settings):
    """A running sync shows the task it's at, out of the tasks the last successful sync ran."""
    from test_jobs import send_events, wait_for

    p = git["project"]

    def task(counter, name):
        return {"counter": counter, "event": "playbook_on_task_start", "stdout": "", "event_data": {"task": name}}

    def start(n):
        sync = api.post(f"/projects/{p['id']}/sync", {})
        assert (
            client.post(f"/api/internal/jobs/{sync['id']}/start", json={"worker": "w"}, headers=worker).status_code
            == 200
        )
        send_events(valkey_client, settings, sync["id"], [task(i + 1, f"Task {i + 1}") for i in range(n)])
        wait_for(lambda: len(api.get(f"/jobs/{sync['id']}/events")) == n)
        return sync

    first = start(2)
    got = api.get(f"/projects/{p['id']}")["sync_step"]
    assert got == {"step": 2, "steps": None, "task": "Task 2"}  # nothing to go by
    r = client.post(
        f"/api/internal/jobs/{first['id']}/finish",
        headers=worker,
        json={"status": "successful", "rc": 0, "event_count": 2, "project_revision": C1, "playbooks": ["site.yml"]},
    )
    assert r.status_code == 200, r.text
    assert api.get(f"/projects/{p['id']}")["sync_step"] is None
    start(1)
    listed = [x for x in api.get("/projects") if x["id"] == p["id"]][0]
    assert listed["sync_step"] == {"step": 1, "steps": 2, "task": "Task 1"}


def test_synced_branch(api, git, client, worker):
    """Without a branch set, the project shows the default branch the sync found."""
    p = git["project"]
    api.patch(f"/projects/{p['id']}", {"branch": None})
    sync = api.post(f"/projects/{p['id']}/sync", {})
    assert (
        client.post(f"/api/internal/jobs/{sync['id']}/start", json={"worker": "w"}, headers=worker).status_code == 200
    )
    body = {"status": "successful", "rc": 0, "project_revision": C1, "playbooks": ["site.yml"]}
    r = client.post(f"/api/internal/jobs/{sync['id']}/finish", headers=worker, json={**body, "synced_branch": "-x"})
    assert r.status_code == 422  # not a branch name
    r = client.post(f"/api/internal/jobs/{sync['id']}/finish", headers=worker, json={**body, "synced_branch": "trunk"})
    assert r.status_code == 200, r.text
    assert api.get(f"/projects/{p['id']}")["synced_branch"] == "trunk"
