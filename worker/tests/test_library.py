# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Library's jobs (docs: design/library.md): their specs, the import script on a real collection tarball, and
the import in the management EE without network (skipped without podman and the image)."""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

from glodrik_worker import library, projects
from glodrik_worker.spec import LibraryImportSpec, LibrarySyncSpec, SpecError, parse_any

SCRIPTS = Path(library.__file__).parent / "scripts"
EE = "localhost/glodrik-management-ee:dev"
SHA = "a" * 64


def import_spec(**collection):
    return {
        "version": 1,
        "kind": "library_import",
        "job_id": "j1",
        "timeout": 60,
        "collection": {"namespace": "acme", "name": "tools", "version": "1.2.0", "sha256": SHA, **collection},
    }


def sync_spec(**source):
    return {
        "version": 1,
        "kind": "library_sync",
        "job_id": "j2",
        "source": {
            "url": "https://galaxy.example.com/",
            "token": "t0k",
            "collections": [{"name": "community.general", "version": ">=8.0,<10"}, {"name": "acme"}],
            **source,
        },
        "have": {"community.general": ["9.0.0"]},
    }


def test_parse_library_specs():
    s = parse_any(import_spec())
    assert isinstance(s, LibraryImportSpec) and (s.namespace, s.version, s.sha256) == ("acme", "1.2.0", SHA)
    y = parse_any(sync_spec(proxy={"url": "http://proxy:3128", "username": "u", "password": "pw"}))
    assert isinstance(y, LibrarySyncSpec) and y.have == {"community.general": ["9.0.0"]}
    assert set(y.secrets()) >= {"t0k", "pw"}
    for bad in (
        import_spec(namespace="Acme"),
        import_spec(version="1.2"),
        import_spec(sha256="x"),
    ):
        with pytest.raises(SpecError):
            parse_any(bad)
    for bad in (
        sync_spec(url="ftp://x"),
        sync_spec(collections=[{"name": "../x"}]),
        sync_spec(version_regex="("),
        sync_spec(latest_count=0),
    ):
        with pytest.raises(SpecError):
            parse_any(bad)


def tarball(path: Path, files: dict[str, str], namespace="acme", name="tools", version="1.2.0", tamper=False) -> Path:
    """A collection tarball as ansible-galaxy collection build makes it: MANIFEST.json, FILES.json, the files."""
    entries = []
    for n, text in files.items():
        entries.append(
            {
                "name": n,
                "ftype": "file",
                "chksum_type": "sha256",
                "chksum_sha256": hashlib.sha256(text.encode()).hexdigest(),
            }
        )
    files_json = json.dumps({"files": [{"name": ".", "ftype": "dir"}, *entries], "format": 1})
    manifest = {
        "collection_info": {
            "namespace": namespace,
            "name": name,
            "version": version,
            "readme": "README.md",
            "dependencies": {},
        },
        "file_manifest_file": {
            "name": "FILES.json",
            "ftype": "file",
            "chksum_type": "sha256",
            "chksum_sha256": hashlib.sha256(files_json.encode()).hexdigest(),
        },
        "format": 1,
    }
    if tamper:
        files = {**files, "README.md": "changed"}
    with tarfile.open(path, "w:gz") as tar:
        for n, text in {"MANIFEST.json": json.dumps(manifest), "FILES.json": files_json, **files}.items():
            data = text.encode()
            info = tarfile.TarInfo(n)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return path


MODULE = '''DOCUMENTATION = r"""
module: hello
short_description: Says hello
description: Says hello.
options:
  name:
    description: Whom to greet.
    type: str
"""
EXAMPLES = "- acme.tools.hello: {}"
RETURN = ""
'''
FILES = {
    "README.md": "# acme.tools\n",
    "meta/runtime.yml": "requires_ansible: '>=2.15'\n",
    "plugins/modules/hello.py": MODULE,
    "roles/web/meta/main.yml": "galaxy_info:\n  description: A web role\n",
    "roles/web/tasks/main.yml": "- ansible.builtin.debug: {}\n",
}


@pytest.mark.skipif(not shutil.which("ansible-doc"), reason="needs ansible-doc")
@pytest.mark.parametrize("threads", ["1", "3"])
def test_import_script(tmp_path, threads):
    good = tarball(tmp_path / "good.tar.gz", FILES)
    bad = tarball(tmp_path / "bad.tar.gz", FILES, version="1.3.0", tamper=True)
    other = tarball(tmp_path / "other.tar.gz", FILES, namespace="other")
    jobs = [
        {"file": str(good), "namespace": "acme", "name": "tools", "version": "1.2.0"},
        {"file": str(bad), "namespace": "acme", "name": "tools", "version": "1.3.0"},
        {"file": str(other), "namespace": "acme", "name": "tools", "version": "1.2.0"},
    ]
    (tmp_path / "jobs.json").write_text(json.dumps(jobs))
    out = tmp_path / "out"
    out.mkdir()
    r = subprocess.run(
        [sys.executable, str(SCRIPTS / "library_import.py"), str(tmp_path / "jobs.json"), str(out), threads],
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert r.returncode == 0, r.stderr
    first = json.loads((out / "0.json").read_text())
    assert first["ok"] and first["requires_ansible"] == ">=2.15" and first["readme"] == "# acme.tools\n"
    assert {(c["content_type"], c["name"], c["description"]) for c in first["contents"]} == {
        ("module", "hello", "Says hello"),
        ("role", "web", "A web role"),
    }
    assert first["docs"]["module"]["hello"]["doc"]["options"]["name"]["type"] == "str"
    assert (
        json.loads((out / "1.json").read_text())["error"] == "Manifest doesn't match the files: README.md was changed"
    )
    assert json.loads((out / "2.json").read_text())["error"].startswith("Namespace doesn't match")
    assert json.loads((out / "status.json").read_text())["ok"] is False
    assert "Imported acme.tools 1.2.0" in r.stdout
    # Each import's log in one piece, also with several at once.
    assert "Importing acme.tools 1.2.0\n  MANIFEST.json matches\n  every file matches FILES.json" in r.stdout


def _have_ee() -> bool:
    if not shutil.which(projects.podman()):
        return False
    return subprocess.run([projects.podman(), "image", "exists", EE], capture_output=True).returncode == 0


@pytest.mark.skipif(not _have_ee(), reason=f"needs podman and {EE} (dev/dev.py app builds it)")
def test_import_in_the_management_ee(tmp_path, monkeypatch):
    """The import job as the worker runs it: the playbook in the EE without network, its events, the result."""
    monkeypatch.setenv("GLODRIK_MANAGEMENT_EE", EE)
    src = tarball(tmp_path / "src.tar.gz", FILES)
    spec = parse_any(import_spec(sha256=hashlib.sha256(src.read_bytes()).hexdigest()))
    events: list[dict] = []
    jobdir = tmp_path / "job"
    jobdir.mkdir()
    done = library.run_import(
        spec, jobdir, 1000, lambda dest: shutil.copy(src, dest), on_event=events.append, canceled=lambda: False
    )
    assert done.status == "successful" and done.error is None, done
    assert done.result and done.result["ok"] and {c["name"] for c in done.result["contents"]} == {"hello", "web"}
    assert any("Imported acme.tools 1.2.0" in json.dumps(e) for e in events)

    bad = tarball(tmp_path / "bad.tar.gz", FILES, tamper=True)
    jobdir2 = tmp_path / "job2"
    jobdir2.mkdir()
    failed = library.run_import(spec, jobdir2, 1000, lambda dest: shutil.copy(bad, dest), canceled=lambda: False)
    assert failed.status == "failed" and failed.error == "Manifest doesn't match the files: README.md was changed"


def _sync_script():
    import importlib.util

    spec = importlib.util.spec_from_file_location("library_sync_script", SCRIPTS / "library_sync.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_sync_dependency_loop_ends(tmp_path, monkeypatch):
    """Collections that require each other (a → b → a, in several ranges): every version is downloaded once and
    the sync ends; with dependencies off only the listed collection comes."""
    sync = _sync_script()
    deps = {
        ("a.a", "1.0.0"): {"b.b": ">=1.0.0"},
        ("a.a", "2.0.0"): {"b.b": ">=2.0.0"},
        ("b.b", "1.0.0"): {"a.a": "*"},
        ("b.b", "2.0.0"): {"a.a": ">=1.0.0,<3.0.0", "c.c": "*"},
        ("c.c", "1.0.0"): {"a.a": ">=2.0.0", "b.b": ">=1.0.0"},
    }
    fetched: list[tuple[str, str]] = []
    asked: list[str] = []

    class Fake:
        def __init__(self, src):
            self.src = src

        def discover(self):
            self.api = "https://galaxy.test/api/v3/"

        def versions(self, fqcn):
            asked.append(fqcn)
            assert len(asked) < 50, "the dependency loop doesn't end"
            return [{"version": v} for (n, v) in deps if n == fqcn]

        def version(self, fqcn, version):
            fetched.append((fqcn, version))
            return {"metadata": {"dependencies": deps[(fqcn, version)]}, "download_url": f"{fqcn}-{version}"}

    def download(server, detail, dest):
        dest.write_bytes(detail["download_url"].encode())
        return hashlib.sha256(dest.read_bytes()).hexdigest(), dest.stat().st_size

    monkeypatch.setattr(sync, "Server", Fake)
    monkeypatch.setattr(sync, "download", download)

    def run(**src):
        out = tmp_path / str(len(list(tmp_path.iterdir())))
        out.mkdir()
        (out / "source.json").write_text(json.dumps({"url": "https://galaxy.test/", **src}))
        monkeypatch.setattr(sys, "argv", ["library_sync.py", str(out / "source.json"), str(out)])
        assert sync.main() == 0
        return sorted((d["name"], d["version"]) for d in json.loads((out / "sync.json").read_text())["versions"])

    assert run(collections=[{"name": "a.a"}]) == [
        ("a.a", "1.0.0"),
        ("a.a", "2.0.0"),
        ("b.b", "2.0.0"),
        ("c.c", "1.0.0"),
    ]
    assert len(fetched) == len(set(fetched))  # nothing fetched twice
    assert run(collections=[{"name": "a.a"}], dependencies=False) == [("a.a", "1.0.0"), ("a.a", "2.0.0")]
