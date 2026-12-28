# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Git projects through the API: syncs as jobs over SSH and HTTP, jobs running their recorded commit,
launching again with the same or the latest commit.

A test git server (gitserver/, built as localhost/glodrik-test-git) serves one repository over SSH
(key with a passphrase) and over HTTP with basic auth. It listens on this machine's outward address
only while the tests run, because the management EE can't reach the host's loopback (see the architecture);
the EE reaches that address as host.containers.internal.
"""

from __future__ import annotations

import shutil
import socket
import subprocess
import time
import uuid
from pathlib import Path

import pytest

from conftest import EE, HERE, WORKER

IMAGE = "localhost/glodrik-test-git:latest"
RSYNC_IMAGE = "localhost/glodrik-test-rsync:latest"
HTTP_USER, HTTP_PASSWORD = "bot", f"tok-{uuid.uuid4().hex}"
PROXY_USER, PROXY_PASSWORD = "CORP\\svc-git", f"px:{uuid.uuid4().hex}@"  # needs URL-encoding
PASSPHRASE = f"pass-{uuid.uuid4().hex}"
REPO = "/srv/git/demo.git"

PLAYBOOK = """\
- name: Version
  hosts: localhost
  gather_facts: false
  tasks:
    - name: Show the version
      ansible.builtin.debug:
        msg: "version-{{ lookup('file', 'VERSION') | trim }}"
"""


def make_ca(d: Path) -> str:
    """A CA and a certificate for host.containers.internal signed by it, in d (readable by the git
    server); returns the CA certificate (PEM)."""
    d.mkdir()

    def openssl(*args: str) -> None:
        subprocess.run(["openssl", *args], check=True, capture_output=True, cwd=d)

    openssl(
        "req",
        "-x509",
        "-newkey",
        "ec",
        "-pkeyopt",
        "ec_paramgen_curve:P-256",
        "-nodes",
        "-days",
        "1",
        "-subj",
        "/CN=Glodrik test CA",
        "-keyout",
        "ca.key",
        "-out",
        "ca.pem",
    )
    openssl(
        "req",
        "-newkey",
        "ec",
        "-pkeyopt",
        "ec_paramgen_curve:P-256",
        "-nodes",
        "-subj",
        "/CN=host.containers.internal",
        "-keyout",
        "key.pem",
        "-out",
        "req.pem",
    )
    (d / "ext").write_text("subjectAltName=DNS:host.containers.internal\n")
    openssl(
        "x509",
        "-req",
        "-in",
        "req.pem",
        "-CA",
        "ca.pem",
        "-CAkey",
        "ca.key",
        "-CAcreateserial",
        "-days",
        "1",
        "-extfile",
        "ext",
        "-out",
        "cert.pem",
    )
    for f in d.iterdir():
        f.chmod(0o644)
    (d / "ca.key").unlink()
    return (d / "ca.pem").read_text()


def host_address() -> str:
    """The address this machine uses outwards; containers reach it, unlike the loopback."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("192.0.2.1", 9))
        return s.getsockname()[0]


class GitServer:
    def __init__(self, name: str, ports: dict[int, int], key: Path, ca: str) -> None:
        self.name, self.key, self.ca = name, key, ca
        address = "host.containers.internal"
        self.ssh_url = f"ssh://git@{address}:{ports[2222]}{REPO}"
        self.http_url = f"http://{address}:{ports[8080]}/demo.git"
        self.https = f"https://{address}:{ports[8443]}"
        self.proxy_url = f"http://{address}:{ports[3128]}"

    def sh(self, script: str) -> str:
        r = subprocess.run(["podman", "exec", self.name, "sh", "-ec", script], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        return r.stdout.strip()

    def commit(
        self, version: str, extra: dict[str, str] | None = None, branch: str = "main", remove: tuple[str, ...] = ()
    ) -> str:
        """Commits VERSION (and extra files, without the removed ones) to branch, which starts from main
        if it's new; returns the commit."""
        files = {
            "VERSION": version,
            "version.yml": PLAYBOOK,
            "roles/r/tasks/main.yml": "- hosts: all\n",
            **(extra or {}),
        }
        writes = "\n".join(f"mkdir -p \"$(dirname {n})\" && cat > {n} <<'EOF'\n{t}\nEOF" for n, t in files.items())
        removes = "\n".join(f"rm -f {n}" for n in remove)
        return self.sh(f"""
            cd /tmp && rm -rf w && git clone -q {REPO} w 2>/dev/null || git init -q -b main w
            cd w && git config user.email t@example.com && git config user.name test
            git checkout -q {branch} 2>/dev/null || git checkout -q -b {branch}
            {removes}
            {writes}
            git add -A && git commit -q -m "version {version}" && git push -q {REPO} HEAD:{branch}
            git rev-parse HEAD""").splitlines()[-1]


@pytest.fixture(scope="module")
def git(tmp_path_factory) -> GitServer:
    here = HERE / "gitserver"
    subprocess.run(["podman", "build", "-q", "-t", IMAGE, str(here)], check=True, capture_output=True)
    d = tmp_path_factory.mktemp("git")
    key = d / "id"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", PASSPHRASE, "-f", str(key)], check=True)
    (d / "authorized_keys").write_text(key.with_suffix(".pub").read_text())
    ca = make_ca(d / "tls")
    address = host_address()
    name = f"glodrik-test-git-{uuid.uuid4().hex[:6]}"
    subprocess.run(
        [
            "podman",
            "run",
            "-d",
            "--rm",
            "--name",
            name,
            *[a for p in (2222, 8080, 8443, 3128) for a in ("-p", f"{address}::{p}")],
            "-v",
            f"{d / 'authorized_keys'}:/etc/gitserver/authorized_keys:ro,Z",
            "-v",
            f"{d / 'tls'}:/etc/gitserver/tls:ro,Z",
            "-e",
            f"GIT_HTTP_USER={HTTP_USER}",
            "-e",
            f"GIT_HTTP_PASSWORD={HTTP_PASSWORD}",
            "-e",
            f"PROXY_USER={PROXY_USER}",
            "-e",
            f"PROXY_PASSWORD={PROXY_PASSWORD}",
            IMAGE,
        ],
        check=True,
        capture_output=True,
    )
    try:

        def port(p: int) -> int:
            out = subprocess.run(["podman", "port", name, f"{p}/tcp"], capture_output=True, text=True).stdout
            return int(out.strip().rsplit(":", 1)[1])

        server = GitServer(name, {p: port(p) for p in (2222, 8080, 8443, 3128)}, key, ca)
        server.sh(f"git init -q --bare -b main {REPO}")
        yield server
    finally:
        subprocess.run(["podman", "rm", "-f", "-t", "2", name], capture_output=True)


@pytest.fixture(scope="module")
def inventory(api):
    inv = api.call("POST", "/inventories", {"name": f"git-{uuid.uuid4().hex[:6]}"})
    api.call("POST", f"/inventories/{inv['id']}/hosts", {"name": "unused", "address": "192.0.2.1"})
    return inv


def sync(api, project_id: str) -> dict:
    return api.wait_finished(api.call("POST", f"/projects/{project_id}/sync", {})["id"])


def output(api, job_id: str) -> str:
    return "\n".join(e["stdout"] for e in api.call("GET", f"/jobs/{job_id}/events"))


def test_ssh_project_and_exact_commits(api, git, inventory):
    first = git.commit("1")
    cred = api.call(
        "POST",
        "/credentials",
        {
            "name": f"git-ssh-{uuid.uuid4().hex[:6]}",
            "kind": "scm",
            "ssh_private_key": git.key.read_text(),
            "ssh_key_passphrase": PASSPHRASE,
        },
    )
    project = api.call(
        "POST",
        "/projects",
        {"name": f"demo-ssh-{uuid.uuid4().hex[:6]}", "url": git.ssh_url, "credential_id": cred["id"]},
    )
    api.call(
        "POST",
        "/templates",
        {
            "name": "never-synced",
            "project_id": project["id"],
            "playbook": "version.yml",
            "limit": "all",
            "inventory_id": inventory["id"],
            "execution_environment_id": api.ee(EE),
        },
    )  # allowed before a sync

    done = sync(api, project["id"])
    assert (done["status"], done["kind"], done["project_revision"]) == ("successful", "project_sync", first), output(
        api, done["id"]
    )
    p = api.call("GET", f"/projects/{project['id']}")
    assert (p["revision"], p["sync_status"], p["playbooks"]) == (first, "successful", ["version.yml"])
    out = output(api, done["id"])
    assert PASSPHRASE not in out and "PRIVATE KEY" not in out
    # What the worker does after the playbook is part of the output, before its one recap.
    read, listed, recap = (
        out.index(x) for x in ("TASK [Read the project's", "TASK [List the playbooks' tags]", "RECAP")
    )
    assert out.index("TASK [Report the commit]") < read < listed < recap and out.count("PLAY RECAP") == 1
    assert "1 playbook" in out[read:listed] and "Tags listed for 1 of 1 playbook" in out[listed:recap]
    # The worker's clone keeps every synced commit.
    repo = api.project_cache / project["id"] / "repo"
    assert (repo / ".git" / "refs" / "glodrik" / first).exists()

    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"version-{uuid.uuid4().hex[:6]}",
            "project_id": project["id"],
            "playbook": "version.yml",
            "limit": "all",
            "inventory_id": inventory["id"],
            "execution_environment_id": api.ee(EE),
            "extra_vars": {"x": 1},
        },
    )
    job1 = api.wait_finished(api.call("POST", f"/templates/{t['id']}/launch", {})["id"])
    assert (job1["status"], job1["project_revision"]) == ("successful", first), job1
    assert "version-1" in output(api, job1["id"])

    second = git.commit("2")
    assert sync(api, project["id"])["project_revision"] == second
    same = api.wait_finished(api.call("POST", f"/jobs/{job1['id']}/relaunch", {"revision": "same"})["id"])
    latest = api.wait_finished(api.call("POST", f"/jobs/{job1['id']}/relaunch", {"revision": "latest"})["id"])
    assert (same["project_revision"], latest["project_revision"]) == (first, second)
    assert "version-1" in output(api, same["id"]) and "version-2" in output(api, latest["id"])
    assert same["extra_vars"] == {"x": 1}

    # A commit the worker doesn't have (its clone is gone) fails the job with a hint, without running anything.
    gone = api.call(
        "POST", "/projects", {"name": f"gone-{uuid.uuid4().hex[:6]}", "url": git.ssh_url, "credential_id": cred["id"]}
    )
    t2 = api.call(
        "POST",
        "/templates",
        {
            "name": f"gone-{uuid.uuid4().hex[:6]}",
            "project_id": gone["id"],
            "playbook": "version.yml",
            "limit": "all",
            "inventory_id": inventory["id"],
            "execution_environment_id": api.ee(EE),
        },
    )
    assert sync(api, gone["id"])["status"] == "successful"
    shutil.rmtree(api.project_cache / gone["id"])
    failed = api.wait_finished(api.call("POST", f"/templates/{t2['id']}/launch", {})["id"])
    assert failed["status"] == "error" and "sync the project" in failed["error"], failed


def test_http_project_with_token(api, git, inventory):
    git.commit("3")
    good = api.call(
        "POST",
        "/credentials",
        {"name": f"git-http-{uuid.uuid4().hex[:6]}", "kind": "scm", "username": HTTP_USER, "password": HTTP_PASSWORD},
    )
    bad = api.call(
        "POST",
        "/credentials",
        {
            "name": f"git-bad-{uuid.uuid4().hex[:6]}",
            "kind": "scm",
            "username": HTTP_USER,
            "password": "wrong-token-123",
        },
    )
    project = api.call(
        "POST",
        "/projects",
        {
            "name": f"demo-http-{uuid.uuid4().hex[:6]}",
            "url": git.http_url,
            "branch": "main",
            "credential_id": bad["id"],
        },
    )
    failed = sync(api, project["id"])
    assert (failed["status"], failed["error"]) == ("failed", "Authentication failed"), output(api, failed["id"])
    p = api.call("GET", f"/projects/{project['id']}")
    assert (p["revision"], p["sync_status"], p["sync_error"]) == (None, "failed", "Authentication failed")
    assert "wrong-token-123" not in output(api, failed["id"])

    api.call("PATCH", f"/projects/{project['id']}", {"credential_id": good["id"]})
    done = sync(api, project["id"])
    assert done["status"] == "successful", output(api, done["id"])
    assert HTTP_PASSWORD not in output(api, done["id"])
    # The token never lands in the clone's configuration.
    config = (api.project_cache / project["id"] / "repo" / ".git" / "config").read_text()
    assert HTTP_PASSWORD not in config and HTTP_USER + ":" not in config

    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"http-{uuid.uuid4().hex[:6]}",
            "project_id": project["id"],
            "playbook": "version.yml",
            "limit": "all",
            "inventory_id": inventory["id"],
            "execution_environment_id": api.ee(EE),
        },
    )
    job = api.wait_finished(api.call("POST", f"/templates/{t['id']}/launch", {})["id"])
    assert job["status"] == "successful" and "version-3" in output(api, job["id"])


def test_links_out_of_the_project_are_refused(api, git, inventory):
    """A symlink pointing outside the project doesn't survive extraction; the job fails instead."""
    git.commit("4", {"escape": "placeholder"})
    git.sh(
        "cd /tmp/w && rm escape && ln -s /etc/passwd escape && git add -A && git commit -q -m link "
        f"&& git push -q {REPO} HEAD:main"
    )
    cred = api.call(
        "POST",
        "/credentials",
        {"name": f"git-l-{uuid.uuid4().hex[:6]}", "kind": "scm", "username": HTTP_USER, "password": HTTP_PASSWORD},
    )
    project = api.call(
        "POST",
        "/projects",
        {"name": f"demo-link-{uuid.uuid4().hex[:6]}", "url": git.http_url, "credential_id": cred["id"]},
    )
    assert sync(api, project["id"])["status"] == "successful"
    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"link-{uuid.uuid4().hex[:6]}",
            "project_id": project["id"],
            "playbook": "version.yml",
            "limit": "all",
            "inventory_id": inventory["id"],
            "execution_environment_id": api.ee(EE),
        },
    )
    job = api.wait_finished(api.call("POST", f"/templates/{t['id']}/launch", {})["id"])
    git.commit("4", remove=("escape",))  # the next tests' commits without it, whichever runs next
    assert job["status"] == "error" and "escape" in job["error"], job


def test_update_on_launch_and_template_branch(api, git, inventory):
    """Launches sync first and run the commit fetched; a template's branch leaves the project alone."""
    main1 = git.commit("5")
    cred = api.call(
        "POST",
        "/credentials",
        {"name": f"git-u-{uuid.uuid4().hex[:6]}", "kind": "scm", "username": HTTP_USER, "password": HTTP_PASSWORD},
    )
    project = api.call(
        "POST",
        "/projects",
        {
            "name": f"demo-upd-{uuid.uuid4().hex[:6]}",
            "url": git.http_url,
            "credential_id": cred["id"],
            "update_on_launch": True,
            "allow_branch_override": True,
        },
    )
    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"upd-{uuid.uuid4().hex[:6]}",
            "project_id": project["id"],
            "playbook": "version.yml",
            "limit": "all",
            "inventory_id": inventory["id"],
            "execution_environment_id": api.ee(EE),
        },
    )
    launched = api.call("POST", f"/templates/{t['id']}/launch", {})  # never synced: syncs first
    assert launched["status"] == "waiting"
    job = api.wait_finished(launched["id"])
    assert (job["status"], job["project_revision"]) == ("successful", main1), job
    assert "version-5" in output(api, job["id"])
    assert api.call("GET", f"/projects/{project['id']}")["revision"] == main1

    main2 = git.commit("6")
    job2 = api.wait_finished(api.call("POST", f"/templates/{t['id']}/launch", {})["id"])
    assert job2["project_revision"] == main2 and "version-6" in output(api, job2["id"])

    feature1 = git.commit("f1", branch="feature/x")
    tb = api.call(
        "POST",
        "/templates",
        {
            "name": f"branch-{uuid.uuid4().hex[:6]}",
            "project_id": project["id"],
            "playbook": "version.yml",
            "limit": "all",
            "branch": "feature/x",
            "inventory_id": inventory["id"],
            "execution_environment_id": api.ee(EE),
        },
    )
    job3 = api.wait_finished(api.call("POST", f"/templates/{tb['id']}/launch", {})["id"])
    assert (job3["status"], job3["project_revision"], job3["project_branch"]) == ("successful", feature1, "feature/x")
    assert "version-f1" in output(api, job3["id"])
    assert api.call("GET", f"/jobs/{job3['sync_job_id']}")["project_branch"] == "feature/x"
    assert api.call("GET", f"/projects/{project['id']}")["revision"] == main2  # untouched by the branch

    feature2 = git.commit("f2", branch="feature/x")
    same = api.wait_finished(api.call("POST", f"/jobs/{job3['id']}/relaunch", {"revision": "same"})["id"])
    latest = api.wait_finished(api.call("POST", f"/jobs/{job3['id']}/relaunch", {"revision": "latest"})["id"])
    assert (same["project_revision"], same["sync_job_id"]) == (feature1, None)
    assert latest["project_revision"] == feature2 and "version-f2" in output(api, latest["id"])
    # The project's own branch is still where it was in the worker's clone.
    assert api.wait_finished(api.call("POST", f"/templates/{t['id']}/launch", {})["id"])["project_revision"] == main2

    # A branch that doesn't exist fails the sync, and the waiting job with it.
    api.call("PATCH", f"/templates/{tb['id']}", {"branch": "no-such-branch"})
    failed = api.wait_finished(api.call("POST", f"/templates/{tb['id']}/launch", {})["id"])
    assert failed["status"] == "error" and failed["sync_job_id"] in failed["error"], failed


PLAYBOOK2 = """\
- name: Show what the job got
  hosts: localhost
  gather_facts: false
  tasks:
    - name: Show the versions
      ansible.builtin.debug:
        msg: >-
          version-{{ lookup('file', 'VERSION') | trim }} sub-{{ lookup('file', 'sub/SUBVERSION') | trim }}
          lfs-{{ lookup('file', 'assets/app.bin') | trim }} sublfs-{{ lookup('file', 'sub/sub.bin') | trim }}
          removed-pointer-{{ lookup('file', 'assets/removed.bin') is match('version https://git-lfs') }}
"""


def lfs_pointer(content: bytes) -> tuple[str, str]:
    import hashlib

    oid = hashlib.sha256(content).hexdigest()
    return oid, f"version https://git-lfs.github.com/spec/v1\noid sha256:{oid}\nsize {len(content)}\n"


def test_https_proxy_ca_submodules_and_lfs(api, git, inventory):
    """HTTPS with a private CA through a proxy with a login, a submodule (pinned and tracked), and LFS with a
    file the server no longer has."""
    content = b"lfs-content-1\n"
    oid, pointer = lfs_pointer(content)
    _, gone_pointer = lfs_pointer(b"removed big file\n")
    sub_oid, sub_pointer = lfs_pointer(b"sub-lfs-1\n")
    git.sh(f"printf 'lfs-content-1\\n' > /srv/lfs/{oid} && printf 'sub-lfs-1\\n' > /srv/lfs/{sub_oid}")
    files = {
        "VERSION": "7",
        "version2.yml": PLAYBOOK2,
        ".gitattributes": "*.bin filter=lfs diff=lfs merge=lfs -text",
        "assets/app.bin": pointer.rstrip("\n"),
        "assets/removed.bin": gone_pointer.rstrip("\n"),
    }
    writes = "\n".join(f"mkdir -p \"$(dirname {n})\" && cat > {n} <<'EOF'\n{t}\nEOF" for n, t in files.items())
    git.sh(f"""
        git init -q --bare -b main /srv/git/sub.git && git init -q --bare -b main /srv/git/demo2.git
        cd /tmp && rm -rf s d && git init -q -b main s && cd s
        git config user.email t@example.com && git config user.name test
        echo s1 > SUBVERSION && printf '*.bin filter=lfs diff=lfs merge=lfs -text\\n' > .gitattributes
        printf '%s' '{sub_pointer.rstrip(chr(10))}' > sub.bin
        git add -A && git commit -q -m s1 && git push -q /srv/git/sub.git HEAD:main
        cd /tmp && git init -q -b main d && cd d
        git config user.email t@example.com && git config user.name test
        git -c protocol.file.allow=always submodule add -q /srv/git/sub.git sub
        git config -f .gitmodules submodule.sub.url {git.https}/sub.git
        {writes}
        git add -A && git commit -q -m v7 && git push -q /srv/git/demo2.git HEAD:main""")
    s1 = git.sh("git -C /srv/git/sub.git rev-parse main")

    cred = api.call(
        "POST",
        "/credentials",
        {"name": f"git-tls-{uuid.uuid4().hex[:6]}", "kind": "scm", "username": HTTP_USER, "password": HTTP_PASSWORD},
    )
    proxy = api.call(
        "POST",
        "/credentials",
        {
            "name": f"proxy-{uuid.uuid4().hex[:6]}",
            "kind": "proxy",
            "url": git.proxy_url,
            "username": PROXY_USER,
            "password": PROXY_PASSWORD,
        },
    )
    ca = api.call("POST", "/credentials", {"name": f"ca-{uuid.uuid4().hex[:6]}", "kind": "ca", "certificates": git.ca})
    project = api.call(
        "POST",
        "/projects",
        {
            "name": f"demo-tls-{uuid.uuid4().hex[:6]}",
            "url": f"{git.https}/demo2.git",
            "credential_id": cred["id"],
            "proxy_credential_id": proxy["id"],
            "lfs": True,
        },
    )
    # Without the CA, the server's certificate isn't trusted.
    untrusted = sync(api, project["id"])
    assert (untrusted["status"], untrusted["error"]) == ("failed", "Certificate not trusted"), untrusted
    assert api.call("GET", f"/projects/{project['id']}")["sync_error"] == "Certificate not trusted"
    api.call("PATCH", f"/projects/{project['id']}", {"ca_credential_id": ca["id"]})
    done = sync(api, project["id"])
    out = output(api, done["id"])
    assert done["status"] == "successful", out
    assert "Some LFS files couldn't be fetched" in out  # the removed file; the sync still succeeds
    assert PROXY_PASSWORD not in out and HTTP_PASSWORD not in out
    assert f"CONNECT host.containers.internal:{git.https.rsplit(':', 1)[1]}" in git.sh("cat /tmp/proxy.log")
    p = api.call("GET", f"/projects/{project['id']}")
    assert (
        p["submodules"] == [{"path": "sub", "commit": s1, "module": "modules/sub"}] and "version2.yml" in p["playbooks"]
    )

    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"tls-{uuid.uuid4().hex[:6]}",
            "project_id": project["id"],
            "playbook": "version2.yml",
            "limit": "all",
            "inventory_id": inventory["id"],
            "execution_environment_id": api.ee(EE),
        },
    )
    job1 = api.wait_finished(api.call("POST", f"/templates/{t['id']}/launch", {})["id"])
    assert job1["status"] == "successful", job1
    shown = output(api, job1["id"])
    assert "version-7 sub-s1 lfs-lfs-content-1 sublfs-sub-lfs-1 removed-pointer-True" in shown, (
        f"{shown}\nwarnings: {job1['warnings']}\nthe sync:\n{out}"
    )
    # The LFS file in the submodule came from the submodule's clone; the removed one is a warning.
    assert job1["warnings"] == ["1 LFS file isn't on the worker and stays a pointer file: assets/removed.bin"], job1
    sub_objects = api.project_cache / project["id"] / "repo" / ".git" / "modules" / "sub" / "lfs" / "objects"
    assert (sub_objects / sub_oid[:2] / sub_oid[2:4] / sub_oid).is_file()

    # A new submodule commit: pinned, the sync keeps the repository's; tracked, it follows the branch.
    git.sh("cd /tmp/s && echo s2 > SUBVERSION && git commit -q -am s2 && git push -q /srv/git/sub.git HEAD:main")
    s2 = git.sh("git -C /srv/git/sub.git rev-parse main")
    assert sync(api, project["id"])["project_submodules"][0]["commit"] == s1
    api.call("PATCH", f"/projects/{project['id']}", {"track_submodules": True})
    tracked = sync(api, project["id"])
    assert tracked["status"] == "successful" and tracked["project_submodules"][0]["commit"] == s2, output(
        api, tracked["id"]
    )
    job2 = api.wait_finished(api.call("POST", f"/templates/{t['id']}/launch", {})["id"])
    assert "sub-s2" in output(api, job2["id"])
    same = api.wait_finished(api.call("POST", f"/jobs/{job1['id']}/relaunch", {"revision": "same"})["id"])
    assert same["project_submodules"][0]["commit"] == s1 and "sub-s1" in output(api, same["id"])

    # Without LFS, the same repository syncs (the EE's git-lfs doesn't download during the checkout), and
    # jobs get pointer files.
    plain = api.call(
        "POST",
        "/projects",
        {
            "name": f"demo-nolfs-{uuid.uuid4().hex[:6]}",
            "url": f"{git.https}/demo2.git",
            "credential_id": cred["id"],
            "proxy_credential_id": proxy["id"],
            "ca_credential_id": ca["id"],
        },
    )
    assert sync(api, plain["id"])["status"] == "successful"
    t2 = api.call(
        "POST",
        "/templates",
        {
            "name": f"nolfs-{uuid.uuid4().hex[:6]}",
            "project_id": plain["id"],
            "playbook": "version2.yml",
            "limit": "all",
            "inventory_id": inventory["id"],
            "execution_environment_id": api.ee(EE),
        },
    )
    job3 = api.wait_finished(api.call("POST", f"/templates/{t2['id']}/launch", {})["id"])
    assert "lfs-version https://git-lfs" in output(api, job3["id"]), output(api, job3["id"])

    # A wrong proxy password fails the sync.
    bad = api.call(
        "POST",
        "/credentials",
        {
            "name": f"proxy-bad-{uuid.uuid4().hex[:6]}",
            "kind": "proxy",
            "url": git.proxy_url,
            "username": PROXY_USER,
            "password": "wrong",
        },
    )
    api.call("PATCH", f"/projects/{plain['id']}", {"proxy_credential_id": bad["id"]})
    refused = sync(api, plain["id"])
    assert (refused["status"], refused["error"]) == ("failed", "Proxy authentication failed"), refused


SLOW_PLAYBOOK = """\
- name: Take long
  hosts: localhost
  gather_facts: false
  tasks:
    - name: Wait
      ansible.builtin.pause:
        seconds: 300
"""


def test_timeouts(api, git, inventory):
    """A hanging sync and a long job fail at their timeout, and the project can be synced again."""
    git.commit("8", {"slow.yml": SLOW_PLAYBOOK})
    cred = api.call(
        "POST",
        "/credentials",
        {"name": f"git-t-{uuid.uuid4().hex[:6]}", "kind": "scm", "username": HTTP_USER, "password": HTTP_PASSWORD},
    )
    hanging = api.call(
        "POST",
        "/projects",
        {
            "name": f"hang-{uuid.uuid4().hex[:6]}",
            "credential_id": cred["id"],
            "url": git.http_url.replace("/demo.git", "/slow/demo.git"),
            "sync_timeout_seconds": 5,
        },
    )
    started = time.monotonic()
    done = sync(api, hanging["id"])
    assert (done["status"], done["error"]) == ("failed", "timed out after 5 s"), done
    assert time.monotonic() - started < 60
    assert api.call("GET", f"/projects/{hanging['id']}")["sync_status"] == "failed"
    api.call("PATCH", f"/projects/{hanging['id']}", {"url": git.http_url})
    assert sync(api, hanging["id"])["status"] == "successful"  # free to sync again

    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"slow-{uuid.uuid4().hex[:6]}",
            "project_id": hanging["id"],
            "playbook": "slow.yml",
            "limit": "all",
            "inventory_id": inventory["id"],
            "execution_environment_id": api.ee(EE),
            "timeout_seconds": 5,
        },
    )
    started = time.monotonic()
    job = api.wait_finished(api.call("POST", f"/templates/{t['id']}/launch", {})["id"])
    assert (job["status"], job["error"], job["timeout_seconds"]) == ("failed", "timed out after 5 s", 5), job
    assert time.monotonic() - started < 90


def wait_status(api, job_id: str, status: str, timeout: float = 120.0) -> dict:
    deadline = time.monotonic() + timeout
    while True:
        job = api.call("GET", f"/jobs/{job_id}")
        if job["status"] == status or time.monotonic() > deadline:
            return job
        time.sleep(0.5)


def test_cancel(api, git, inventory):
    """Canceling a running sync (and the job waiting for it) and a running playbook stops their containers;
    the project syncs again afterwards."""
    git.commit("9", {"slow.yml": SLOW_PLAYBOOK})
    cred = api.call(
        "POST",
        "/credentials",
        {"name": f"git-c-{uuid.uuid4().hex[:6]}", "kind": "scm", "username": HTTP_USER, "password": HTTP_PASSWORD},
    )
    project = api.call(
        "POST",
        "/projects",
        {
            "name": f"cancel-{uuid.uuid4().hex[:6]}",
            "credential_id": cred["id"],
            "url": git.http_url.replace("/demo.git", "/slow/demo.git"),
            "update_on_launch": True,
        },
    )
    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"cancel-{uuid.uuid4().hex[:6]}",
            "project_id": project["id"],
            "playbook": "slow.yml",
            "limit": "all",
            "inventory_id": inventory["id"],
            "execution_environment_id": api.ee(EE),
        },
    )
    waiting = api.call("POST", f"/templates/{t['id']}/launch", {})
    sync_id = waiting["sync_job_id"]
    assert wait_status(api, sync_id, "running")["status"] == "running"
    time.sleep(3)  # git is hanging on the server by now
    started = time.monotonic()
    api.call("POST", f"/jobs/{sync_id}/cancel", {})
    done = api.wait_finished(sync_id)
    assert (done["status"], done["canceled_by"]) == ("canceled", "admin"), done
    assert time.monotonic() - started < 30
    assert api.call("GET", f"/jobs/{waiting['id']}")["status"] == "canceled"
    assert api.call("GET", f"/projects/{project['id']}")["sync_status"] == "canceled"
    names = subprocess.run([*api.podman, "ps", "-a", "--format", "{{.Names}}"], capture_output=True, text=True).stdout
    assert sync_id not in names

    # Synced again: the cancel left nothing behind in the clone.
    api.call("PATCH", f"/projects/{project['id']}", {"url": git.http_url, "update_on_launch": False})
    assert sync(api, project["id"])["status"] == "successful"

    job = api.call("POST", f"/templates/{t['id']}/launch", {})
    assert wait_status(api, job["id"], "running")["status"] == "running"
    deadline = time.monotonic() + 60
    while "Wait" not in output(api, job["id"]) and time.monotonic() < deadline:
        time.sleep(0.5)  # the pause runs
    started = time.monotonic()
    asked = api.call("POST", f"/jobs/{job['id']}/cancel", {})
    assert asked["status"] == "running" and asked["cancel_requested_at"]
    done = api.wait_finished(job["id"])
    assert (done["status"], done["canceled_by"]) == ("canceled", "admin"), done
    assert time.monotonic() - started < 40
    names = subprocess.run([*api.podman, "ps", "-a", "--format", "{{.Names}}"], capture_output=True, text=True).stdout
    assert job["id"] not in names


def start_rsync_source(api, auth: Path) -> str:
    """The stand-in for the sync worker's SSH access (rsyncsource/: rrsync, read-only, on the stack worker's
    clones), on the port the stack worker announces as its source."""
    subprocess.run(
        ["podman", "build", "-q", "-t", RSYNC_IMAGE, str(HERE / "rsyncsource")], check=True, capture_output=True
    )
    name = f"glodrik-test-rsync-{uuid.uuid4().hex[:6]}"
    subprocess.run(
        [
            "podman",
            "run",
            "-d",
            "--rm",
            "--name",
            name,
            "--userns",
            "keep-id:uid=65532,gid=65532",
            "-p",
            f"127.0.0.1:{api.rsync_port}:2222",
            "-v",
            f"{api.project_cache}:/srv/projects:ro,z",
            "-v",
            f"{auth}:/etc/rsyncsource/authorized_keys:ro,Z",
            RSYNC_IMAGE,
        ],
        check=True,
        capture_output=True,
    )
    return name


def worker_named(api, name: str) -> dict:
    return next(w for w in api.call("GET", "/workers") if w["name"] == name)


def wait(what, check, timeout=60.0, log: Path | None = None):
    deadline = time.monotonic() + timeout
    while not (value := check()):
        assert time.monotonic() < deadline, f"{what}\n{log.read_text()[-3000:] if log else ''}"
        time.sleep(0.5)
    return value


@pytest.fixture
def second_worker(api, tmp_path):
    """A worker taking only playbooks, with its own clones, copying them over SSH with rrsync. Afterwards the
    stack's worker is enabled again and the second one forgotten."""
    key = tmp_path / "id"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
    auth = tmp_path / "authorized_keys"
    auth.write_text(
        'command="python3 /usr/share/doc/rsync/support/rrsync -ro /srv/projects",restrict '
        + key.with_suffix(".pub").read_text()
    )
    auth.chmod(0o644)
    containers = [start_rsync_source(api, auth)]
    cache, log = tmp_path / "cache", tmp_path / "second.log"
    env = {
        **api.env,
        "GLODRIK_WORKER_NAME": "second",
        "GLODRIK_WORKER_JOBS": "playbooks",
        "GLODRIK_PROJECT_CACHE": str(cache),
        "GLODRIK_PROJECT_SSH_KEY": str(key),
        "GLODRIK_PROJECT_PULL_TIMEOUT": "20",
    }
    env.pop("GLODRIK_PROJECT_SOURCE")
    with log.open("w") as out:
        proc = subprocess.Popen(
            [str(WORKER / ".venv/bin/python"), "-m", "glodrik_worker", "serve"],
            env=env,
            stdout=out,
            stderr=subprocess.STDOUT,
        )
    try:
        wait("second worker registered", lambda: "waiting for jobs" in log.read_text() and proc.poll() is None, 30, log)
        yield {"cache": cache, "log": log, "containers": containers, "auth": auth}
    finally:
        proc.terminate()
        proc.wait(30)
        for name in containers:
            subprocess.run(["podman", "rm", "-f", "-t", "1", name], capture_output=True)
        main = worker_named(api, "system-test")
        api.call("PATCH", f"/workers/{main['id']}", {"enabled": True})
        api.call("DELETE", f"/workers/{worker_named(api, 'second')['id']}")


def test_workers_copy_the_sync_workers_clone(api, git, inventory, second_worker):
    """Only the stack's worker syncs. The second worker copies the clone right after the sync and reports it;
    jobs go to it once the stack's worker is disabled. A copy failing all attempts takes it down, its job
    waits with a reason, and a resync brings it back and runs the job."""
    log = second_worker["log"]
    git.commit("9")
    cred = api.call(
        "POST",
        "/credentials",
        {"name": f"git-w-{uuid.uuid4().hex[:6]}", "kind": "scm", "username": HTTP_USER, "password": HTTP_PASSWORD},
    )
    project = api.call(
        "POST",
        "/projects",
        {"name": f"copied-{uuid.uuid4().hex[:6]}", "url": git.http_url, "credential_id": cred["id"]},
    )
    done = sync(api, project["id"])
    assert done["status"] == "successful" and done["worker"] == "system-test", done
    copied = second_worker["cache"] / project["id"]
    wait(
        "copied after the sync",
        lambda: (copied / "repo" / ".git" / "refs" / "glodrik" / done["project_revision"]).exists(),
        log=log,
    )

    def own_copy(w: dict) -> dict | None:  # it copies other tests' projects too
        return next((c for c in w["copies"] if c["project_id"] == project["id"]), None)

    second = wait(
        "copy reported",
        lambda: (c := own_copy(w := worker_named(api, "second"))) and c["status"] == "ok" and w,
        log=log,
    )
    assert (second["state"], second["online"], second["role"]) == ("online", True, "playbooks")

    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"copied-{uuid.uuid4().hex[:6]}",
            "project_id": project["id"],
            "playbook": "version.yml",
            "limit": "all",
            "inventory_id": inventory["id"],
            "execution_environment_id": api.ee(EE),
        },
    )
    main = worker_named(api, "system-test")
    api.call("PATCH", f"/workers/{main['id']}", {"enabled": False})
    job = api.wait_finished(api.call("POST", f"/templates/{t['id']}/launch", {})["id"])
    assert (job["status"], job["worker"]) == ("successful", "second"), job
    assert "version-" in output(api, job["id"])

    # The source goes away and a new sync is announced: the copy fails, the worker goes down, and the next job
    # waits with a reason (the stack's worker is disabled, the second is down).
    subprocess.run(["podman", "rm", "-f", "-t", "1", second_worker["containers"][0]], capture_output=True)
    git.commit("10")
    api.call("PATCH", f"/workers/{main['id']}", {"enabled": True})
    newer = sync(api, project["id"])
    api.call("PATCH", f"/workers/{main['id']}", {"enabled": False})
    down = wait("second worker down", lambda: (w := worker_named(api, "second"))["state"] == "down" and w, 120, log)
    assert "couldn't copy the project" in down["down_reason"] and own_copy(down)["status"] == "failed"
    waiting = api.call("POST", f"/templates/{t['id']}/launch", {})
    assert waiting["status"] == "pending" and waiting["assigned_worker"] is None
    assert "no online worker" in waiting["pending_reason"], waiting

    # Fixed (the source is back): a resync copies everything, the worker is online, the job runs on it.
    second_worker["containers"].append(start_rsync_source(api, second_worker["auth"]))
    api.call("POST", f"/workers/{down['id']}/resync", {})
    wait("second worker online", lambda: worker_named(api, "second")["state"] == "online", 90, log)
    ran = api.wait_finished(waiting["id"])
    assert (ran["status"], ran["worker"], ran["project_revision"]) == (
        "successful",
        "second",
        newer["project_revision"],
    ), ran
    topo = api.call("GET", "/topology")
    assert {w["name"] for w in topo["workers"]} >= {"system-test", "second"}
    assert topo["database"]["status"] == "ok" and topo["valkey"]["status"] == "ok" and topo["api"]


@pytest.mark.parametrize("zoned", [True, False], ids=["zone", "main-zone"])
def test_workers_get_the_commit_from_the_api(api, git, inventory, tmp_path, zoned):
    """A worker with no way to the sync worker's clones (no SSH key, no source) runs a project's jobs from the
    archive the stack's worker sent: one in a zone, and one in the main zone while the stack's worker is off."""
    name = "zoned" if zoned else "another"
    zone = api.call("POST", "/zones", {"name": f"sys-dmz-{uuid.uuid4().hex[:6]}"}) if zoned else None
    cache, log = tmp_path / "cache", tmp_path / f"{name}.log"
    env = {**api.env, "GLODRIK_WORKER_NAME": name, "GLODRIK_PROJECT_CACHE": str(cache)}
    if zone:
        env["GLODRIK_WORKER_ZONE"] = zone["name"]
    env.pop("GLODRIK_PROJECT_SOURCE")
    git.commit("11")
    cred = api.call(
        "POST",
        "/credentials",
        {"name": f"git-z-{uuid.uuid4().hex[:6]}", "kind": "scm", "username": HTTP_USER, "password": HTTP_PASSWORD},
    )
    project = api.call(
        "POST",
        "/projects",
        {"name": f"{name}-{uuid.uuid4().hex[:6]}", "url": git.http_url, "credential_id": cred["id"]},
    )
    done = sync(api, project["id"])
    assert done["status"] == "successful" and done["worker"] == "system-test", done
    syncer = worker_named(api, "system-test")
    with log.open("w") as out:
        proc = subprocess.Popen(
            [str(WORKER / ".venv/bin/python"), "-m", "glodrik_worker", "serve"],
            env=env,
            stdout=out,
            stderr=subprocess.STDOUT,
        )
    try:
        wait("worker registered", lambda: "waiting for jobs" in log.read_text() and proc.poll() is None, 30, log)
        if zone:
            api.call("PATCH", f"/inventories/{inventory['id']}", {"zone_id": zone["id"]})
        else:
            api.call("PATCH", f"/workers/{syncer['id']}", {"enabled": False})
        t = api.call(
            "POST",
            "/templates",
            {
                "name": f"{name}-{uuid.uuid4().hex[:6]}",
                "project_id": project["id"],
                "playbook": "version.yml",
                "limit": "all",
                "inventory_id": inventory["id"],
                "execution_environment_id": api.ee(EE),
            },
        )
        job = api.wait_finished(api.call("POST", f"/templates/{t['id']}/launch", {})["id"])
        assert (job["status"], job["worker"]) == ("successful", name), job
        assert "version-" in output(api, job["id"])
        assert not (cache / project["id"]).exists()  # no clone: the API's archive
    finally:
        if zone:
            api.call("PATCH", f"/inventories/{inventory['id']}", {"zone_id": None})
        else:
            api.call("PATCH", f"/workers/{syncer['id']}", {"enabled": True})
        proc.terminate()
        proc.wait(30)
        api.call("DELETE", f"/workers/{worker_named(api, name)['id']}")
        if zone:
            api.call("DELETE", f"/zones/{zone['id']}")


REQS_PLAYBOOK = """\
- name: Use installed content
  hosts: localhost
  gather_facts: false
  # Play-level roles load while the scope's --list-hosts reads the play, so they must be found there already.
  roles:
    - test.demo.show
    - myrole
"""


def publish_content(git, tmp: Path, collection_text: str) -> None:
    """Builds collection test.demo (its role prints collection_text) and the role myrole, and puts them on the
    test server as /files/test-demo-latest.tar.gz and /files/myrole.tar.gz."""
    src = tmp / "src"
    shutil.rmtree(tmp, ignore_errors=True)
    (src / "roles" / "show" / "tasks").mkdir(parents=True)
    (src / "galaxy.yml").write_text(
        "namespace: test\nname: demo\nversion: 1.0.0\nreadme: README.md\nauthors: [Glodrik tests]\n"
    )
    (src / "README.md").write_text("Test collection\n")
    (src / "roles" / "show" / "tasks" / "main.yml").write_text(
        f"- name: Show\n  ansible.builtin.debug:\n    msg: {collection_text}\n"
    )
    role = tmp / "myrole"
    (role / "tasks").mkdir(parents=True)
    (role / "meta").mkdir()
    (role / "tasks" / "main.yml").write_text("- name: Role\n  ansible.builtin.debug:\n    msg: role-ok\n")
    (role / "meta" / "main.yml").write_text(
        "galaxy_info:\n  author: tests\n  description: test\n"
        "  license: MIT\n  min_ansible_version: '2.15'\ndependencies: []\n"
    )
    (tmp / "out").mkdir()
    subprocess.run(
        [
            "podman",
            "run",
            "--rm",
            "--pull=never",
            "--userns",
            "keep-id:uid=1000,gid=1000",
            "-v",
            f"{tmp}:/w:Z",
            EE,
            "sh",
            "-ec",
            "ansible-galaxy collection build /w/src --output-path /w/out >/dev/null "
            "&& tar -C /w -czf /w/out/myrole.tar.gz myrole",
        ],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["podman", "cp", str(tmp / "out" / "test-demo-1.0.0.tar.gz"), f"{git.name}:/srv/files/test-demo-latest.tar.gz"],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["podman", "cp", str(tmp / "out" / "myrole.tar.gz"), f"{git.name}:/srv/files/myrole.tar.gz"],
        check=True,
        capture_output=True,
    )


def test_requirements_become_a_content_commit(api, git, inventory, tmp_path):
    """Collections and roles from the requirements files reach jobs; the clone's branch stays the synced
    commit; a later sync of the same commit with newer collections gives a new content commit, and launching
    again with the same commit keeps the old collections."""
    files_url = git.http_url.replace("/demo.git", "/files")
    publish_content(git, tmp_path / "content", "collection-v1")
    revision = git.commit(
        "11",
        {
            "reqs.yml": REQS_PLAYBOOK,
            "collections/requirements.yml": f"collections:\n  - name: {files_url}/test-demo-latest.tar.gz\n    type: url\n",  # noqa: E501
            "roles/requirements.yml": f"- src: {files_url}/myrole.tar.gz\n  name: myrole\n",
        },
    )
    cred = api.call(
        "POST",
        "/credentials",
        {"name": f"git-r-{uuid.uuid4().hex[:6]}", "kind": "scm", "username": HTTP_USER, "password": HTTP_PASSWORD},
    )
    project = api.call(
        "POST", "/projects", {"name": f"reqs-{uuid.uuid4().hex[:6]}", "url": git.http_url, "credential_id": cred["id"]}
    )
    first = sync(api, project["id"])
    assert first["status"] == "successful", output(api, first["id"])
    content1 = first["project_content_revision"]
    # Unchanged content is the same commit again: its archive for other workers stays the one there is.
    assert sync(api, project["id"])["project_content_revision"] == content1
    # What the sync lists: playbooks with their first play's name, the repository's role, and the installed
    # collection and role with their versions.
    listed = api.call("GET", f"/projects/{project['id']}/content")
    assert (listed["revision"], listed["content_revision"]) == (revision, content1)
    names = {pb["path"]: pb["name"] for pb in listed["playbooks"]}
    assert names["reqs.yml"] == "Use installed content" and names["version.yml"] == "Version"
    roles = {(r["name"], r["source"]): r for r in listed["roles"]}
    assert ("r", "repository") in roles and ("myrole", "requirements") in roles, listed["roles"]
    colls = {c["name"]: c for c in listed["collections"]}
    assert (colls["test.demo"]["source"], colls["test.demo"]["version"]) == ("requirements", "1.0.0"), colls
    assert first["project_revision"] == revision and content1 and content1 != revision, output(api, first["id"])
    # The clone's branch, index and working tree are untouched.
    repo = api.project_cache / project["id"] / "repo"
    head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    status = subprocess.run(["git", "-C", str(repo), "status", "--porcelain"], capture_output=True, text=True).stdout
    assert head == revision and status == "" and not (repo / ".glodrik").exists()
    assert not (api.project_cache / project["id"] / ".install").exists()

    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"reqs-{uuid.uuid4().hex[:6]}",
            "project_id": project["id"],
            "playbook": "reqs.yml",
            "limit": "all",
            "inventory_id": inventory["id"],
            "execution_environment_id": api.ee(EE),
        },
    )
    job1 = api.wait_finished(api.call("POST", f"/templates/{t['id']}/launch", {})["id"])
    out1 = output(api, job1["id"])
    assert job1["status"] == "successful" and job1["project_content_revision"] == content1, out1
    assert "collection-v1" in out1 and "role-ok" in out1

    # Same commit, a newer collection on the server.
    publish_content(git, tmp_path / "content", "collection-v2")
    second = sync(api, project["id"])
    assert second["project_revision"] == revision and second["project_content_revision"] not in (None, content1)
    latest = api.wait_finished(api.call("POST", f"/templates/{t['id']}/launch", {})["id"])
    same = api.wait_finished(api.call("POST", f"/jobs/{job1['id']}/relaunch", {"revision": "same"})["id"])
    assert "collection-v2" in output(api, latest["id"]) and "collection-v1" in output(api, same["id"])

    # Without installing requirements, the content isn't there: listing the play's hosts already fails.
    api.call("PATCH", f"/projects/{project['id']}", {"install_requirements": False})
    plain = sync(api, project["id"])
    assert plain["status"] == "successful" and plain["project_content_revision"] is None
    failed = api.wait_finished(api.call("POST", f"/templates/{t['id']}/launch", {})["id"])
    assert failed["status"] == "error" and failed["project_content_revision"] is None, failed


def run_cleanup(api) -> str:
    """One cleanup round of the test worker (serve.Cleanup), as its thread does every hour."""
    script = (
        "import logging, os, sys, valkey\n"
        "from glodrik_worker.serve import Api, Cleanup, Worker\n"
        "logging.basicConfig(level=logging.INFO, stream=sys.stdout, format='%(message)s')\n"
        "e = os.environ\n"
        "w = Worker(Api(e['GLODRIK_API_URL'], e['GLODRIK_WORKER_TOKEN']),\n"
        "           valkey.Valkey.from_url(e['GLODRIK_VALKEY_URL']), e['GLODRIK_VALKEY_PREFIX'],\n"
        "           e['GLODRIK_WORKER_NAME'], 'all')\n"
        "Cleanup(w, 3600).clean()\n"
    )
    r = subprocess.run(
        [str(WORKER / ".venv/bin/python"), "-c", script], env=api.env, capture_output=True, text=True, timeout=600
    )
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout + r.stderr


def age_jobs(api, *job_ids: str, days: int = 200) -> None:
    ids = ", ".join(f"'{i}'" for i in job_ids)
    subprocess.run(
        [
            "podman",
            "exec",
            "glodrik-dev-postgres",
            "psql",
            "-q",
            "-U",
            "glodrik",
            "-d",
            api.db,
            "-c",
            f"UPDATE jobs SET finished_at = now() - interval '{days} days' WHERE id IN ({ids})",
        ],
        check=True,
        capture_output=True,
    )


def test_cleanup_and_retention(api, git, inventory):
    """After a force push, the commit only old jobs used goes, with its LFS object; the branch's commit stays
    and runs; relaunching an old job with its removed commit fails with a hint; a deleted project's clone
    goes."""
    (old_oid, old_ptr), (new_oid, new_ptr) = lfs_pointer(b"old big file\n"), lfs_pointer(b"new big file\n")
    git.sh(f"printf 'old big file\\n' > /srv/lfs/{old_oid} && printf 'new big file\\n' > /srv/lfs/{new_oid}")
    git.sh("git init -q --bare -b main /srv/git/retain.git")

    def push(version: str, pointer: str, force: str = "") -> str:
        files = {
            "VERSION": version,
            "version.yml": PLAYBOOK,
            "big.bin": pointer.rstrip("\n"),
            ".gitattributes": "*.bin filter=lfs diff=lfs merge=lfs -text",
        }
        writes = "\n".join(f"cat > {n} <<'END'\n{c}\nEND" for n, c in files.items())
        return git.sh(f"""
            cd /tmp && rm -rf r && git init -q -b main r && cd r
            git config user.email t@example.com && git config user.name test
            {writes}
            git add -A && git commit -q -m v{version}
            git push -q {force} /srv/git/retain.git HEAD:main && git rev-parse HEAD""").splitlines()[-1]

    first = push("20", old_ptr)
    cred = api.call(
        "POST",
        "/credentials",
        {"name": f"git-ret-{uuid.uuid4().hex[:6]}", "kind": "scm", "username": HTTP_USER, "password": HTTP_PASSWORD},
    )
    project = api.call(
        "POST",
        "/projects",
        {
            "name": f"retain-{uuid.uuid4().hex[:6]}",
            "lfs": True,
            "url": git.http_url.replace("/demo.git", "/retain.git"),
            "credential_id": cred["id"],
        },
    )
    sync1 = sync(api, project["id"])
    assert sync1["status"] == "successful" and sync1["project_revision"] == first, output(api, sync1["id"])
    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"ret-{uuid.uuid4().hex[:6]}",
            "project_id": project["id"],
            "playbook": "version.yml",
            "limit": "all",
            "inventory_id": inventory["id"],
            "execution_environment_id": api.ee(EE),
        },
    )
    job1 = api.wait_finished(api.call("POST", f"/templates/{t['id']}/launch", {})["id"])
    assert "version-20" in output(api, job1["id"])

    # History rewritten: the first commit and its big file are only kept for Glodrik's jobs.
    second = push("21", new_ptr, force="--force")
    sync2 = sync(api, project["id"])
    assert sync2["project_revision"] == second, output(api, sync2["id"])
    clone = api.project_cache / project["id"] / "repo"
    objects = clone / ".git" / "lfs" / "objects"

    def has(commit: str) -> bool:
        return subprocess.run(["git", "-C", str(clone), "cat-file", "-e", commit], capture_output=True).returncode == 0

    def lfs_has(oid: str) -> bool:
        return (objects / oid[:2] / oid[2:4] / oid).is_file()

    assert has(first) and lfs_has(old_oid) and lfs_has(new_oid)
    run_cleanup(api)  # job1 and sync1 are recent: nothing goes
    assert has(first) and lfs_has(old_oid)

    age_jobs(api, sync1["id"], job1["id"])
    log = run_cleanup(api)
    assert "dropped 1 commits" in log and ", 1 LFS objects" in log, log
    assert not has(first) and not lfs_has(old_oid)
    assert has(second) and lfs_has(new_oid)
    latest = api.wait_finished(api.call("POST", f"/templates/{t['id']}/launch", {})["id"])
    assert latest["status"] == "successful" and "version-21" in output(api, latest["id"])
    gone = api.wait_finished(api.call("POST", f"/jobs/{job1['id']}/relaunch", {"revision": "same"})["id"])
    assert gone["status"] in ("failed", "error") and "retention period" in (gone.get("error") or ""), gone

    # A deleted project's clone goes.
    api.call("DELETE", f"/templates/{t['id']}")
    api.call("DELETE", f"/projects/{project['id']}")
    assert "removed the clone" in run_cleanup(api)
    assert not (api.project_cache / project["id"]).exists()


def test_sync_on_push(api, git, inventory):
    """A signed push webhook (as GitHub sends it) syncs the project to the pushed commit; other branches don't."""
    import hashlib
    import hmac
    import json
    import urllib.request

    cred = api.call(
        "POST",
        "/credentials",
        {"name": f"git-p-{uuid.uuid4().hex[:6]}", "kind": "scm", "username": HTTP_USER, "password": HTTP_PASSWORD},
    )
    project = api.call(
        "POST",
        "/projects",
        {
            "name": f"push-{uuid.uuid4().hex[:6]}",
            "url": git.http_url,
            "branch": "main",
            "credential_id": cred["id"],
            "sync_on_push": True,
        },
    )
    hook = api.call("POST", f"/projects/{project['id']}/webhook-secrets", {"name": "github"})
    hook["path"] = api.call("GET", f"/projects/{project['id']}/webhook-secrets")["path"]

    def deliver(ref: str, after: str) -> dict:
        body = json.dumps({"ref": ref, "after": after, "repository": {"default_branch": "main"}}).encode()
        sig = hmac.new(hook["secret"].encode(), body, hashlib.sha256).hexdigest()
        req = urllib.request.Request(
            f"{api.url}{hook['path']}",
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "X-GitHub-Event": "push",
                "X-Hub-Signature-256": f"sha256={sig}",
            },
        )
        with urllib.request.urlopen(req, timeout=30) as r:
            assert r.status == 202
            return json.loads(r.read())

    pushed = git.commit("12")
    assert deliver("refs/heads/other", pushed)["result"].startswith("ignored")
    started = deliver("refs/heads/main", pushed)
    assert started["result"] == "sync started", started
    done = api.wait_finished(started["job_id"])
    assert (done["status"], done["project_revision"], done["launched_by"]) == ("successful", pushed, "push (github)")
    assert api.call("GET", f"/projects/{project['id']}")["revision"] == pushed
