# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Git projects: sync specs, the sync job directory, finding playbooks."""

from __future__ import annotations

import contextlib
import json
import stat
import threading
import time

import pytest

from glodrik_worker import containers, projects
from glodrik_worker.spec import JobSpec, SpecError, SyncSpec, parse_any

PID = "11111111-2222-3333-4444-555555555555"
KEY = "-----BEGIN OPENSSH PRIVATE KEY-----\nAAAA\n-----END OPENSSH PRIVATE KEY-----"


def sync(**project):
    return {
        "version": 1,
        "kind": "project_sync",
        "job_id": "j1",
        "project": {"id": PID, "url": "https://git.example.com/infra.git", "branch": "main", **project},
    }


def test_parse_sync():
    s = parse_any(sync(credential={"kind": "scm", "username": "bot", "password": "t0ken"}))
    assert isinstance(s, SyncSpec) and s.branch == "main" and s.secrets() == ["t0ken"]
    assert parse_any(sync(branch=None, url="git@github.com:acme/infra.git")).credential is None


@pytest.mark.parametrize("url", ["-uupload-pack=x", "ext::sh -c x", "file:///etc", "/srv/repo", "https://a b"])
def test_bad_urls_rejected(url):
    with pytest.raises(SpecError):
        parse_any(sync(url=url))


def test_bad_sync_specs_rejected():
    for bad in (
        sync(branch="-x"),
        sync(id="../x"),
        sync(credential={"kind": "ssh", "username": "u"}),
        sync(credential={"kind": "scm", "ssh_private_key": "nope"}),
    ):
        with pytest.raises(SpecError):
            parse_any(bad)


def test_git_job_spec():
    data = {
        "version": 1,
        "job_id": "j2",
        "ee_image": "ee",
        "playbook": "site.yml",
        "project_id": PID,
        "project_revision": "a" * 40,
    }
    spec = parse_any(data)
    assert isinstance(spec, JobSpec) and spec.project_dir is None and spec.project_revision == "a" * 40
    for bad in ({"project_revision": "HEAD"}, {"project_revision": None}, {"project_id": "x"}):
        with pytest.raises(SpecError):
            parse_any({**data, **bad})


def test_render_sync(tmp_path):
    spec = parse_any(
        sync(credential={"kind": "scm", "username": "bot", "ssh_private_key": KEY, "ssh_key_passphrase": "pp"})
    )
    d = tmp_path / "ee"
    projects.render_sync(spec, d)
    extra = json.loads((d / "env" / "extravars").read_text())
    assert extra == {
        "glodrik_url": spec.url,
        "glodrik_branch": "main",
        "glodrik_key_file": "/runner/secrets/key",
        "glodrik_key_passphrase": True,
        "glodrik_track_submodules": False,
        "glodrik_lfs": False,
        "glodrik_ca": False,
        "glodrik_install_requirements": False,
    }
    env = json.loads((d / "env" / "envvars").read_text())
    assert env["GIT_LFS_SKIP_SMUDGE"] == "1" and "GIT_CONFIG_COUNT" not in env
    assert (d / "secrets" / "key").read_text().endswith("KEY-----\n")
    assert (d / "secrets" / "passphrase").read_text() == "pp"
    for f in (d / "secrets").iterdir():
        assert stat.S_IMODE(f.stat().st_mode) == 0o600
    assert not (d / "secrets" / "password").exists()
    # Secrets only in the secrets directory, never in the playbook or variables.
    for f in (d / "project" / projects.SYNC_PLAYBOOK, d / "env" / "extravars"):
        assert "pp" not in f.read_text().replace("app", "") and "PRIVATE" not in f.read_text()


def test_find_playbooks(tmp_path):
    files = {
        "site.yml": "- hosts: all\n  tasks: []\n",
        "imports.yaml": "- import_playbook: site.yml\n",
        "deploy/app.yml": "- name: x\n  hosts: web\n",
        "vars.yml": "a: 1\n",
        "tasklist.yml": "- name: t\n  debug: {}\n",
        "roles/r/tasks/main.yml": "- hosts: all\n",
        "group_vars/all.yml": "- hosts: all\n",
        ".github/ci.yml": "- hosts: all\n",
        "broken.yml": "- hosts: [\n",
        "empty.yml": "",
        "README.md": "- hosts: all\n",
    }
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)
    (tmp_path / "link.yml").symlink_to(tmp_path / "site.yml")
    assert projects.find_playbooks(tmp_path) == ["imports.yaml", "site.yml", "deploy/app.yml"]


def test_syncs_lock_the_project(tmp_path, monkeypatch):
    """A sync excludes other syncs and extractions of the same project; extractions share."""
    import fcntl
    import os

    from glodrik_worker import projects

    monkeypatch.setenv("GLODRIK_PROJECT_CACHE", str(tmp_path))
    pid = "0" * 8 + "-0000-0000-0000-" + "0" * 12

    def try_lock(kind: int) -> bool:
        fd = os.open(tmp_path / f"{pid}.lock", os.O_RDWR)
        try:
            fcntl.flock(fd, kind | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            return False
        finally:
            os.close(fd)

    with projects.locked(pid):
        assert not try_lock(fcntl.LOCK_SH)
    with projects.locked(pid, shared=True):
        assert try_lock(fcntl.LOCK_SH) and not try_lock(fcntl.LOCK_EX)
    assert try_lock(fcntl.LOCK_EX)


CA = "-----BEGIN CERTIFICATE-----\nAAAA\n-----END CERTIFICATE-----\n"


def test_glodriks_certificate_for_the_library(tmp_path, monkeypatch):
    """With Galaxy servers (the Library among them), the sync also trusts Glodrik's own certificate, besides the
    project's CAs; without servers, or without a certificate, nothing changes."""
    own = "-----BEGIN CERTIFICATE-----\nGLODRIK\n-----END CERTIFICATE-----"
    (tmp_path / "trusted.pem").write_text(own)
    monkeypatch.setenv("GLODRIK_TRUSTED_CA", str(tmp_path / "trusted.pem"))
    library = [{"url": "https://glodrik.example.com/api/library/Default/", "token": "gldjob_x"}]
    d = tmp_path / "both"
    projects.render_sync(parse_any(sync(ca_certificates=CA, galaxy=library)), d)
    assert (d / "files" / "project-ca.pem").read_text() == CA + own + "\n"
    d = tmp_path / "own"
    projects.render_sync(parse_any(sync(galaxy=library)), d)
    assert (d / "files" / "project-ca.pem").read_text() == own + "\n"
    env = json.loads((d / "env" / "envvars").read_text())
    assert env["SSL_CERT_FILE"] == "/runner/files/ca-bundle.pem"
    assert json.loads((d / "env" / "extravars").read_text())["glodrik_ca"] is True
    d = tmp_path / "none"
    projects.render_sync(parse_any(sync()), d)
    assert not (d / "files" / "project-ca.pem").exists()
    monkeypatch.setenv("GLODRIK_TRUSTED_CA", str(tmp_path / "missing.pem"))
    d = tmp_path / "missing"
    projects.render_sync(parse_any(sync(galaxy=library)), d)
    assert not (d / "files" / "project-ca.pem").exists()


def test_skip_tls_verify(tmp_path):
    """The project's choice: git (and git-lfs, through it) doesn't check the server's certificate."""
    spec = parse_any(sync(skip_tls_verify=True))
    d = tmp_path / "ee"
    projects.render_sync(spec, d)
    env = json.loads((d / "env" / "envvars").read_text())
    assert (env["GIT_CONFIG_KEY_0"], env["GIT_CONFIG_VALUE_0"]) == ("http.sslVerify", "false")
    plain = tmp_path / "plain"
    projects.render_sync(parse_any(sync()), plain)
    assert "http.sslVerify" not in (plain / "env" / "envvars").read_text()


def test_proxy_direct(tmp_path):
    """Connecting directly: podman doesn't pass the worker's proxy in, and an image's proxy is emptied."""
    spec = parse_any(sync(proxy_direct=True))
    assert "--http-proxy=false" in containers.run_args(projects.sync_command(spec, tmp_path, tmp_path, 1000))
    d = tmp_path / "ee"
    projects.render_sync(spec, d)
    env = json.loads((d / "env" / "envvars").read_text())
    assert env["https_proxy"] == env["HTTPS_PROXY"] == env["http_proxy"] == ""
    # The worker's settings (the default): as the host passes them.
    plain = parse_any(sync())
    assert "--http-proxy=false" not in containers.run_args(projects.sync_command(plain, tmp_path, tmp_path, 1000))
    # A proxy credential wins: then it's the proxy.
    both = parse_any(sync(proxy_direct=True, proxy={"url": "http://proxy.corp:3128"}))
    assert not both.proxy_direct


def test_proxy_and_cas(tmp_path):
    spec = parse_any(
        sync(
            proxy={"url": "http://proxy.corp:3128", "username": "CORP\\svc", "password": "p@ss w"},
            ca_certificates=CA,
            lfs=True,
            track_submodules=True,
        )
    )
    assert spec.secrets() == ["p@ss w"]
    d = tmp_path / "ee"
    projects.render_sync(spec, d)
    env = json.loads((d / "env" / "envvars").read_text())
    assert env["GIT_CONFIG_COUNT"] == "2"
    assert (env["GIT_CONFIG_KEY_0"], env["GIT_CONFIG_VALUE_0"]) == (
        "http.proxy",
        "http://CORP%5Csvc:p%40ss%20w@proxy.corp:3128",
    )
    assert (env["GIT_CONFIG_KEY_1"], env["GIT_CONFIG_VALUE_1"]) == ("http.sslCAInfo", "/runner/files/ca-bundle.pem")
    assert (d / "files" / "project-ca.pem").read_text() == CA
    extra = json.loads((d / "env" / "extravars").read_text())
    assert extra["glodrik_ca"] and extra["glodrik_lfs"] and extra["glodrik_track_submodules"]
    for bad in (
        {"proxy": {"url": "http://u:p@proxy:3128"}},
        {"proxy": {"url": "socks5://p:1"}},
        {"proxy": {"url": "http://p:3128", "username": "u"}},
        {"ca_certificates": "nope"},
        {"lfs": "yes"},
    ):
        with pytest.raises(SpecError):
            parse_any(sync(**bad))


def test_submodule_report():
    c1, c2 = "a" * 40, "b" * 40
    lines = [
        f"{c1} /cache/repo/.git/modules/roles/common roles/common",
        f"{c2} /cache/repo/.git/modules/roles/common/modules/lib roles/common/lib dir",
    ]
    subs = projects.parse_submodule_report(lines)
    assert [(s.path, s.commit, s.module) for s in subs] == [
        ("roles/common", c1, "modules/roles/common"),
        ("roles/common/lib dir", c2, "modules/roles/common/modules/lib"),
    ]
    assert projects.parse_submodule_report([]) == []
    for bad in (
        [f"{c1} /etc/x roles/x"],
        [f"{c1} /cache/repo/.git/modules/x ../x"],
        ["HEAD /cache/repo/.git/modules/x x"],
        [f"{c1} /cache/repo/.git/modules/../../x x"],
        None,
    ):
        assert projects.parse_submodule_report(bad) is None


def test_job_spec_submodules():
    data = {
        "version": 1,
        "job_id": "j2",
        "ee_image": "ee",
        "playbook": "site.yml",
        "project_id": PID,
        "project_revision": "a" * 40,
        "project_lfs": True,
        "project_submodules": [{"path": "roles/common", "commit": "b" * 40, "module": "modules/roles/common"}],
    }
    spec = parse_any(data)
    assert spec.project_lfs and spec.project_submodules[0].path == "roles/common"
    for sm in (
        {"path": "../x", "commit": "b" * 40, "module": "modules/x"},
        {"path": "x", "commit": "b" * 40, "module": "../../etc"},
        {"path": "x", "commit": "HEAD", "module": "modules/x"},
    ):
        with pytest.raises(SpecError):
            parse_any({**data, "project_submodules": [sm]})


def test_fill_lfs(tmp_path):
    import hashlib

    objects, dest = tmp_path / "objects", tmp_path / "dest"
    content = b"big binary\0" * 100
    oid = hashlib.sha256(content).hexdigest()
    (objects / oid[:2] / oid[2:4]).mkdir(parents=True)
    (objects / oid[:2] / oid[2:4] / oid).write_bytes(content)

    def pointer(o: str, size: int) -> str:
        return f"version https://git-lfs.github.com/spec/v1\noid sha256:{o}\nsize {size}\n"

    gone = "c" * 64
    (dest / "files").mkdir(parents=True)
    (dest / "files" / "app.bin").write_text(pointer(oid, len(content)))
    (dest / "files" / "removed.bin").write_text(pointer(gone, 5))
    (dest / "files" / "wrong-size.bin").write_text(pointer(oid, 3))
    (dest / "notes.txt").write_text("version https://git-lfs.github.com/spec/v1 is mentioned here\n")
    (dest / "link.bin").symlink_to("files/app.bin")
    assert sorted(projects.fill_lfs(dest, objects)) == ["files/removed.bin", "files/wrong-size.bin"]
    assert (dest / "files" / "app.bin").read_bytes() == content
    assert (dest / "files" / "removed.bin").read_text() == pointer(gone, 5)
    assert (dest / "notes.txt").read_text().startswith("version")
    assert not list(dest.rglob(".*glodrik-lfs"))
    # A corrupt object isn't used.
    (dest / "files" / "app.bin").write_text(pointer(oid, len(content)))
    (objects / oid[:2] / oid[2:4] / oid).write_bytes(b"x" * len(content))
    assert len(projects.fill_lfs(dest, objects)) == 3 and (dest / "files" / "app.bin").read_text().startswith("version")
    # A submodule's directory is skipped: its files come from its own clone's objects.
    (dest / "sub").mkdir()
    (dest / "sub" / "big.bin").write_text(pointer(gone, 5))
    assert "sub/big.bin" not in projects.fill_lfs(dest, objects, skip=[dest / "sub"])
    assert "sub/big.bin" in projects.fill_lfs(dest, objects)


def test_lfs_warning():
    from glodrik_worker.runner import lfs_warning

    assert lfs_warning(["a.bin"]) == "1 LFS file isn't on the worker and stays a pointer file: a.bin"
    many = lfs_warning([f"f{i}.bin" for i in range(12)])
    assert many.startswith("12 LFS files aren't on the worker and stay pointer files: f0.bin, ")
    assert many.endswith("f9.bin and 2 more")


def test_rsync_command(monkeypatch, tmp_path):
    monkeypatch.setenv("GLODRIK_PROJECT_SSH_KEY", "/keys/id")
    dest = tmp_path / PID
    cmd = projects.rsync_command(PID, "ssh://glodrik@infra01:2222/", dest)
    assert cmd[:4] == ["rsync", "-a", "--delete", "--timeout=60"]
    assert cmd[-2:] == [f"glodrik@infra01:/{PID}/", f"{dest}/"]
    assert "-p 2222" in cmd[5] and "-i /keys/id" in cmd[5] and "StrictHostKeyChecking=no" in cmd[5]
    assert projects.rsync_command(PID, "ssh://infra01/srv/projects", dest)[-2] == f"infra01:/srv/projects/{PID}/"
    assert projects.rsync_command(PID, "/srv/projects/", dest)[-2:] == [f"/srv/projects/{PID}/", f"{dest}/"]
    with pytest.raises(projects.ProjectError):
        projects.rsync_command("../x", "/srv", dest)


def test_pull_copies_and_mirrors(monkeypatch, tmp_path):
    source, cache = tmp_path / "source", tmp_path / "cache"
    (source / PID / "repo" / ".git").mkdir(parents=True)
    (source / PID / "repo" / ".git" / "HEAD").write_text("ref: refs/heads/main\n")
    monkeypatch.setenv("GLODRIK_PROJECT_CACHE", str(cache))
    (cache / PID / "repo").mkdir(parents=True)
    (cache / PID / "repo" / "stale").write_text("x")
    projects.pull(PID, str(source))
    assert (cache / PID / "repo" / ".git" / "HEAD").read_text() == "ref: refs/heads/main\n"
    assert not (cache / PID / "repo" / "stale").exists()  # a mirror of the sync worker's clone
    with pytest.raises(projects.ProjectError, match="couldn't copy"):  # nothing listens there
        projects.pull(PID, "ssh://glodrik@127.0.0.1:1/", attempts=1)


def test_timeout_and_source_specs():
    data = {
        "version": 1,
        "job_id": "j2",
        "ee_image": "ee",
        "playbook": "site.yml",
        "project_id": PID,
        "project_revision": "a" * 40,
        "timeout": 36000,
        "project_source": "ssh://glodrik@infra01:2222/",
    }
    spec = parse_any(data)
    assert spec.timeout == 36000 and spec.project_source == "ssh://glodrik@infra01:2222/"
    assert parse_any(sync(credential=None) | {"timeout": 300}).timeout == 300
    for bad in (
        {"timeout": -1},
        {"timeout": "5"},
        {"timeout": True},
        {"project_source": "rsync://x/y"},
        {"project_source": "relative"},
        {"project_source": "/srv/../etc"},
        {"project_source": "ssh://h/a b"},
    ):
        with pytest.raises(SpecError):
            parse_any({**data, **bad})


def test_worker_queue_and_roles():
    from glodrik_worker.serve import Worker

    for role in ("all", "syncs", "playbooks"):
        assert Worker(None, None, "p", "infra01", role).queue == "p:worker:infra01"  # the API assigns its jobs
    with pytest.raises(ValueError):
        Worker(None, None, "p", "w", "everything")


class FakeApi:
    def __init__(self, answer):
        self.answer, self.beats, self.copies = answer, [], []

    def heartbeat(self, name, **fields):
        self.beats.append((name, fields))
        return self.answer

    def projects(self, name):
        return [{"project_id": PID, "source": "ssh://glodrik@127.0.0.1:1/"}]  # unreachable

    def copy(self, name, project_id, status, source, started_at, error=None):
        self.copies.append((project_id, status, error))


def test_heartbeat_resync_and_self_heal(monkeypatch):
    from glodrik_worker.serve import Copier, Heartbeat, Worker

    api = FakeApi({"state": "online", "resync": True, "self_heal": False, "self_heal_minutes": 5})
    worker = Worker(api, None, "p", "w2", "playbooks")
    copier = Copier(worker, None, "p")
    hb = Heartbeat(worker, copier)
    hb.beat()
    assert api.beats[0][1]["role"] == "playbooks" and copier.all_requested.is_set()
    copier.all_requested.clear()
    # Down with self-healing: a full copy once the interval has passed.
    api.answer = {"state": "down", "resync": False, "self_heal": True, "self_heal_minutes": 5}
    hb.beat()
    assert not copier.all_requested.is_set()
    hb.last_heal -= 301
    hb.beat()
    assert copier.all_requested.is_set()


def test_heartbeat_sends_the_zone_when_set():
    """GLODRIK_WORKER_ZONE; unset, no zone field at all, so an API from before zones takes the heartbeat."""
    from glodrik_worker.serve import Heartbeat, Worker

    api = FakeApi({"state": "online"})
    Heartbeat(Worker(api, None, "p", "w2", "playbooks", {"GLODRIK_WORKER_ZONE": " dmz "}), None).beat()
    Heartbeat(Worker(api, None, "p", "w3", "playbooks", {"GLODRIK_WORKER_ZONE": ""}), None).beat()
    assert api.beats[0][1]["zone"] == "dmz" and "zone" not in api.beats[1][1]


def test_heartbeat_names_another_api_version(caplog):
    """During a rolling update the API may run another version: the worker says so once, and warns when the API
    finds it too old to get jobs."""
    import logging

    from glodrik_worker.serve import Heartbeat, Worker, version

    caplog.set_level(logging.INFO, logger="glodrik")
    api = FakeApi({"state": "online", "version": version()})
    hb = Heartbeat(Worker(api, None, "p", "w2", "playbooks"), None)
    hb.beat()
    assert "Glodrik is" not in caplog.text
    api.answer = {"state": "online", "version": "9.9.9", "compatible": True}
    hb.beat()
    hb.beat()
    assert caplog.text.count("Glodrik is 9.9.9, this worker") == 1
    assert "gets no jobs" not in caplog.text
    api.answer = {"state": "online", "version": "9.10.0", "compatible": False}
    hb.beat()
    assert "Glodrik is 9.10.0, this worker" in caplog.text and "too old, it gets no jobs" in caplog.text


def test_copier_reports(monkeypatch, tmp_path):
    from glodrik_worker.serve import Copier, Worker

    monkeypatch.setenv("GLODRIK_PROJECT_CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr(projects, "PULL_ATTEMPTS", 1)
    monkeypatch.setattr(projects.time, "sleep", lambda s: None)
    api = FakeApi({})
    copier = Copier(Worker(api, None, "p", "w2", "playbooks"), None, "p")
    copier.copy_all()  # the source can't be reached: failed (the worker goes down in the API)
    assert [c[1] for c in api.copies] == ["copying", "failed"] and "couldn't copy" in api.copies[1][2]
    api.copies.clear()
    (tmp_path / "src").mkdir()
    assert not copier.copy(PID, str(tmp_path / "src"))  # reachable, without the project: missing
    assert [c[1] for c in api.copies] == ["copying", "missing"]
    (tmp_path / "src" / PID).mkdir(parents=True)
    api.copies.clear()
    assert copier.copy(PID, str(tmp_path / "src"))
    assert [c[1] for c in api.copies] == ["copying", "ok"]


def test_pull_source_missing(monkeypatch, tmp_path):
    monkeypatch.setenv("GLODRIK_PROJECT_CACHE", str(tmp_path / "cache"))
    (tmp_path / "source").mkdir()
    with pytest.raises(projects.SourceMissing, match="sync the project"):
        projects.pull(PID, str(tmp_path / "source"), attempts=1)


def test_galaxy_servers_in_the_sync_environment(tmp_path):
    spec = parse_any(
        sync(
            install_requirements=True,
            galaxy=[
                {"url": "https://hub.corp/api/galaxy/", "auth_url": "https://sso.corp/token", "token": "hub-t0ken"},
                {"url": "https://galaxy.ansible.com/"},
            ],
            proxy={"url": "http://proxy:3128"},
            ca_certificates=CA,
        )
    )
    assert "hub-t0ken" in spec.secrets()
    d = tmp_path / "ee"
    projects.render_sync(spec, d)
    env = json.loads((d / "env" / "envvars").read_text())
    assert env["ANSIBLE_GALAXY_SERVER_LIST"] == "glodrik0,glodrik1"
    assert (
        env["ANSIBLE_GALAXY_SERVER_GLODRIK0_URL"],
        env["ANSIBLE_GALAXY_SERVER_GLODRIK0_TOKEN"],
        env["ANSIBLE_GALAXY_SERVER_GLODRIK0_AUTH_URL"],
    ) == ("https://hub.corp/api/galaxy/", "hub-t0ken", "https://sso.corp/token")
    assert "ANSIBLE_GALAXY_SERVER_GLODRIK1_TOKEN" not in env
    assert env["https_proxy"] == "http://proxy:3128" and env["SSL_CERT_FILE"] == "/runner/files/ca-bundle.pem"
    assert json.loads((d / "env" / "extravars").read_text())["glodrik_install_requirements"] is True
    for bad in ({"galaxy": [{"url": "ftp://x"}]}, {"galaxy": "x"}, {"galaxy": [{"auth_url": "https://x"}]}):
        with pytest.raises(SpecError):
            parse_any(sync(**bad))


def test_content_commit_and_paths(tmp_path):
    from glodrik_worker.jobdir import content_paths

    data = {
        "version": 1,
        "job_id": "j2",
        "ee_image": "ee",
        "playbook": "site.yml",
        "project_id": PID,
        "project_revision": "a" * 40,
        "project_content_revision": "b" * 40,
    }
    assert parse_any(data).project_content_revision == "b" * 40
    with pytest.raises(SpecError):
        parse_any({**data, "project_content_revision": "main"})
    assert content_paths(tmp_path) == {}
    (tmp_path / ".glodrik" / "collections").mkdir(parents=True)
    (tmp_path / ".glodrik" / "roles").mkdir()
    env = content_paths(tmp_path)
    assert env["ANSIBLE_COLLECTIONS_PATH"].startswith("/runner/project/.glodrik/collections:")
    assert env["ANSIBLE_ROLES_PATH"].startswith("/runner/project/.glodrik/roles:")
    assert "/usr/share/ansible/collections" in env["ANSIBLE_COLLECTIONS_PATH"]  # the EE's own still count
    # A test run's directories come first, with or without installed ones.
    env = content_paths(tmp_path, ["tests/roles", "."])
    assert env["ANSIBLE_ROLES_PATH"].startswith("/runner/project/tests/roles:/runner/project:/runner/project/.glodrik/")
    assert env["ANSIBLE_COLLECTIONS_PATH"].startswith("/runner/project/.glodrik/collections:")
    only = content_paths(tmp_path / "none", collections=["vendor"])
    assert list(only) == ["ANSIBLE_COLLECTIONS_PATH"]
    assert only["ANSIBLE_COLLECTIONS_PATH"].startswith("/runner/project/vendor:~/.ansible/collections:")


def _git(cwd, *args, **kw) -> str:
    import subprocess

    env = {
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@x",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@x",
        "HOME": str(cwd),
        "PATH": "/usr/bin:/bin",
    }
    return subprocess.run(
        ["git", *args], cwd=cwd, env=env, check=True, capture_output=True, text=True, **kw
    ).stdout.strip()


def _local_ee(monkeypatch, cache_dir, lfs_out=""):
    """Runs the management EE's commands on this machine, with /cache being the project's directory."""

    def fake(cache, ee_uid, argv):
        if "lfs" in argv:
            return containers.Container("local", ("printf", "%s", lfs_out))
        return containers.Container("local", tuple(str(cache) if a == projects.CACHE_MOUNT else a for a in argv))

    @contextlib.contextmanager
    def here(c, secrets=None):
        yield list(c.command)

    monkeypatch.setattr(projects, "ee_command", fake)
    monkeypatch.setattr(projects.containers, "session", here)


def test_prune_drops_old_refs_and_gcs(monkeypatch, tmp_path):
    monkeypatch.setenv("GLODRIK_PROJECT_CACHE", str(tmp_path))
    _local_ee(monkeypatch, tmp_path)
    repo = tmp_path / PID / "repo"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")
    (repo / "site.yml").write_text("- hosts: all\n")
    _git(repo, "add", "site.yml")
    _git(repo, "commit", "-qm", "one")
    tip = _git(repo, "rev-parse", "HEAD")
    tree = _git(repo, "rev-parse", "HEAD^{tree}")
    # Content commits: referenced by nothing but their refs/glodrik ref.
    content, old, fresh = (_git(repo, "commit-tree", tree, "-p", tip, "-m", m) for m in ("content", "old", "fresh"))
    for c in (tip, content, old):
        _git(repo, "update-ref", f"refs/glodrik/{c}", c)
    _git(repo, "pack-refs", "--all")  # packed refs, as git gc leaves them
    _git(repo, "update-ref", f"refs/glodrik/{fresh}", fresh)
    sub = repo / ".git" / "modules" / "lib"
    _git(tmp_path, "init", "-q", "--bare", str(sub))
    empty = _git(sub, "hash-object", "-t", "tree", "-w", "/dev/null")
    sub_old = _git(sub, "commit-tree", empty, "-m", "sub")
    _git(sub, "update-ref", f"refs/glodrik/{sub_old}", sub_old)

    assert projects.git_dirs(tmp_path / PID) == [repo / ".git", sub]
    assert projects.glodrik_refs(repo / ".git") == {tip, content, old, fresh}
    # A sync not reported yet: nothing happens.
    assert projects.prune(PID, lambda: None, ee_uid=1000).refs == 0
    assert projects.glodrik_refs(repo / ".git") == {tip, content, old, fresh}
    done = projects.prune(PID, lambda: {tip, content, fresh}, ee_uid=1000)
    assert (done.refs, done.lfs) == (2, 0)  # old and the submodule's
    assert projects.glodrik_refs(repo / ".git") == {tip, content, fresh}
    assert projects.glodrik_refs(sub) == set()
    import subprocess

    gone = subprocess.run(["git", "-C", str(repo), "cat-file", "-e", old]).returncode
    assert gone != 0  # git gc removed it
    assert _git(repo, "cat-file", "-t", content) == "commit"
    assert projects.prune(PID, lambda: {tip, content, fresh}, ee_uid=1000).refs == 0  # nothing to do: no gc


def test_prune_lfs_objects(monkeypatch, tmp_path):
    monkeypatch.setenv("GLODRIK_PROJECT_CACHE", str(tmp_path))
    repo = tmp_path / PID / "repo"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")
    tree = _git(repo, "hash-object", "-t", "tree", "-w", "/dev/null")
    old = _git(repo, "commit-tree", tree, "-m", "old")
    _git(repo, "update-ref", f"refs/glodrik/{old}", old)
    _git(repo, "pack-refs", "--all")
    used, unused = "a" * 64, "b" * 64
    objects = repo / ".git" / "lfs" / "objects"
    for oid in (used, unused):
        (objects / oid[:2] / oid[2:4]).mkdir(parents=True, exist_ok=True)
        (objects / oid[:2] / oid[2:4] / oid).write_bytes(b"x")
    _local_ee(monkeypatch, tmp_path, lfs_out=f"{used} * big.bin\n")
    done = projects.prune(PID, set, ee_uid=1000)
    assert (done.refs, done.lfs, done.lfs_error) == (1, 1, None)
    assert [p.name for p in objects.glob("??/??/*")] == [used]


def test_cleanup_removes_deleted_projects_and_prunes(monkeypatch, tmp_path):
    from glodrik_worker.serve import Cleanup, Worker

    monkeypatch.setenv("GLODRIK_PROJECT_CACHE", str(tmp_path))
    gone = "99999999-2222-3333-4444-555555555555"
    for pid in (PID, gone):
        (tmp_path / pid / "repo").mkdir(parents=True)
        (tmp_path / f"{pid}.lock").touch()
    (tmp_path / "not-a-project").mkdir()

    class Api:
        syncing = False

        def retention(self, name, project_id=None):
            return {
                "prune": True,
                "retention_days": 90,
                "projects": [{"project_id": PID, "keep": ["c" * 40], "syncing": self.syncing}],
            }

    class V:
        added = []

        def xadd(self, stream, fields, **kw):
            self.added.append((stream, fields))

    pruned = []
    monkeypatch.setattr(projects, "prune", lambda pid, ask, uid: pruned.append((pid, ask())) or projects.Pruned(refs=3))
    monkeypatch.setenv("GLODRIK_PROJECT_SOURCE", "ssh://glodrik@infra01/")
    api = Api()
    Cleanup(Worker(api, V(), "p", "infra01", "all"), 3600).clean()
    assert sorted(p.name for p in tmp_path.iterdir()) == [PID, f"{PID}.lock", "not-a-project"]
    assert pruned == [(PID, {"c" * 40})]
    assert V.added == [("p:synced", {"project_id": PID, "source": "ssh://glodrik@infra01/", "revision": ""})]
    # A sync the API doesn't know the result of yet: the project is left alone.
    api.syncing, pruned[:] = True, []
    Cleanup(Worker(api, V(), "p", "infra01", "all"), 3600).clean()
    assert pruned == [(PID, None)]
    # A copying worker only removes clones; it mirrors the sync worker's.
    pruned.clear()
    Cleanup(Worker(api, V(), "p", "copier", "playbooks"), 3600).clean()
    assert pruned == []


def test_stopper_cancel_and_timeout(monkeypatch, tmp_path):
    """Jobs and syncs stop their container on a cancel (asked at most once a second) or past their timeout,
    and again while it hasn't stopped."""
    import time

    from glodrik_worker import runner

    calls = tmp_path / "calls"
    fake = tmp_path / "podman"
    fake.write_text(f'#!/bin/sh\necho "$@" >> {calls}\n')
    fake.chmod(0o755)
    monkeypatch.setenv("GLODRIK_PODMAN", str(fake))
    asked = []

    def canceled():
        asked.append(1)
        return len(asked) >= 2

    s = runner.Stopper("glodrik-job-x-ee", None, canceled)
    s.check()
    s.check()  # within a second: not asked again
    assert (s.reason, len(asked)) == (None, 1) and not calls.exists()
    s.last_check -= 2
    s.check()
    assert s.reason == "canceled" and calls.read_text() == "stop -t 10 glodrik-job-x-ee\n"
    assert s.status("successful", 0) == ("canceled", 1) and s.error(None) is None
    s.check()  # not again right away
    s.last_stop -= 20
    s.check()
    assert calls.read_text().count("stop") == 2

    late = runner.Stopper("glodrik-job-y-sync", 5, None, grace=5, started=time.monotonic() - 6)
    late.check()
    assert late.reason == "timeout" and late.status("successful", 0) == ("failed", 1)
    assert late.error(5) == "timed out after 5 s"

    def broken():
        raise ConnectionError("valkey away")

    assert runner.Stopper("c", None, broken).asked() is False


@pytest.mark.parametrize(
    "text, reason",
    [
        (
            "git@host: Permission denied (publickey).\nfatal: Could not read from remote repository.",
            "Authentication failed (publickey)",
        ),
        ("fatal: Authentication failed for 'https://git.example.com/x.git/'", "Authentication failed"),
        (
            "fatal: could not read Username for 'https://git.example.com': terminal prompts disabled",
            "Authentication failed",
        ),
        ("CONNECT tunnel failed, response 407", "Proxy authentication failed"),
        ("SSL certificate problem: unable to get local issuer certificate", "Certificate not trusted"),
        ("fatal: unable to access '...': Could not resolve host: git.example.com", "Host not found"),
        ("ssh: connect to host git port 22: Connection refused", "Connection failed"),
        ("remote: Repository not found.", "Repository not found"),
        ("fatal: couldn't find remote ref feature", "Branch not found"),
        (
            "Git LFS is on for this project, but the management EE (GLODRIK_MANAGEMENT_EE) has no git-lfs.",
            "The management EE has no git-lfs",
        ),
    ],
)
def test_sync_failure_reasons(text, reason):
    events = [
        {"event": "runner_on_ok", "event_data": {"task": "Fine", "res": {"msg": "Connection refused"}}},
        {"event": "runner_on_failed", "event_data": {"task": "Ignored", "ignore_errors": True, "res": {"msg": "404"}}},
        {"event": "runner_on_failed", "event_data": {"task": "Fetch the repository at main", "res": {"msg": text}}},
    ]
    assert projects.sync_failure_reason(events) == reason


def test_sync_failure_reason_by_task():
    ev = lambda task, msg: [{"event": "runner_on_failed", "event_data": {"task": task, "res": {"msg": msg}}}]  # noqa: E731
    assert (
        projects.sync_failure_reason(ev("Install collections", "ERROR! no such collection"))
        == "Installing collections failed"
    )
    assert projects.sync_failure_reason(ev("Find the default branch", "odd")) == "Failed at: Find the default branch"
    assert projects.sync_failure_reason([]) is None


def test_queue_survives_valkey_timeouts(monkeypatch):
    """A Valkey that times out (restarted, the host asleep) doesn't end the worker: it reads again."""
    import valkey

    from glodrik_worker import serve

    class V:
        calls = 0

        def xgroup_create(self, *a, **k):
            pass

        def xreadgroup(self, *a, **k):
            V.calls += 1
            if V.calls == 1:
                raise valkey.exceptions.TimeoutError("Timeout reading from socket")
            worker.stopping = True
            return []

    monkeypatch.setattr(serve.time, "sleep", lambda s: None)
    worker = serve.Worker(None, V(), "p", "w", "all")
    worker.serve()
    assert V.calls == 2


BIG = 64_000  # MB of RAM: the CPUs decide


def test_job_capacity():
    """Jobs at a time: the environment wins, then an admin's choice, then the CPUs and the RAM."""
    from glodrik_worker.serve import JobCapacity, job_capacity

    def jobs(cpus, memory, env=None, chosen=None):
        return job_capacity(env or {}, cpus, memory, chosen).jobs

    assert [jobs(n, BIG) for n in (1, 2, 4, 8, 32)] == [1, 1, 2, 4, 16]
    assert [jobs(8, mb) for mb in (1000, 3700, 7600)] == [1, 2, 4]  # 4 GB takes 2 jobs, 8 GB as many as the CPUs
    assert jobs(8, 3700, chosen=6) == 6
    env = {"GLODRIK_WORKER_PARALLEL_JOBS": "3"}
    assert job_capacity(env, 8, BIG, 6) == JobCapacity(8, BIG, 3, True)
    with pytest.raises(ValueError, match="GLODRIK_WORKER_PARALLEL_JOBS"):
        job_capacity({"GLODRIK_WORKER_PARALLEL_JOBS": "0"}, 8, BIG)


def test_memory_is_the_containers_if_lower(monkeypatch, tmp_path):
    from glodrik_worker import serve

    limit = tmp_path / "memory.max"
    monkeypatch.setattr(serve, "CGROUP_MEMORY", limit)
    whole = serve.memory_mb()  # no such file
    limit.write_text("max\n")
    assert serve.memory_mb() == whole
    limit.write_text(f"{64 * 1024 * 1024}\n")
    assert serve.memory_mb() == 64


def test_library_capacity():
    """Library jobs at a time and versions each imports at once: the environment wins, then an admin's choice,
    then the CPUs and the RAM."""
    from glodrik_worker.serve import LibraryCapacity, library_capacity

    def cap(env=None, cpus=8, chosen=(None, None), memory=BIG):
        c = library_capacity(env or {}, cpus=cpus, chosen=chosen, memory=memory)
        return c.jobs, c.threads, c.locked

    assert cap(cpus=1) == (1, 1, [])
    assert cap(cpus=2) == (1, 2, [])
    assert cap(cpus=8) == (2, 4, [])
    assert cap(cpus=16) == (4, 4, [])
    assert cap(cpus=4, memory=3700) == (1, 4, [])
    assert cap(cpus=8, memory=3700) == (2, 1, [])  # 4 GB: fewer imports at once than CPUs
    assert cap(cpus=8, memory=1000) == (1, 1, [])
    assert cap(chosen=(1, None)) == (1, 8, [])
    assert cap(chosen=(3, 2)) == (3, 2, [])
    assert cap({"GLODRIK_WORKER_LIBRARY_JOBS": "1"}, chosen=(3, None)) == (1, 8, ["jobs"])
    env = {"GLODRIK_WORKER_LIBRARY_JOBS": "3", "GLODRIK_WORKER_LIBRARY_THREADS": "2"}
    assert cap(env, chosen=(5, 5)) == (3, 2, ["jobs", "threads"])
    assert library_capacity({}, cpus=8, memory=BIG) == LibraryCapacity(8, BIG, 2, 4, [])
    for bad in ("0", "-1", "two"):
        with pytest.raises(ValueError, match="GLODRIK_WORKER_LIBRARY_JOBS"):
            library_capacity({"GLODRIK_WORKER_LIBRARY_JOBS": bad}, cpus=8)


def test_library_settings_from_the_heartbeat():
    """The heartbeat reports the capacity and applies an admin's choice; the environment still wins."""
    from glodrik_worker import serve

    class Api:
        answer: dict = {}
        sent: dict = {}

        def heartbeat(self, name, **fields):
            Api.sent = fields
            return Api.answer

    env = {"GLODRIK_WORKER_LIBRARY_THREADS": "3"}
    worker = serve.Worker(Api(), None, "p", "w", "syncs", env)
    worker.library.memory_mb = worker.capacity.memory_mb = BIG
    beat = serve.Heartbeat(worker, None)
    Api.answer = {"state": "online", "parallel_jobs": 6, "library_jobs": 5, "library_threads": 7}
    beat.beat()
    assert (worker.library.jobs, worker.library.threads, worker.library.locked) == (5, 3, ["threads"])
    assert worker.library_pool.limit == 5 and worker.jobs_pool.limit == 6
    cpus = worker.library.cpus
    assert Api.sent["library"] == {"cpus": cpus, "memory_mb": BIG, "jobs": 5, "threads": 3, "locked": ["threads"]}
    assert Api.sent["capacity"] == {"cpus": cpus, "memory_mb": BIG, "jobs": 6, "locked": False}
    Api.answer = {"state": "online", "library_jobs": None, "library_threads": None}  # back to the CPUs
    beat.beat()
    assert worker.library.jobs == max(1, worker.library.cpus // 4)
    assert Api.sent["library"]["jobs"] == worker.library.jobs  # reported right away
    # A worker that only runs playbooks has no Library jobs.
    playbooks = serve.Worker(Api(), None, "p", "w2", "playbooks", {})
    serve.Heartbeat(playbooks, None).beat()
    assert "library" not in Api.sent and Api.sent["capacity"]["jobs"] >= 1


class Queue:
    """A worker's queue as Valkey keeps it: new entries once, and unacknowledged ones again from a cursor."""

    def __init__(self, left=(), new=()):
        self.left, self.new = list(left), list(new)
        self.acked: list[bytes] = []
        self.worker = None
        self.idle = threading.Event()  # everything was read

    def xgroup_create(self, *a, **k):
        pass

    def xreadgroup(self, group, name, streams, **k):
        cursor = next(iter(streams.values()))
        if cursor != ">":
            after = b"" if cursor == "0" else cursor
            rest = [e for e in self.left if e[0] > after and e[0] not in self.acked]
            return [(b"q", rest[:1])] if rest else [(b"q", [])]
        if self.new:
            return [(b"q", [self.new.pop(0)])]
        self.idle.set()
        time.sleep(0.01)
        return []

    def xack(self, queue, group, entry_id):
        self.acked.append(entry_id)


class Jobs:
    """Jobs that run until they're let go."""

    def __init__(self):
        self.started: list[str] = []
        self.gates: dict[str, threading.Event] = {}
        self.cond = threading.Condition()

    def run(self, job_id):
        with self.cond:
            gate = self.gates[job_id] = threading.Event()
            self.started.append(job_id)
            self.cond.notify_all()
        assert gate.wait(10)

    def wait(self, *job_ids):
        with self.cond:
            assert self.cond.wait_for(lambda: set(self.started) >= set(job_ids), 5), self.started

    def end(self, *job_ids):
        for j in job_ids:
            self.gates[j].set()


def entry(n, job_id, kind="playbook"):
    return (str(n).encode(), {b"job_id": job_id.encode(), b"kind": kind.encode()})


@pytest.fixture
def serving(monkeypatch):
    """serving(queue, jobs, parallel, library): a worker serving the queue in a thread."""
    from glodrik_worker import serve

    running = []

    def start(queue, jobs, parallel=2, library=1):
        env = {"GLODRIK_WORKER_PARALLEL_JOBS": str(parallel), "GLODRIK_WORKER_LIBRARY_JOBS": str(library)}
        worker = serve.Worker(None, queue, "p", "w", "all", env)
        monkeypatch.setattr(worker, "run_job", jobs.run)
        t = threading.Thread(target=worker.serve, daemon=True)
        t.start()
        running.append((worker, t, jobs))
        return worker, t

    yield start
    for worker, t, jobs in running:
        worker.stopping = True
        t.join(0.2)
        jobs.end(*jobs.gates)
        t.join(5)
        assert not t.is_alive()


def test_jobs_run_at_the_same_time(serving):
    """As many as the worker takes, the others in order; Library jobs have slots of their own and neither kind holds
    up the other. A job is acknowledged once it's done."""
    q = Queue(
        new=[
            entry(1, "lib-a", "library_sync"),
            entry(2, "lib-b", "library_import"),
            entry(3, "a"),
            entry(4, "b", "project_sync"),
            entry(5, "c", "inventory_sync"),
            entry(6, "d"),
        ]
    )
    jobs = Jobs()
    worker, _ = serving(q, jobs)
    jobs.wait("lib-a", "a", "b")
    assert q.idle.wait(5)
    assert sorted(jobs.started) == ["a", "b", "lib-a"] and q.acked == [] and worker.running == 3
    jobs.end("b")
    jobs.wait("c")
    assert "d" not in jobs.started and q.acked == [b"4"]
    worker.jobs_pool.resize(3)  # an admin's choice applies at once
    jobs.wait("d")
    q.new.append(entry(7, "u", "update"))  # an update of Glodrik doesn't wait for the jobs
    jobs.wait("u")
    jobs.end("lib-a")
    jobs.wait("lib-b")


def test_stopping_leaves_waiting_jobs_for_the_next_start(serving):
    """Stopped, the worker ends its running jobs and starts no waiting one; after the restart those run first."""
    q = Queue(new=[entry(1, "a"), entry(2, "b"), entry(3, "c")])
    jobs = Jobs()
    worker, t = serving(q, jobs, parallel=1)
    jobs.wait("a")
    assert q.idle.wait(5)
    worker.stopping = True
    t.join(0.2)
    assert t.is_alive()  # waits for the running job
    jobs.end("a")
    t.join(5)
    assert not t.is_alive() and jobs.started == ["a"] and q.acked == [b"1"]

    again = Queue(left=[entry(2, "b"), entry(3, "c")], new=[entry(4, "d")])
    jobs = Jobs()
    worker, _ = serving(again, jobs, parallel=3)
    jobs.wait("b", "c", "d")
    assert worker.left_over == {"b", "c"}


def test_a_job_starts_once_the_api_answers(monkeypatch):
    from glodrik_worker import serve

    asked = []

    class Api:
        answers = [OSError("refused"), serve.ApiError(502, "bad gateway"), True]

        def start(self, job_id, name, restarted):
            asked.append((job_id, restarted))
            answer = Api.answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

    monkeypatch.setattr(serve.time, "sleep", lambda s: None)
    worker = serve.Worker(Api(), None, "p", "w")
    assert worker._start("j") is True
    Api.answers = [OSError("refused")]
    worker.stopping = True
    with pytest.raises(OSError):  # not acknowledged: it runs after the restart
        worker._start("j")
    assert not any(restarted for _, restarted in asked)
    worker.left_over.add("k")  # read before a restart: the API ends it if it was running
    Api.answers = [False]
    assert worker._start("k") is False and asked[-1] == ("k", True)


def test_a_job_outlives_a_restart_of_valkey_and_the_api(monkeypatch):
    """As when another machine is updated: its events and its result wait until they are back."""
    import valkey

    from glodrik_worker import serve

    monkeypatch.setattr(serve.time, "sleep", lambda s: None)
    errors = [valkey.exceptions.BusyLoadingError("loading"), valkey.exceptions.ReadOnlyError("replica"), None]

    class Stream:
        sent = []

        def xadd(self, stream, fields, **options):
            if error := errors.pop(0):
                raise error
            self.sent.append(json.loads(fields["event"]))

    worker = serve.Worker(None, Stream(), "p", "w")
    worker._send_event("j", {"counter": 1})
    assert Stream.sent == [{"counter": 1}] and errors == []
    errors = [valkey.exceptions.ConnectionError("gone")] * 2
    monkeypatch.setattr(serve, "AWAY_SECONDS", -1)
    with pytest.raises(valkey.exceptions.ConnectionError):
        worker._send_event("j", {"counter": 2})
    monkeypatch.setattr(serve, "AWAY_SECONDS", 600)

    api, answers = serve.Api("http://api", "t"), []

    def call(self, *a, **k):
        if error := answers.pop(0):
            raise error

    monkeypatch.setattr(serve.Api, "_call", call)
    answers += [OSError("refused"), serve.ApiError(503, "updating"), None]
    api.finish("j", status="successful")
    answers += [OSError("reset"), serve.ApiError(409, "job is already successful")]
    api.finish("j", status="successful")  # it had arrived
    assert answers == []
    answers += [serve.ApiError(503, "the database can't be reached"), OSError("refused"), None]
    api.spec("j")
    assert answers == []
    answers += [serve.ApiError(404, "no such job")]
    with pytest.raises(serve.ApiError):
        api.spec("j")
    answers += [serve.ApiError(409, "job is already canceled")]
    with pytest.raises(serve.ApiError):
        api.finish("j", status="successful")
