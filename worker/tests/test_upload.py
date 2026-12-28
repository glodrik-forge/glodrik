# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A test run's working copy (upload.py): checked against its hash, unpacked without leaving its directory."""

from __future__ import annotations

import hashlib
import io
import tarfile

import pytest

from glodrik_worker import upload
from glodrik_worker.spec import SpecError, parse


def tarball(files: dict[str, bytes] = {}, links: dict[str, str] = {}) -> bytes:  # noqa: B006
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data in files.items():
            ti = tarfile.TarInfo(name)
            ti.size = len(data)
            tar.addfile(ti, io.BytesIO(data))
        for name, target in links.items():
            ti = tarfile.TarInfo(name)
            ti.type, ti.linkname = tarfile.SYMTYPE, target
            tar.addfile(ti)
    return buf.getvalue()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_unpacks(tmp_path):
    data = tarball({"site.yml": b"- hosts: all\n", "roles/r/tasks/main.yml": b"[]\n"}, {"inc.yml": "site.yml"})
    upload.extract(data, tmp_path / "project", sha(data))
    assert (tmp_path / "project/roles/r/tasks/main.yml").read_text() == "[]\n"
    assert (tmp_path / "project/inc.yml").resolve() == (tmp_path / "project/site.yml").resolve()


def test_refuses_another_copy(tmp_path):
    with pytest.raises(upload.UploadError, match="SHA-256"):
        upload.extract(tarball({"a": b"x"}), tmp_path / "p", sha(b"other"))


def test_absolute_paths_land_inside(tmp_path):
    """tarfile's data filter makes them relative (the API refuses such archives before)."""
    data = tarball({"/abs": b"x"})
    upload.extract(data, tmp_path / "p", sha(data))
    assert (tmp_path / "p/abs").read_bytes() == b"x"


@pytest.mark.parametrize(
    "files, links", [({"../evil": b"x"}, {}), ({}, {"link": "../../etc/passwd"}), ({}, {"link": "/etc/passwd"})]
)
def test_never_writes_outside(tmp_path, files, links):
    data = tarball(files, links)
    with pytest.raises(upload.UploadError):
        upload.extract(data, tmp_path / "p", sha(data))
    assert not (tmp_path / "evil").exists()


def test_spec_with_an_upload():
    data = {
        "version": 1,
        "job_id": "00000000-0000-0000-0000-000000000001",
        "ee_image": "ee",
        "playbook": "site.yml",
        "credentials": {},
        "gateways": {},
        "inventory": {"hosts": {}, "groups": {}},
        "upload": {"sha256": "a" * 64, "size": 10},
    }
    spec = parse(data)
    assert spec.upload_sha256 == "a" * 64 and spec.project_dir is None and spec.project_id is None
    for bad in ({"sha256": "nope", "size": 10}, {"sha256": "a" * 64}):
        with pytest.raises(SpecError, match="upload"):
            parse({**data, "upload": bad})
    assert parse({**data, "roles_path": ["tests/roles"]}).roles_path == ["tests/roles"]
    for bad in ("tests/roles", ["../x"], ["/etc"], ["a:b"], [1]):
        with pytest.raises(SpecError, match="roles_path"):
            parse({**data, "roles_path": bad})
    with pytest.raises(SpecError, match="upload"):
        parse({**data, "project_dir": "/srv/p"})
