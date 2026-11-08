"""Git projects: sync specs, the sync job directory, finding playbooks."""

from __future__ import annotations

import json
import stat

import pytest

from sindri_worker import projects
from sindri_worker.spec import JobSpec, SpecError, SyncSpec, parse_any

PID = "11111111-2222-3333-4444-555555555555"
KEY = "-----BEGIN OPENSSH PRIVATE KEY-----\nAAAA\n-----END OPENSSH PRIVATE KEY-----"


def sync(**project):
    return {"version": 1, "kind": "project_sync", "job_id": "j1",
            "project": {"id": PID, "url": "https://git.example.com/infra.git", "branch": "main", **project}}


def test_parse_sync():
    s = parse_any(sync(credential={"kind": "scm", "username": "bot", "password": "t0ken"}))
    assert isinstance(s, SyncSpec) and s.branch == "main" and s.secrets() == ["t0ken"]
    assert parse_any(sync(branch=None, url="git@github.com:acme/infra.git")).credential is None


@pytest.mark.parametrize("url", ["-uupload-pack=x", "ext::sh -c x", "file:///etc", "/srv/repo", "https://a b"])
def test_bad_urls_rejected(url):
    with pytest.raises(SpecError):
        parse_any(sync(url=url))


def test_bad_sync_specs_rejected():
    for bad in (sync(branch="-x"), sync(id="../x"), sync(credential={"kind": "ssh", "username": "u"}),
                sync(credential={"kind": "scm", "ssh_private_key": "nope"})):
        with pytest.raises(SpecError):
            parse_any(bad)


def test_git_job_spec():
    data = {"version": 1, "job_id": "j2", "ee_image": "ee", "playbook": "site.yml",
            "project_id": PID, "project_revision": "a" * 40}
    spec = parse_any(data)
    assert isinstance(spec, JobSpec) and spec.project_dir is None and spec.project_revision == "a" * 40
    for bad in ({"project_revision": "HEAD"}, {"project_revision": None}, {"project_id": "x"}):
        with pytest.raises(SpecError):
            parse_any({**data, **bad})


def test_render_sync(tmp_path):
    spec = parse_any(sync(credential={"kind": "scm", "username": "bot", "ssh_private_key": KEY,
                                      "ssh_key_passphrase": "pp"}))
    d = tmp_path / "ee"
    projects.render_sync(spec, d)
    extra = json.loads((d / "env" / "extravars").read_text())
    assert extra == {"sindri_url": spec.url, "sindri_branch": "main", "sindri_key_file": "/runner/secrets/key",
                     "sindri_key_passphrase": True, "sindri_track_submodules": False, "sindri_lfs": False,
                     "sindri_ca": False, "sindri_job_id": "j1", "sindri_install_requirements": False}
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

    from sindri_worker import projects
    monkeypatch.setenv("SINDRI_PROJECT_CACHE", str(tmp_path))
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


def test_proxy_and_cas(tmp_path):
    spec = parse_any(sync(proxy={"url": "http://proxy.corp:3128", "username": "CORP\\svc", "password": "p@ss w"},
                          ca_certificates=CA, lfs=True, track_submodules=True))
    assert spec.secrets() == ["p@ss w"]
    d = tmp_path / "ee"
    projects.render_sync(spec, d)
    env = json.loads((d / "env" / "envvars").read_text())
    assert env["GIT_CONFIG_COUNT"] == "2"
    assert (env["GIT_CONFIG_KEY_0"], env["GIT_CONFIG_VALUE_0"]) == ("http.proxy", "http://CORP%5Csvc:p%40ss%20w@proxy.corp:3128")
    assert (env["GIT_CONFIG_KEY_1"], env["GIT_CONFIG_VALUE_1"]) == ("http.sslCAInfo", "/runner/files/ca-bundle.pem")
    assert (d / "files" / "project-ca.pem").read_text() == CA
    extra = json.loads((d / "env" / "extravars").read_text())
    assert extra["sindri_ca"] and extra["sindri_lfs"] and extra["sindri_track_submodules"]
    for bad in ({"proxy": {"url": "http://u:p@proxy:3128"}}, {"proxy": {"url": "socks5://p:1"}},
                {"proxy": {"url": "http://p:3128", "username": "u"}}, {"ca_certificates": "nope"},
                {"lfs": "yes"}):
        with pytest.raises(SpecError):
            parse_any(sync(**bad))


def test_submodule_report():
    c1, c2 = "a" * 40, "b" * 40
    lines = [f"{c1} /cache/repo/.git/modules/roles/common roles/common",
             f"{c2} /cache/repo/.git/modules/roles/common/modules/lib roles/common/lib dir"]
    subs = projects.parse_submodule_report(lines)
    assert [(s.path, s.commit, s.module) for s in subs] == [
        ("roles/common", c1, "modules/roles/common"), ("roles/common/lib dir", c2, "modules/roles/common/modules/lib")]
    assert projects.parse_submodule_report([]) == []
    for bad in ([f"{c1} /etc/x roles/x"], [f"{c1} /cache/repo/.git/modules/x ../x"], ["HEAD /cache/repo/.git/modules/x x"],
                [f"{c1} /cache/repo/.git/modules/../../x x"], None):
        assert projects.parse_submodule_report(bad) is None


def test_job_spec_submodules():
    data = {"version": 1, "job_id": "j2", "ee_image": "ee", "playbook": "site.yml", "project_id": PID,
            "project_revision": "a" * 40, "project_lfs": True,
            "project_submodules": [{"path": "roles/common", "commit": "b" * 40, "module": "modules/roles/common"}]}
    spec = parse_any(data)
    assert spec.project_lfs and spec.project_submodules[0].path == "roles/common"
    for sm in ({"path": "../x", "commit": "b" * 40, "module": "modules/x"},
               {"path": "x", "commit": "b" * 40, "module": "../../etc"},
               {"path": "x", "commit": "HEAD", "module": "modules/x"}):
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
    assert projects.fill_lfs(dest, objects) == 2
    assert (dest / "files" / "app.bin").read_bytes() == content
    assert (dest / "files" / "removed.bin").read_text() == pointer(gone, 5)
    assert (dest / "notes.txt").read_text().startswith("version")
    assert not list(dest.rglob(".*sindri-lfs"))
    # A corrupt object isn't used.
    (dest / "files" / "app.bin").write_text(pointer(oid, len(content)))
    (objects / oid[:2] / oid[2:4] / oid).write_bytes(b"x" * len(content))
    assert projects.fill_lfs(dest, objects) == 3 and (dest / "files" / "app.bin").read_text().startswith("version")


def test_rsync_command(monkeypatch, tmp_path):
    monkeypatch.setenv("SINDRI_PROJECT_SSH_KEY", "/keys/id")
    dest = tmp_path / PID
    cmd = projects.rsync_command(PID, "ssh://sindri@infra01:2222/", dest)
    assert cmd[:4] == ["rsync", "-a", "--delete", "--timeout=60"]
    assert cmd[-2:] == [f"sindri@infra01:/{PID}/", f"{dest}/"]
    assert "-p 2222" in cmd[5] and "-i /keys/id" in cmd[5] and "StrictHostKeyChecking=no" in cmd[5]
    assert projects.rsync_command(PID, "ssh://infra01/srv/projects", dest)[-2] == f"infra01:/srv/projects/{PID}/"
    assert projects.rsync_command(PID, "/srv/projects/", dest)[-2:] == [f"/srv/projects/{PID}/", f"{dest}/"]
    with pytest.raises(projects.ProjectError):
        projects.rsync_command("../x", "/srv", dest)


def test_pull_copies_and_mirrors(monkeypatch, tmp_path):
    source, cache = tmp_path / "source", tmp_path / "cache"
    (source / PID / "repo" / ".git").mkdir(parents=True)
    (source / PID / "repo" / ".git" / "HEAD").write_text("ref: refs/heads/main\n")
    monkeypatch.setenv("SINDRI_PROJECT_CACHE", str(cache))
    (cache / PID / "repo").mkdir(parents=True)
    (cache / PID / "repo" / "stale").write_text("x")
    projects.pull(PID, str(source))
    assert (cache / PID / "repo" / ".git" / "HEAD").read_text() == "ref: refs/heads/main\n"
    assert not (cache / PID / "repo" / "stale").exists()  # a mirror of the sync worker's clone
    with pytest.raises(projects.ProjectError, match="couldn't copy"):  # nothing listens there
        projects.pull(PID, "ssh://sindri@127.0.0.1:1/", attempts=1)


def test_timeout_and_source_specs():
    data = {"version": 1, "job_id": "j2", "ee_image": "ee", "playbook": "site.yml", "project_id": PID,
            "project_revision": "a" * 40, "timeout": 36000, "project_source": "ssh://sindri@infra01:2222/"}
    spec = parse_any(data)
    assert spec.timeout == 36000 and spec.project_source == "ssh://sindri@infra01:2222/"
    assert parse_any(sync(credential=None) | {"timeout": 300}).timeout == 300
    for bad in ({"timeout": -1}, {"timeout": "5"}, {"timeout": True}, {"project_source": "rsync://x/y"},
                {"project_source": "relative"}, {"project_source": "/srv/../etc"}, {"project_source": "ssh://h/a b"}):
        with pytest.raises(SpecError):
            parse_any({**data, **bad})


def test_worker_queue_and_roles():
    from sindri_worker.serve import Worker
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
        return [{"project_id": PID, "source": "ssh://sindri@127.0.0.1:1/"}]  # unreachable

    def copy(self, name, project_id, status, source, started_at, error=None):
        self.copies.append((project_id, status, error))


def test_heartbeat_resync_and_self_heal(monkeypatch):
    from sindri_worker.serve import Copier, Heartbeat, Worker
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


def test_copier_reports(monkeypatch, tmp_path):
    from sindri_worker.serve import Copier, Worker
    monkeypatch.setenv("SINDRI_PROJECT_CACHE", str(tmp_path / "cache"))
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
    monkeypatch.setenv("SINDRI_PROJECT_CACHE", str(tmp_path / "cache"))
    (tmp_path / "source").mkdir()
    with pytest.raises(projects.SourceMissing, match="sync the project"):
        projects.pull(PID, str(tmp_path / "source"), attempts=1)


def test_galaxy_servers_in_the_sync_environment(tmp_path):
    spec = parse_any(sync(install_requirements=True, galaxy=[
        {"url": "https://hub.corp/api/galaxy/", "auth_url": "https://sso.corp/token", "token": "hub-t0ken"},
        {"url": "https://galaxy.ansible.com/"}], proxy={"url": "http://proxy:3128"}, ca_certificates=CA))
    assert "hub-t0ken" in spec.secrets()
    d = tmp_path / "ee"
    projects.render_sync(spec, d)
    env = json.loads((d / "env" / "envvars").read_text())
    assert env["ANSIBLE_GALAXY_SERVER_LIST"] == "sindri0,sindri1"
    assert (env["ANSIBLE_GALAXY_SERVER_SINDRI0_URL"], env["ANSIBLE_GALAXY_SERVER_SINDRI0_TOKEN"],
            env["ANSIBLE_GALAXY_SERVER_SINDRI0_AUTH_URL"]) == ("https://hub.corp/api/galaxy/", "hub-t0ken",
                                                              "https://sso.corp/token")
    assert "ANSIBLE_GALAXY_SERVER_SINDRI1_TOKEN" not in env
    assert env["https_proxy"] == "http://proxy:3128" and env["SSL_CERT_FILE"] == "/runner/files/ca-bundle.pem"
    assert json.loads((d / "env" / "extravars").read_text())["sindri_install_requirements"] is True
    for bad in ({"galaxy": [{"url": "ftp://x"}]}, {"galaxy": "x"}, {"galaxy": [{"auth_url": "https://x"}]}):
        with pytest.raises(SpecError):
            parse_any(sync(**bad))


def test_content_commit_and_paths(tmp_path):
    from sindri_worker.jobdir import content_paths
    data = {"version": 1, "job_id": "j2", "ee_image": "ee", "playbook": "site.yml", "project_id": PID,
            "project_revision": "a" * 40, "project_content_revision": "b" * 40}
    assert parse_any(data).project_content_revision == "b" * 40
    with pytest.raises(SpecError):
        parse_any({**data, "project_content_revision": "main"})
    assert content_paths(tmp_path) == {}
    (tmp_path / ".sindri" / "collections").mkdir(parents=True)
    (tmp_path / ".sindri" / "roles").mkdir()
    env = content_paths(tmp_path)
    assert env["ANSIBLE_COLLECTIONS_PATH"].startswith("/runner/project/.sindri/collections:")
    assert env["ANSIBLE_ROLES_PATH"].startswith("/runner/project/.sindri/roles:")
    assert "/usr/share/ansible/collections" in env["ANSIBLE_COLLECTIONS_PATH"]  # the EE's own still count
