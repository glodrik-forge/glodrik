#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The last release installed, data made in it, then upgraded with this checkout's installer and images, and the
data checked. Runs on the machine it installs Glodrik on, as a user who may use sudo; each step in a run of its
own, as CI shows them:

    upgrade.py install-old WORKDIR    the last release's installer from GitHub (UPGRADE_FROM: another release)
    upgrade.py prepare WORKDIR        the test git server, data, a sync and a job; what to check: WORKDIR/state.json
    upgrade.py install-new WORKDIR    this checkout's installer with the images built from it (images.sh)
    upgrade.py check WORKDIR
    upgrade.py logs WORKDIR           the containers and their logs, after a failure

UPGRADE_ACCOUNT and UPGRADE_PORT: another service account and port (default glodrik, 8443). The images: the ones
.github/scripts/images.sh builds or loads (management-ee broker api worker frontend debug), with their tags there.
Python's standard library only; ansible-playbook from PATH.
"""

from __future__ import annotations

import hashlib
import json
import os
import pwd
import secrets
import shutil
import ssl
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPOS = HERE.parents[1]
RELEASES = "https://api.github.com/repos/glodrik-forge/glodrik/releases"
# Another account and port than the defaults for a machine that already has a Glodrik.
ACCOUNT = os.environ.get("UPGRADE_ACCOUNT", "glodrik")
PORT = int(os.environ.get("UPGRADE_PORT", "8443"))
URL = f"https://127.0.0.1:{PORT}"
# The name of the machine for Glodrik and its jobs (glodrik_local_names): the test git server is on it too.
NAME = "glodrik.upgrade.test"
GIT_IMAGE = "localhost/glodrik-test-git:latest"
GIT_NAME = "glodrik-upgrade-git"
GIT_PORT = 18080
GIT_USER = "bot"
# images.sh's tags, and the names the installer of this checkout (VERSION latest) runs.
IMAGES = {
    "localhost/glodrik-api:test": "glodrik-api",
    "localhost/glodrik-worker:test": "glodrik-worker",
    "localhost/glodrik-frontend:latest": "glodrik-frontend",
    "localhost/glodrik-debug:test": "glodrik-debug",
}
WORKER_IMAGES = {
    "localhost/glodrik-broker:latest": "glodrik-broker",
    "localhost/glodrik-management-ee:test": "glodrik-management-ee",
}
PLAYBOOK = """\
---
- name: What the upgrade must keep
  hosts: localhost
  gather_facts: false
  tasks:
    - name: The application credential's value, the host's and the group's variables
      ansible.builtin.assert:
        that:
          - lookup('ansible.builtin.env', 'UPGRADE_TOKEN') | hash('sha256') == hostvars['upgrade-host']['token_sha256']
          - hostvars['upgrade-host']['role'] == 'web'
          - greeting == 'servus'
...
"""


def log(message: str) -> None:
    print(f"upgrade.py: {message}", flush=True)


def run(argv: list[str], check: bool = True, **kwargs: Any) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, check=check, text=True, **kwargs)


def as_account(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
    """A command as the service account, with its runtime directory, as the installer runs its podman."""
    uid = pwd.getpwnam(ACCOUNT).pw_uid
    env = [f"XDG_RUNTIME_DIR=/run/user/{uid}", f"DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/{uid}/bus"]
    return run(["sudo", "-u", ACCOUNT, "-H", "env", *env, *argv], cwd="/", **kwargs)


def inventory(work: Path) -> Path:
    """The same inventory for both installers, as users take theirs along to the next release's."""
    path = work / "inventory.yml"
    path.write_text(
        f"""\
glodrik:
  hosts:
    localhost:
      ansible_connection: local
      ansible_python_interpreter: /usr/bin/python3
  vars:
    glodrik_name: {NAME}
    glodrik_port: {PORT}
    glodrik_user: {ACCOUNT}
"""
    )
    return path


def playbook(installer: Path, work: Path, *extra: str) -> None:
    env = {**os.environ, "GLODRIK_ADMIN_PASSWORD": state(work)["admin_password"], "ANSIBLE_FORCE_COLOR": "1"}
    run(["ansible-playbook", "-i", str(inventory(work)), "playbook.yml", *extra], cwd=installer, env=env)


def state(work: Path) -> dict[str, Any]:
    path = work / "state.json"
    if not path.exists():
        path.write_text(json.dumps({"admin_password": secrets.token_urlsafe(18)}))
    loaded: dict[str, Any] = json.loads(path.read_text())
    return loaded


def save(work: Path, **values: Any) -> None:
    (work / "state.json").write_text(json.dumps({**state(work), **values}, indent=2))


def release() -> str:
    """The newest release that isn't a pre-release, or UPGRADE_FROM."""
    if os.environ.get("UPGRADE_FROM"):
        return os.environ["UPGRADE_FROM"]
    headers = {"Accept": "application/vnd.github+json"}
    if os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    with urllib.request.urlopen(urllib.request.Request(f"{RELEASES}/latest", headers=headers), timeout=30) as r:
        return str(json.load(r)["tag_name"])


def install_old(work: Path) -> None:
    version = release()
    name = f"glodrik-installer-{version}"
    url = f"https://github.com/glodrik-forge/glodrik/releases/download/{version}/{name}.tar.gz"
    log(f"installing {version} from {url}")
    tarball = work / f"{name}.tar.gz"
    with urllib.request.urlopen(url, timeout=120) as r, tarball.open("wb") as f:
        shutil.copyfileobj(r, f)
    with tarfile.open(tarball) as t:
        t.extractall(work, filter="data")
    save(work, release=version)
    playbook(work / name, work)


class Api:
    def __init__(self, token: str = "") -> None:
        self.token = token
        # The installer's certificate is self-signed.
        self.tls = ssl.create_default_context()
        self.tls.check_hostname = False
        self.tls.verify_mode = ssl.CERT_NONE

    def call(self, method: str, path: str, body: Any = None) -> Any:
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(f"{URL}/api{path}", method=method, data=data, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=60, context=self.tls) as r:
                return json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            raise SystemExit(f"upgrade.py: {method} {path}: {e.code} {e.read().decode()}") from None

    def sign_in(self, username: str, password: str) -> Api:
        return Api(self.call("POST", "/session", {"username": username, "password": password})["token"])

    def wait(self, job_id: str, timeout: int = 1900) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            job: dict[str, Any] = self.call("GET", f"/jobs/{job_id}")
            if job["status"] in ("successful", "failed", "error", "canceled"):
                return job
            time.sleep(2)
        raise SystemExit(f"upgrade.py: job {job_id} didn't finish in {timeout} s")

    def events(self, job_id: str) -> list[dict[str, Any]]:
        return list(self.call("GET", f"/jobs/{job_id}/events"))


def succeeded(api: Api, job: dict[str, Any]) -> dict[str, Any]:
    done = api.wait(job["id"])
    if done["status"] != "successful":
        output = "\n".join(e["stdout"] for e in api.events(job["id"]))
        raise SystemExit(f"upgrade.py: job {job['id']} {done['status']}: {done.get('error')}\n{output}")
    return done


def git_server(work: Path) -> str:
    """The system tests' git server on this machine, with the playbook; its address for Glodrik's jobs."""
    password = state(work).get("git_password") or secrets.token_urlsafe(18)
    save(work, git_password=password)
    run(["podman", "build", "-q", "-t", GIT_IMAGE, str(REPOS / "tests/system/gitserver")], capture_output=True)
    run(["podman", "rm", "-f", "-t", "1", GIT_NAME], capture_output=True)
    run(
        [
            *["podman", "run", "-d", "--name", GIT_NAME, "-p", f"{GIT_PORT}:8080"],
            *["-e", f"GIT_HTTP_USER={GIT_USER}", "-e", f"GIT_HTTP_PASSWORD={password}", GIT_IMAGE],
        ],
        stdout=subprocess.DEVNULL,
    )
    script = f"""
        git init -q --bare -b main /srv/git/demo.git
        cd /tmp && rm -rf w && git init -q -b main w && cd w
        git config user.email upgrade@example.com && git config user.name upgrade
        cat > upgrade.yml <<'EOF'
{PLAYBOOK}EOF
        git add -A && git commit -q -m upgrade && git push -q /srv/git/demo.git HEAD:main && git rev-parse HEAD"""
    commit = run(["podman", "exec", GIT_NAME, "sh", "-ec", script], capture_output=True).stdout.split()[-1]
    save(work, commit=commit)
    return f"http://{NAME}:{GIT_PORT}/demo.git"


def prepare(work: Path) -> None:
    url = git_server(work)
    s = state(work)
    admin = Api().sign_in("admin", s["admin_password"])
    org = next(o for o in admin.call("GET", "/organizations") if o["name"] == "Default")
    team = next(t for t in admin.call("GET", f"/teams?organization={org['id']}") if t["name"] == "Default")
    owner = {"team_id": team["id"]}
    user_password = secrets.token_urlsafe(18)
    user = admin.call("POST", "/users", {"username": "upgrade-user", "password": user_password})
    other = admin.call("POST", "/teams", {"organization_id": org["id"], "name": "Upgrade team"})
    token = secrets.token_urlsafe(18)
    git = admin.call(
        "POST",
        "/credentials",
        {"name": "upgrade-git", "kind": "scm", "username": GIT_USER, "password": s["git_password"], **owner},
    )
    app = admin.call(
        "POST",
        "/credentials",
        {"name": "upgrade-app", "kind": "environment", "environment": [{"name": "UPGRADE_TOKEN", "value": token}]}
        | owner,
    )
    project = admin.call(
        "POST",
        "/projects",
        # 0.2.0's worker copies the execution environment's image on its first job, which may take longer than the
        # default 5 minutes on slow disks.
        {
            "name": "upgrade",
            "url": url,
            "branch": "main",
            "credential_id": git["id"],
            "sync_timeout_seconds": 1800,
            **owner,
        },
    )
    sync = succeeded(admin, admin.call("POST", f"/projects/{project['id']}/sync", {}))
    inv = admin.call("POST", "/inventories", {"name": "upgrade", "vars": {"site": "upgrade"}, **owner})
    host = admin.call(
        "POST",
        f"/inventories/{inv['id']}/hosts",
        {"name": "upgrade-host", "address": "192.0.2.10", "vars": {"token_sha256": sha256(token)}},
    )
    group = admin.call(
        "POST", f"/inventories/{inv['id']}/groups", {"name": "web", "hosts": ["upgrade-host"], "vars": {"role": "web"}}
    )
    template = admin.call(
        "POST",
        "/templates",
        {
            "name": "upgrade",
            "project_id": project["id"],
            "playbook": "upgrade.yml",
            "inventory_id": inv["id"],
            "application_credential_ids": [app["id"]],
            "limit": "all",
            "extra_vars": {"greeting": "servus"},
            **owner,
        },
    )
    job = succeeded(admin, admin.call("POST", f"/templates/{template['id']}/launch", {}))
    save(
        work,
        user_password=user_password,
        ids={
            "user": user["id"],
            "team": other["id"],
            "git": git["id"],
            "app": app["id"],
            "project": project["id"],
            "inventory": inv["id"],
            "host": host["id"],
            "group": group["id"],
            "template": template["id"],
        },
        jobs={sync["id"]: len(admin.events(sync["id"])), job["id"]: len(admin.events(job["id"]))},
        revision=sync["project_revision"],
    )
    log(f"made the data; sync {sync['id']} and job {job['id']} successful")


def sha256(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def install_new(work: Path) -> None:
    """This checkout's installer with the images images.sh made, in the service account's podman under the names
    the installer runs, so it downloads none; the worker's own then into the worker."""
    registry = "ghcr.io/glodrik-forge"

    def load(images: dict[str, str], into: list[str]) -> None:
        names = [f"{registry}/{name}:latest" for name in images.values()]
        for local, name in zip(images, names, strict=True):
            run(["podman", "tag", local, name])
        archive = subprocess.Popen(["podman", "save", "-q", "-m", *names], stdout=subprocess.PIPE)
        as_account([*into, "podman", "load", "-q"], stdin=archive.stdout, stdout=subprocess.DEVNULL)
        if archive.wait() != 0:
            raise SystemExit("upgrade.py: podman save failed")

    load(IMAGES, [])
    playbook(REPOS / "install/ansible", work, "-e", "glodrik_pull=false")
    load(WORKER_IMAGES, ["podman", "exec", "-i", "glodrik-worker"])
    log("upgraded")


def check(work: Path) -> None:
    s = state(work)
    ids = s["ids"]
    admin = Api().sign_in("admin", s["admin_password"])
    Api().sign_in("upgrade-user", s["user_password"])
    for kind, path in (
        ("user", f"/users/{ids['user']}"),
        ("team", f"/teams/{ids['team']}"),
        ("git", f"/credentials/{ids['git']}"),
        ("app", f"/credentials/{ids['app']}"),
        ("project", f"/projects/{ids['project']}"),
        ("inventory", f"/inventories/{ids['inventory']}"),
        ("host", f"/inventories/{ids['inventory']}/hosts/{ids['host']}"),
        ("template", f"/templates/{ids['template']}"),
    ):
        admin.call("GET", path)
        log(f"{kind} is there")
    inv = admin.call("GET", f"/inventories/{ids['inventory']}")
    host = admin.call("GET", f"/inventories/{ids['inventory']}/hosts/{ids['host']}")
    groups = admin.call("GET", f"/inventories/{ids['inventory']}/groups")
    assert inv["vars"] == {"site": "upgrade"}, inv
    assert "token_sha256" in host["vars"], host
    assert [(g["name"], g["vars"]) for g in groups if g["id"] == ids["group"]] == [("web", {"role": "web"})], groups
    for job_id, count in s["jobs"].items():
        job = admin.call("GET", f"/jobs/{job_id}")
        assert job["status"] == "successful", job
        assert len(admin.events(job_id)) == count, f"job {job_id}: {count} events before"
    log("the jobs from before and their output are there")
    # Both only succeed with the credentials' secrets decrypted, so with the same secret key.
    sync = succeeded(admin, admin.call("POST", f"/projects/{ids['project']}/sync", {}))
    assert sync["project_revision"] == s["revision"] == s["commit"], sync
    job = succeeded(admin, admin.call("POST", f"/templates/{ids['template']}/launch", {}))
    log(f"sync {sync['id']} and job {job['id']} after the upgrade successful")


def logs(work: Path) -> None:
    as_account(["podman", "ps", "--all"], check=False)
    names = as_account(["podman", "ps", "--all", "--format", "{{.Names}}"], capture_output=True, check=False)
    for name in names.stdout.split():
        print(f"::group::{name}", flush=True)
        as_account(["podman", "logs", "--tail", "300", name], check=False)
        print("::endgroup::", flush=True)
    # Services that died leave no container behind (--rm): the account's journal says why.
    print("::group::systemd units and journal of the account", flush=True)
    as_account(["systemctl", "--user", "list-units", "--all", "--no-pager", "glodrik*"], check=False)
    uid = str(pwd.getpwnam(ACCOUNT).pw_uid)
    run(["sudo", "journalctl", f"_UID={uid}", "--no-pager", "--lines", "400"], check=False)
    print("::endgroup::", flush=True)
    shown = {k: v for k, v in state(work).items() if not k.endswith("password")}
    print(f"::group::state.json\n{json.dumps(shown, indent=2)}\n::endgroup::", flush=True)


def main() -> None:
    steps = {"install-old": install_old, "prepare": prepare, "install-new": install_new, "check": check, "logs": logs}
    if len(sys.argv) != 3 or sys.argv[1] not in steps:
        raise SystemExit(__doc__)
    work = Path(sys.argv[2]).resolve()
    work.mkdir(parents=True, exist_ok=True)
    steps[sys.argv[1]](work)


if __name__ == "__main__":
    main()
