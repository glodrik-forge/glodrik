# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A test run's requirements files (requirements.py) with a fake podman: what's installed where, with which
Galaxy servers, failures masked, the timeout and a cancel."""

from __future__ import annotations

import json
import os
import stat
import subprocess
from pathlib import Path

import pytest

from glodrik_worker import requirements
from glodrik_worker.spec import GalaxyServer, JobSpec, parse

# A fake podman: logs its arguments and the Galaxy variables it was given to $LOG; "run" sleeps $SLEEP seconds and
# exits $RC after printing $OUT; "rm" stops it.
FAKE = """#!/usr/bin/env python3
import json, os, signal, sys, time
env = {k: v for k, v in os.environ.items() if k.startswith("ANSIBLE_GALAXY")}
with open(os.environ["LOG"], "a") as f:
    f.write(json.dumps({"args": sys.argv[1:], "env": env}) + "\\n")
pid = os.environ["LOG"] + ".pid"
if sys.argv[1] == "rm" and os.path.exists(pid):
    os.kill(int(open(pid).read()), signal.SIGTERM)
if sys.argv[1] == "run":
    open(pid, "w").write(str(os.getpid()))
    print(os.environ.get("OUT", "installed"))
    time.sleep(float(os.environ.get("SLEEP", "0")))
    sys.exit(int(os.environ.get("RC", "0")))
"""


@pytest.fixture
def fake(tmp_path, monkeypatch):
    path = tmp_path / "podman"
    path.write_text(FAKE)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    log = tmp_path / "log"
    monkeypatch.setenv("GLODRIK_PODMAN", str(path))
    monkeypatch.setenv("LOG", str(log))

    def calls() -> list[dict]:
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    return calls


def spec(**kw) -> JobSpec:
    base = dict(
        job_id="00000000-0000-0000-0000-000000000001",
        ee_image="ee",
        project_dir=None,
        playbook="site.yml",
        limit=None,
        credentials={},
        gateways={},
        hosts={},
        groups={},
        upload_sha256="a" * 64,
        install_requirements=True,
    )
    return JobSpec(**{**base, **kw})


def copy(tmp_path, *files: str):
    project = tmp_path / "project"
    project.mkdir(parents=True, exist_ok=True)
    for f in files:
        (project / f).parent.mkdir(parents=True, exist_ok=True)
        (project / f).write_text("[]\n")
    return project


def test_finds_the_files(tmp_path):
    project = copy(tmp_path, "collections/requirements.yaml", "roles/requirements.yml", "requirements.yml")
    assert requirements.find(project) == {
        "collections": "collections/requirements.yaml",
        "roles": "roles/requirements.yml",
    }
    assert requirements.find(copy(tmp_path / "other")) == {}


def test_installs_into_the_content_dir(tmp_path, fake):
    project = copy(tmp_path, "collections/requirements.yml", "roles/requirements.yml")
    servers = [
        GalaxyServer("https://hub.example/api/", "https://sso.example/token", "s3cret"),
        GalaxyServer("https://galaxy.ansible.com/"),
    ]
    assert requirements.install(spec(galaxy=servers), project) == ["collections", "roles"]
    first, second = fake()
    assert first["args"][-9:] == [
        "ee",
        "ansible-galaxy",
        "collection",
        "install",
        "--force",
        "-r",
        "collections/requirements.yml",
        "-p",
        "/runner/project/.glodrik/collections",
    ]
    assert second["args"][-7:] == [
        "role",
        "install",
        "--force",
        "-r",
        "roles/requirements.yml",
        "-p",
        "/runner/project/.glodrik/roles",
    ]
    assert "--network" not in first["args"]  # it needs Galaxy
    assert f"{project}:/runner/project:Z" in first["args"]
    # The servers in order, the token only through the environment.
    assert first["env"]["ANSIBLE_GALAXY_SERVER_LIST"] == "glodrik0,glodrik1"
    assert first["env"]["ANSIBLE_GALAXY_SERVER_GLODRIK0_TOKEN"] == "s3cret"
    assert first["env"]["ANSIBLE_GALAXY_SERVER_GLODRIK0_AUTH_URL"] == "https://sso.example/token"
    assert "s3cret" not in " ".join(first["args"])
    assert ["--env", "ANSIBLE_GALAXY_SERVER_GLODRIK0_TOKEN"] == first["args"][
        first["args"].index("ANSIBLE_GALAXY_SERVER_GLODRIK0_TOKEN") - 1 : first["args"].index(
            "ANSIBLE_GALAXY_SERVER_GLODRIK0_TOKEN"
        )
        + 1
    ]


def test_nothing_to_do(tmp_path, fake):
    assert requirements.install(spec(), copy(tmp_path)) == []
    assert requirements.install(spec(install_requirements=False), copy(tmp_path, "roles/requirements.yml")) == []
    assert fake() == []


def test_a_failure_is_masked(tmp_path, fake, monkeypatch):
    monkeypatch.setenv("RC", "1")
    monkeypatch.setenv("OUT", "ERROR! token s3cret was refused by https://hub.example")
    with pytest.raises(requirements.RequirementsError) as e:
        requirements.install(
            spec(galaxy=[GalaxyServer("https://hub.example/", token="s3cret")]),
            copy(tmp_path, "collections/requirements.yml"),
        )
    assert "installing collections/requirements.yml failed: ERROR! token" in str(e.value)
    assert "s3cret" not in str(e.value)


def test_timeout(tmp_path, fake, monkeypatch):
    monkeypatch.setenv("SLEEP", "30")
    with pytest.raises(requirements.RequirementsError, match="longer than the job's timeout"):
        requirements.install(spec(timeout=1), copy(tmp_path, "roles/requirements.yml"))
    assert fake()[-1]["args"][:2] == ["rm", "-f"]


def test_cancel(tmp_path, fake, monkeypatch):
    monkeypatch.setenv("SLEEP", "30")
    project = copy(tmp_path, "collections/requirements.yml", "roles/requirements.yml")
    asked = []

    def canceled() -> bool:  # on the second question, once a second: the install has started by then
        asked.append(1)
        return len(asked) > 1

    assert requirements.install(spec(), project, canceled=canceled) == []
    calls = fake()
    assert [c["args"][0] for c in calls] == ["run", "rm"]  # roles not started
    assert "collection" in next(c for c in calls if c["args"][0] == "run")["args"]


def test_spec():
    data = {
        "version": 1,
        "job_id": "00000000-0000-0000-0000-000000000001",
        "ee_image": "ee",
        "playbook": "site.yml",
        "credentials": {},
        "gateways": {},
        "inventory": {"hosts": {}, "groups": {}},
        "upload": {"sha256": "a" * 64, "size": 10},
        "install_requirements": True,
        "galaxy": [{"url": "https://hub.example/", "token": "s3cret"}],
    }
    s = parse(data)
    assert s.install_requirements and s.galaxy == [GalaxyServer("https://hub.example/", token="s3cret")]
    assert "s3cret" in s.secrets()
    # Only for test runs: a template's job has its requirements in the content commit.
    s = parse({**{k: v for k, v in data.items() if k != "upload"}, "project_dir": "/srv/p"})
    assert not s.install_requirements and s.galaxy == []


def test_trusts_glodriks_certificate(tmp_path, fake, monkeypatch):
    """With Glodrik's certificate, ansible-galaxy runs through sh with a bundle of the EE's CAs and it."""
    own = "-----BEGIN CERTIFICATE-----\nGLODRIK\n-----END CERTIFICATE-----\n"
    (tmp_path / "trusted.pem").write_text(own)
    monkeypatch.setenv("GLODRIK_TRUSTED_CA", str(tmp_path / "trusted.pem"))
    project = copy(tmp_path, "collections/requirements.yml")
    requirements.install(spec(galaxy=[GalaxyServer("https://glodrik.example.com/api/library/Default/")]), project)
    (call,) = fake()
    assert (project / ".glodrik" / "trusted-ca.pem").read_text() == own
    i = call["args"].index("ee")
    assert call["args"][i - 2 : i] == ["--env", "GLODRIK_TRUSTED=/runner/project/.glodrik/trusted-ca.pem"]
    assert call["args"][i + 1 : i + 6] == ["sh", "-c", requirements.WITH_TRUSTED, "ansible-galaxy", "collection"]


def test_the_bundle_script(tmp_path):
    """The script as the EE runs it: the default CA file and Glodrik's certificate in the bundle, ansible-galaxy
    with its arguments and the bundle."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    galaxy = bin_dir / "ansible-galaxy"
    galaxy.write_text('#!/bin/sh\necho "$@"; echo "$SSL_CERT_FILE $REQUESTS_CA_BUNDLE"; cat "$SSL_CERT_FILE"\n')
    galaxy.chmod(0o755)
    (tmp_path / "own.pem").write_text("GLODRIK-CERT\n")
    out = subprocess.run(
        ["sh", "-c", requirements.WITH_TRUSTED, "ansible-galaxy", "collection", "install", "-r", "x.yml"],
        env={**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "GLODRIK_TRUSTED": str(tmp_path / "own.pem")},
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    assert out[0] == "collection install -r x.yml"
    assert out[1] == "/tmp/glodrik-ca.pem /tmp/glodrik-ca.pem"
    assert out[-1] == "GLODRIK-CERT"
    import ssl

    default = Path(ssl.get_default_verify_paths().openssl_cafile)
    # The EE's CA file before it, where there's one (else OpenSSL's default directory still has them).
    assert len(out) > 3 if default.is_file() else len(out) == 3
