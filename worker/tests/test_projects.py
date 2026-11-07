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
                     "sindri_key_passphrase": True}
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
