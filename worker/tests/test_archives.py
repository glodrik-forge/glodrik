# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Project archives for workers in zones: made from the clone as a job's extraction, sent when the heartbeat's
answer asks, and downloaded and unpacked as plain data by workers in zones."""

from __future__ import annotations

import io
import tarfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from glodrik_worker import archives, projects, runner

PID = "0b0e8d7a-4c2f-4a49-9a37-0d61f2c6b1a1"
C1 = "1" * 40


def _content(root: Path) -> Path:
    (root / "roles" / "web").mkdir(parents=True)
    (root / "site.yml").write_text("- hosts: all\n")
    (root / "roles" / "web" / "main.yml").write_text("---\n")
    (root / "link").symlink_to("site.yml")
    return root


def test_pack_and_unpack(tmp_path):
    src = _content(tmp_path / "src")
    sha = archives.pack(src, tmp_path / "a.tar.gz")
    assert len(sha) == 64
    with tarfile.open(tmp_path / "a.tar.gz") as tar:
        assert {i.uid for i in tar.getmembers()} == {0} and {i.uname for i in tar.getmembers()} == {""}
    archives.unpack(tmp_path / "a.tar.gz", tmp_path / "dest")
    assert (tmp_path / "dest" / "roles" / "web" / "main.yml").read_text() == "---\n"
    assert (tmp_path / "dest" / "link").is_symlink()


def test_unpack_refuses_paths_out_of_the_directory(tmp_path):
    bad = tmp_path / "bad.tar.gz"
    with tarfile.open(bad, "w:gz") as tar:
        info = tarfile.TarInfo("../escaped")
        info.size = 2
        tar.addfile(info, io.BytesIO(b"hi"))
    with pytest.raises(archives.ArchiveError, match="can't be unpacked"):
        archives.unpack(bad, tmp_path / "dest")
    assert not (tmp_path / "escaped").exists()


def test_make_extracts_like_a_job_and_sends(tmp_path, monkeypatch):
    monkeypatch.setenv("GLODRIK_PROJECT_CACHE", str(tmp_path / "cache"))
    calls = []

    def extract(project_id, revision, dest, ee_uid, submodules, lfs):
        calls.append((project_id, revision, ee_uid, [s.path for s in submodules], lfs))
        _content(dest)
        return []

    monkeypatch.setattr(projects, "extract", extract)
    sent = []

    def send(project_id, revision, sha, path):
        sent.append((project_id, revision, sha))
        archives.unpack(path, tmp_path / "got")

    sm = {"path": "vendor/lib", "commit": "2" * 40, "module": "modules/vendor/lib"}
    archives.make({"project_id": PID, "revision": C1, "submodules": [sm], "lfs": True}, 1000, send)
    assert calls == [(PID, C1, 1000, ["vendor/lib"], True)]
    assert sent[0][:2] == (PID, C1) and (tmp_path / "got" / "site.yml").is_file()
    assert not list((tmp_path / "cache").glob("archive-*"))  # the temporary directory goes


def test_maker_retries_a_failed_commit_later(monkeypatch):
    maker = archives.Maker(1000, lambda *a: None)
    item = {"project_id": PID, "revision": C1}
    maker.request([item, item])
    assert list(maker.queue) == [(PID, C1)]
    maker.queue.clear()
    maker.failed[(PID, C1)] = archives.time.monotonic()
    maker.request([item])
    assert not maker.queue
    maker.failed[(PID, C1)] -= archives.RETRY_SECONDS
    maker.request([item])
    assert list(maker.queue) == [(PID, C1)]


def test_heartbeat_passes_wanted_archives_to_the_maker():
    from glodrik_worker.serve import Heartbeat, Worker
    from test_projects import FakeApi

    api = FakeApi({"state": "online", "archives": [{"project_id": PID, "revision": C1}]})
    maker = archives.Maker(1000, lambda *a: None)
    Heartbeat(Worker(api, None, "p", "w2", "all"), None, maker=maker).beat()
    assert list(maker.queue) == [(PID, C1)]


def test_a_zone_worker_downloads_the_commit(tmp_path):
    """fetch_commit with archive: the API's archive, not the worker's own clone or a copy of the sync worker's."""
    from glodrik_worker.serve import Worker
    from test_projects import FakeApi

    assert Worker(None, None, "p", "w2", "playbooks").archive() is None
    api = FakeApi({})
    api.project_archive = lambda *a: None
    assert Worker(api, None, "p", "w3", "playbooks", {"GLODRIK_WORKER_ZONE": "dmz"}).archive() is api.project_archive
    src = _content(tmp_path / "src")
    packed = tmp_path / "packed.tar.gz"
    archives.pack(src, packed)
    asked = []

    def archive(project_id, revision, path):
        asked.append((project_id, revision))
        path.write_bytes(packed.read_bytes())

    spec = SimpleNamespace(
        job_id="j1",
        project_id=PID,
        project_revision=C1,
        project_content_revision=None,
        project_source="ssh://glodrik@elsewhere/",
    )
    dest = tmp_path / "job" / "project"
    dest.parent.mkdir()
    runner.fetch_commit(spec, dest, None, [], archive=archive)
    assert asked == [(PID, C1)] and (dest / "site.yml").is_file()
    assert sorted(p.name for p in dest.parent.iterdir()) == ["project"]  # the download goes
