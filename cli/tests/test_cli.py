# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The CLI's pieces that need no Glodrik: what goes up, git's facts, settings, extra variables. The rest runs
against a real one in the system tests (tests/system/test_cli.py)."""

from __future__ import annotations

import io
import os
import subprocess
import tarfile

import pytest

from glodrik_cli import main as cli
from glodrik_cli.pack import pack


def git(d, *args):
    subprocess.run(
        ["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        check=True,
        capture_output=True,
    )


@pytest.fixture
def repo(tmp_path):
    d = tmp_path / "wc"
    (d / "roles/web/tasks").mkdir(parents=True)
    (d / "site.yml").write_text("- hosts: all\n")
    (d / "roles/web/tasks/main.yml").write_text("[]\n")
    (d / ".gitignore").write_text("secrets.yml\n*.log\n")
    (d / "secrets.yml").write_text("password: x\n")
    (d / "run.log").write_text("x\n")
    git(d, "init", "-q", "-b", "main")
    git(d, "add", ".")
    git(d, "commit", "-qm", "x")
    git(d, "remote", "add", "origin", "https://dev:hunter2@git.example.com/ops.git")
    (d / "new.yml").write_text("- hosts: all\n")  # untracked, not ignored: goes up
    (d / "site.yml").write_text("- hosts: web\n")  # changed
    return d


def names(data: bytes) -> list[str]:
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        return sorted(tar.getnames())


def test_what_git_would_commit(repo):
    p = pack(repo)
    assert names(p.data) == [".gitignore", "new.yml", "roles/web/tasks/main.yml", "site.yml"] == p.files
    with tarfile.open(fileobj=io.BytesIO(p.data)) as tar:
        assert tar.extractfile("site.yml").read() == b"- hosts: web\n"  # the working copy, not the commit
    assert p.git["branch"] == "main" and p.git["dirty"] is True and len(p.git["commit"]) == 40
    assert p.git["remote"] == "https://git.example.com/ops.git"  # never the login


def test_without_git(tmp_path):
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__/x.pyc").write_bytes(b"x")
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv/lib").write_text("x")
    (tmp_path / "site.yml").write_text("x")
    (tmp_path / "site.retry").write_text("x")
    p = pack(tmp_path)
    assert p.files == ["site.yml"] and p.git is None


def test_excludes_and_links(repo, tmp_path):
    (repo / "big").mkdir()
    (repo / "big/blob.bin").write_bytes(b"0" * 100)
    os.symlink("/etc/passwd", repo / "outside")
    os.symlink("site.yml", repo / "inside.yml")
    p = pack(repo, exclude=["big/"])
    assert "big/blob.bin" not in p.files and "inside.yml" in names(p.data)
    assert "outside" not in names(p.data) and any("outside" in s for s in p.skipped)


def test_too_large(repo):
    (repo / "blob.bin").write_bytes(os.urandom(200_000))
    with pytest.raises(ValueError, match="larger than"):
        pack(repo, max_bytes=100_000)


def test_settings_from_the_nearest_file(tmp_path):
    (tmp_path / ".glodrik.toml").write_text('[run]\ninventory = "lab"\nexclude = ["docs/"]\n')
    (tmp_path / "a/b").mkdir(parents=True)
    settings, where = cli.project_settings(tmp_path / "a/b")
    assert settings == {"inventory": "lab", "exclude": ["docs/"]} and where == tmp_path / ".glodrik.toml"
    (tmp_path / "a/.glodrik.toml").write_text("not toml [")
    with pytest.raises(cli.Fail):
        cli.project_settings(tmp_path / "a/b")


def test_extra_vars(tmp_path):
    (tmp_path / "vars.json").write_text('{"a": 1}')
    got = cli._extra_vars(["x=1 y=two", '{"z": [1, 2]}', f"@{tmp_path / 'vars.json'}"])
    assert got == {"x": "1", "y": "two", "z": [1, 2], "a": 1}
    with pytest.raises(cli.Fail):
        cli._extra_vars(["novalue"])


def test_not_signed_in(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "CONFIG", tmp_path / "none.json")
    monkeypatch.delenv("GLODRIK_TOKEN", raising=False)
    monkeypatch.delenv("GLODRIK_URL", raising=False)
    assert cli.main(["whoami"]) == 1 and "glodrik login" in capsys.readouterr().err


def test_picking_credentials():
    """By kind: a vault credential and a machine credential may share a name."""
    creds = [
        {"id": "1", "name": "prod", "kind": "ssh", "team_id": "t"},
        {"id": "2", "name": "prod", "kind": "vault", "team_id": "t"},
    ]
    vaults = [x for x in creds if x["kind"] == "vault"]
    assert cli._pick("vault credential", vaults, "prod", {})["id"] == "2"
    with pytest.raises(cli.Fail, match="no vault credential 'dev'"):
        cli._pick("vault credential", vaults, "dev", {})
    assert cli._names("prod") == ["prod"] and cli._names(["a", "b"]) == ["a", "b"]


def test_picking_an_environment():
    """By name, or by image for settings files that name the image; only those you may use."""
    ees = [
        {"id": "1", "name": "minimal", "image": "quay.io/x/ee:1", "team_id": "t", "access": ["view", "use"]},
        {"id": "2", "name": "secret", "image": "quay.io/x/other:1", "team_id": "t", "access": ["view"]},
    ]
    assert cli._environment(ees, "minimal", {}, None)["id"] == "1"
    assert cli._environment(ees, "quay.io/x/ee:1", {}, None)["id"] == "1"
    with pytest.raises(cli.Fail, match="no execution environment 'secret'"):
        cli._environment(ees, "secret", {}, None)
    # Several with the image: the run's team's, else the organization's.
    same = [
        {"id": "3", "name": "org", "image": "quay.io/x/ee:2", "team_id": None, "access": ["use"]},
        {"id": "4", "name": "ops", "image": "quay.io/x/ee:2", "team_id": "ops", "access": ["use"]},
    ]
    assert cli._environment(same, "quay.io/x/ee:2", {}, "ops")["id"] == "4"
    assert cli._environment(same, "quay.io/x/ee:2", {}, "dev")["id"] == "3"
    assert cli._environment(same, "quay.io/x/ee:2", {}, None)["id"] == "3"
