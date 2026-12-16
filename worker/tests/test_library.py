# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Library's jobs (docs: design/library.md): their specs, the import script on real collection and role
tarballs, syncing roles, and the import in the management EE without network (skipped without podman and the
image)."""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path

import pytest

from glodrik_worker import containers, library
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
        sync_spec(kind="svn"),
        sync_spec(url="git@git.example.com:roles/web.git"),  # a Galaxy server is reached by http(s)
        sync_spec(kind="git", url="git@git.example.com:roles/web.git", git_credential={"kind": "galaxy"}),
    ):
        with pytest.raises(SpecError):
            parse_any(bad)


def test_git_source_environment(tmp_path):
    """A git source reaches its repository as a project sync does: the credential in the job's secrets with git's
    askpass, the SSH key for git's ssh (its passphrase for the playbook to remove), the proxy and CAs through
    GIT_CONFIG_*; the secrets are masked."""
    spec = parse_any(
        sync_spec(
            kind="git",
            url="git@git.example.com:roles/web.git",
            token=None,
            collections=[],
            roles=[{"name": "acme.web"}],
            git_credential={
                "kind": "scm",
                "username": "git",
                "ssh_private_key": "-----BEGIN OPENSSH PRIVATE KEY-----\nabc\n-----END OPENSSH PRIVATE KEY-----",
                "ssh_key_passphrase": "s3cret",
            },
            proxy={"url": "http://proxy:3128", "username": None, "password": None},
            ca_certificates="-----BEGIN CERTIFICATE-----\nx\n-----END CERTIFICATE-----",
        )
    )
    assert isinstance(spec, LibrarySyncSpec) and spec.kind == "git" and "s3cret" in spec.secrets()
    eedir = tmp_path / "ee"
    library.render(eedir, "sync", {"glodrik_ca": True})
    env = library.git_environment(spec, eedir)
    assert env["GIT_ASKPASS"] == "/runner/bin/askpass" and env["GIT_TERMINAL_PROMPT"] == "0"
    assert env["GIT_SSH_COMMAND"].endswith("-o IdentitiesOnly=yes -i /runner/secrets/key")
    config = {env[f"GIT_CONFIG_KEY_{i}"]: env[f"GIT_CONFIG_VALUE_{i}"] for i in range(int(env["GIT_CONFIG_COUNT"]))}
    assert config == {"http.proxy": "http://proxy:3128", "http.sslCAInfo": "/runner/files/ca-bundle.pem"}
    assert (eedir / "secrets" / "key").read_text().endswith("PRIVATE KEY-----\n")
    assert (eedir / "secrets" / "passphrase").read_text() == "s3cret"
    assert (eedir / "bin" / "askpass").stat().st_mode & 0o100
    extra = json.loads((eedir / "env" / "extravars").read_text())
    assert extra["glodrik_key_passphrase"] is True and extra["glodrik_ca"] is True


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
    "roles/web/README.md": "# web\n\nServes pages.\n",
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
    assert first["docs"]["role"]["web"] == {"readme": "# web\n\nServes pages.\n"}  # a role's README, no specs
    assert (
        json.loads((out / "1.json").read_text())["error"] == "Manifest doesn't match the files: README.md was changed"
    )
    assert json.loads((out / "2.json").read_text())["error"].startswith("Namespace doesn't match")
    assert json.loads((out / "status.json").read_text())["ok"] is False
    assert "Imported acme.tools 1.2.0" in r.stdout
    # Each import's log in one piece, also with several at once.
    assert "Importing acme.tools 1.2.0\n  MANIFEST.json matches\n  every file matches FILES.json" in r.stdout


def _have_ee() -> bool:
    if not shutil.which(containers.podman()):
        return False
    return subprocess.run([containers.podman(), "image", "exists", EE], capture_output=True).returncode == 0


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


def _galaxy(versions: dict[str, bytes], refused: bool = False):
    """A Galaxy server for the EE on this machine (host.containers.internal): one collection, acme.tools, in
    these versions; refused: every download answers 404."""
    import http.server
    import threading

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, body: bytes, kind: str = "application/json") -> None:
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = self.path.split("?")[0]
            if path == "/api/":
                return self.send(json.dumps({"available_versions": {"v3": "v3/"}}).encode())
            if path == "/api/v3/collections/acme/tools/versions/":
                return self.send(json.dumps({"data": [{"version": v} for v in versions], "links": {}}).encode())
            for v, body in versions.items():
                if path == f"/api/v3/collections/acme/tools/versions/{v}/":
                    detail = {
                        "download_url": f"/dl/acme-tools-{v}.tar.gz",
                        "artifact": {"sha256": hashlib.sha256(body).hexdigest(), "size": len(body)},
                        "metadata": {"dependencies": {}},
                    }
                    return self.send(json.dumps(detail).encode())
                if path == f"/dl/acme-tools-{v}.tar.gz" and not refused:
                    return self.send(body, "application/gzip")
            self.send_response(404)
            self.end_headers()

    server = http.server.ThreadingHTTPServer(("0.0.0.0", 0), Handler)  # noqa: S104 - the EE comes from outside
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.mark.skipif(not _have_ee(), reason=f"needs podman and {EE} (dev/dev.py app builds it)")
def test_sync_in_the_management_ee(tmp_path, monkeypatch):
    """A sync as the worker runs it: the listing, then batch after batch downloaded, imported and sent, each
    batch's files gone before the next; the runs' events in order."""
    monkeypatch.setenv("GLODRIK_MANAGEMENT_EE", EE)
    monkeypatch.setattr(library, "BATCH_VERSIONS", 2)
    bodies = {}
    for v in ("1.0.0", "1.1.0", "1.2.0"):
        bodies[v] = tarball(tmp_path / f"{v}.tar.gz", FILES, version=v).read_bytes()
    server = _galaxy(bodies)
    try:
        url = f"http://host.containers.internal:{server.server_address[1]}/"
        spec = parse_any(sync_spec(url=url, token=None, collections=[{"name": "acme.tools"}]) | {"have": {}})
        jobdir = tmp_path / "job"
        jobdir.mkdir()
        sent: list[str] = []
        held: list[int] = []

        def send(sha, path):
            assert hashlib.sha256(path.read_bytes()).hexdigest() == sha
            sent.append(sha)
            held.append(len([d for d in jobdir.iterdir() if d.name.startswith(("download-", "import-"))]))

        reported: list[dict] = []

        def report(versions):
            assert all(v["sha256"] in sent for v in versions)  # after their tarballs
            reported.extend(versions)

        events: list[dict] = []
        done = library.run_sync(spec, jobdir, 1000, send, report, on_event=events.append, canceled=lambda: False)
    finally:
        server.shutdown()
    assert done.status == "successful" and done.error is None, done
    assert done.result is not None and done.result["versions"] == []  # reported as they went
    got = sorted((v["version"], v["import"]["ok"], "file" in v) for v in reported)
    assert got == [("1.0.0", True, False), ("1.1.0", True, False), ("1.2.0", True, False)]
    assert sorted(sent) == sorted(hashlib.sha256(b).hexdigest() for b in bodies.values())
    assert held == [2, 2, 2]  # a batch's download and import directories, none of the batch before
    assert sorted(d.name for d in jobdir.iterdir() if d.is_dir()) == ["plan"]
    said = [e["stdout"] for e in events if e.get("stdout", "").startswith("Sent ")]
    assert said == ["Sent 2 versions to the Library", "Sent 1 version to the Library"]
    counters = [e["counter"] for e in events]
    assert counters == sorted(counters) and len(counters) == len(set(counters))


@pytest.mark.skipif(not _have_ee(), reason=f"needs podman and {EE} (dev/dev.py app builds it)")
def test_sync_that_brings_nothing_fails(tmp_path, monkeypatch):
    """New versions, but none could be downloaded: the sync fails, each version's reason among the warnings."""
    monkeypatch.setenv("GLODRIK_MANAGEMENT_EE", EE)
    bodies = {v: tarball(tmp_path / f"{v}.tar.gz", FILES, version=v).read_bytes() for v in ("1.0.0", "1.1.0")}
    server = _galaxy(bodies, refused=True)
    try:
        url = f"http://host.containers.internal:{server.server_address[1]}/"
        spec = parse_any(sync_spec(url=url, token=None, collections=[{"name": "acme.tools"}]) | {"have": {}})
        jobdir = tmp_path / "job"
        jobdir.mkdir()
        done = library.run_sync(spec, jobdir, 1000, lambda sha, path: None, lambda versions: None)
    finally:
        server.shutdown()
    assert done.status == "failed"
    assert done.error == "None of the 2 new versions could be downloaded and imported (see the warnings)"
    assert sorted(done.warnings) == [f"acme.tools {v}: HTTP Error 404: Not Found" for v in ("1.0.0", "1.1.0")]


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

        def discover(self, need=("v3",)):
            self.url = "https://galaxy.test/api/"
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


def test_sync_names_what_the_filters_no_longer_pick(tmp_path, monkeypatch):
    """What this source brought and the server still lists, but the filters no longer pick (requires_ansible,
    the latest count), is named for removal; versions gone upstream, versions a dependency still needs and
    collections it only brought as dependencies stay."""
    sync = _sync_script()
    listed = {
        "a.a": [("3.0.0", ">=2.17"), ("2.0.0", ">=2.15"), ("1.0.0", ">=2.15")],
        "b.b": [("2.0.0", ">=2.17"), ("1.0.0", ">=2.15")],
        "d.d": [("1.0.0", ">=2.15")],
    }
    deps = {("a.a", "2.0.0"): {"b.b": ">=1.0.0"}}

    class Fake:
        def __init__(self, src):
            self.src = src

        def discover(self, need=("v3",)):
            self.url = "https://galaxy.test/api/"

        def versions(self, fqcn):
            return [{"version": v, "requires_ansible": r} for v, r in listed[fqcn]]

        def version(self, fqcn, version):
            return {"metadata": {"dependencies": deps.get((fqcn, version), {})}, "download_url": f"{fqcn}-{version}"}

        def role(self, fqrn):
            return {"id": 1, "summary_fields": {"dependencies": []}}

        def role_versions(self, role):
            return [{"name": n, "download_url": f"https://galaxy.test/{n}"} for n in ("1.0", "1.1", "1.2")]

    def download(server, detail, dest, elsewhere=False):
        dest.write_bytes(detail["download_url"].encode())
        return hashlib.sha256(dest.read_bytes()).hexdigest(), dest.stat().st_size

    monkeypatch.setattr(sync, "Server", Fake)
    monkeypatch.setattr(sync, "download", download)
    out = tmp_path / "out"
    out.mkdir()
    src = {
        "url": "https://galaxy.test/",
        "collections": [{"name": "a.a"}],
        "roles": [{"name": "acme.web"}],
        "ansible_version": "2.16",
        "latest_count": 2,
        "have": {"a.a": ["3.0.0", "1.0.0", "0.9.0"], "b.b": ["2.0.0"], "d.d": ["1.0.0"]},
        "synced": {
            "a.a": {"3.0.0": ">=2.17", "1.0.0": ">=2.15", "0.9.0": None},
            "b.b": {"2.0.0": ">=2.17"},
            "d.d": {"1.0.0": ">=2.15"},
        },
        "have_roles": {"acme.web": ["1.0", "1.1", "1.2"]},
        "synced_roles": {"acme.web": {"1.0": None, "1.1": None, "1.2": None}},
    }
    (out / "source.json").write_text(json.dumps(src))
    monkeypatch.setattr(sys, "argv", ["library_sync.py", str(out / "source.json"), str(out)])
    assert sync.main() == 0
    done = json.loads((out / "sync.json").read_text())
    assert sorted((d["name"], d["version"]) for d in done["versions"]) == [("a.a", "2.0.0"), ("b.b", "1.0.0")]
    # a.a 3.0.0 needs ansible-core 2.17; 0.9.0 is gone upstream; b.b and d.d were only dependencies.
    assert sorted((r["kind"], r["name"], r["version"]) for r in done["remove"]) == [
        ("collection", "a.a", "3.0.0"),
        ("role", "acme.web", "1.0"),
    ]


def test_parse_role_specs():
    s = parse_any(import_spec(kind="role", namespace="linux-system-roles", name="network", version="v1.2"))
    assert isinstance(s, LibraryImportSpec) and (s.content, s.namespace, s.version) == (
        "role",
        "linux-system-roles",
        "v1.2",
    )
    y = parse_any(
        {
            **sync_spec(roles=[{"name": "geerlingguy.docker", "version": "7.4.1"}, {"name": "linux-system-roles"}]),
            "have_roles": {"geerlingguy.docker": ["7.4.0"]},
            "synced_roles": {"geerlingguy.docker": {"7.4.0": None}},
        }
    )
    assert isinstance(y, LibrarySyncSpec)
    assert y.roles[1] == {"name": "linux-system-roles", "version": None, "path": None}
    assert y.have_roles == {"geerlingguy.docker": ["7.4.0"]} and y.synced_roles == {
        "geerlingguy.docker": {"7.4.0": None}
    }
    for bad in (
        import_spec(kind="playbook"),
        import_spec(kind="role", name="a.b"),
        sync_spec(roles=[{"name": "a.b.c"}]),
        sync_spec(roles=[{"name": "a.b", "version": ">=1"}]),
        sync_spec(roles=[{"name": "a.b", "path": "../x"}]),
        sync_spec(git_mode="head"),
        sync_spec(git_branch="-x"),
        {**sync_spec(), "git_seen": {"1.0": {"commit": "x"}}},
        {**sync_spec(), "have_roles": {"a.b": "1.0"}},
        {**sync_spec(), "synced": {"a.b": ["1.0.0"]}},
        {**sync_spec(), "synced_roles": {"a.b": {"1.0": 2}}},
    ):
        with pytest.raises(SpecError):
            parse_any(bad)


def role_tarball(path: Path, files: dict[str, str], top: str = "", links: dict[str, str] | None = None) -> Path:
    with tarfile.open(path, "w:gz") as tar:
        for n, text in files.items():
            data = text.encode()
            info = tarfile.TarInfo(f"{top}/{n}" if top else n)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        for n, target in (links or {}).items():
            info = tarfile.TarInfo(f"{top}/{n}" if top else n)
            info.type, info.linkname = tarfile.SYMTYPE, target
            tar.addfile(info)
    return path


ROLE = {
    "meta/main.yml": (
        "galaxy_info:\n  description: Web server\n  min_ansible_version: '2.15'\n  galaxy_tags: [web]\n"
        "dependencies:\n  - acme.common\n  - {role: acme.tls, version: 1.0.0}\n  - src: acme.db\n"
    ),
    "meta/argument_specs.yml": "argument_specs:\n  main:\n    short_description: Install it\n",
    "tasks/main.yml": "- ansible.builtin.debug: {}\n",
    "README.md": "# nginx\n",
}


def test_import_script_roles(tmp_path):
    good = role_tarball(tmp_path / "good.tar.gz", ROLE, top="ansible-role-nginx-1.0.0")
    flat = role_tarball(tmp_path / "flat.tar.gz", {**ROLE, "meta/main.yml": "galaxy_info: [broken\n"})
    none = role_tarball(tmp_path / "none.tar.gz", {"tasks/main.yml": "- debug: {}\n"})
    link = role_tarball(tmp_path / "link.tar.gz", ROLE, top="nginx", links={"files/key": "/etc/ssl/key.pem"})
    jobs = [
        {"file": str(p), "namespace": "acme", "name": "nginx", "version": "1.0.0", "kind": "role"}
        for p in (good, flat, none, link)
    ]
    (tmp_path / "jobs.json").write_text(json.dumps(jobs))
    out = tmp_path / "out"
    out.mkdir()
    r = subprocess.run(
        [sys.executable, str(SCRIPTS / "library_import.py"), str(tmp_path / "jobs.json"), str(out)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert r.returncode == 0, r.stderr
    first = json.loads((out / "0.json").read_text())
    assert first["ok"] and first["readme"] == "# nginx\n" and first["requires_ansible"] == ">=2.15"
    assert first["manifest"] == {"description": "Web server", "min_ansible_version": "2.15", "galaxy_tags": ["web"]}
    assert first["dependencies"] == {"acme.common": "*", "acme.tls": "1.0.0", "acme.db": "*"}
    assert first["contents"] == [{"content_type": "role", "name": "nginx", "description": "Web server"}]
    assert first["docs"]["role"]["nginx"]["argument_specs"]["main"]["short_description"] == "Install it"
    assert "readme" not in first["docs"]["role"]["nginx"]  # a standalone role's README is the version's
    second = json.loads((out / "1.json").read_text())
    assert second["ok"] and second["warnings"][0].startswith("meta/main.yml doesn't parse")
    assert json.loads((out / "2.json").read_text())["error"] == "Not a role: meta/main.yml is missing"
    assert json.loads((out / "3.json").read_text())["error"] == (
        "Links must stay inside the tarball: nginx/files/key points to /etc/ssl/key.pem"
    )
    assert "Imported the role acme.nginx 1.0.0" in r.stdout


def test_sync_roles(tmp_path, monkeypatch):
    """Roles by name and by namespace, a tag or the newest by the filters, a dependency once; the archive from the
    version's download_url or GitHub's, downloaded in a batch without the token on GitHub."""
    sync = _sync_script()
    roles = {
        "acme.web": {"id": 1, "github_user": "acme", "github_repo": "ansible-role-web", "deps": ["acme.base"]},
        "acme.base": {"id": 2, "github_user": "acme", "github_repo": "ansible-role-base", "deps": ["acme.web"]},
        "acme.db": {"id": 3, "deps": []},
    }
    versions = {1: ["1.9.0", "v1.10.0", "2.0.0-rc1"], 2: ["1.0", "1.1"], 3: ["0.1.0"]}
    urls: list[str] = []

    class Fake:
        def __init__(self, src):
            self.src = src
            self.url = "https://galaxy.test/"

        def discover(self, need=("v3",)):
            assert need == ("v1",)

        def role(self, fqrn):
            r = roles.get(fqrn)
            return None if r is None else {**r, "summary_fields": {"dependencies": r["deps"]}}

        def roles_of(self, ns):
            return sorted(n for n in roles if n.startswith(f"{ns}."))

        def role_versions(self, role):
            return [
                {"name": v, **({"download_url": f"https://galaxy.test/dl/{v}"} if role["id"] == 3 else {})}
                for v in versions[role["id"]]
            ]

    def download(server, detail, dest, elsewhere=False):
        assert elsewhere
        urls.append(detail["download_url"])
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
        done = json.loads((out / "sync.json").read_text())
        assert all(d["kind"] == "role" for d in done["versions"])
        (out / "batch.json").write_text(json.dumps(done["versions"]))
        monkeypatch.setattr(
            sys, "argv", ["library_sync.py", str(out / "source.json"), str(out), "2", str(out / "batch.json")]
        )
        assert sync.main() == 0
        fetched = json.loads((out / "fetch.json").read_text())
        assert [(d["name"], d["version"]) for d in fetched["versions"]] == [
            (d["name"], d["version"]) for d in done["versions"]
        ]
        assert all("url" not in d and (out / "files" / d["file"]).exists() for d in fetched["versions"])
        return sorted((d["name"], d["version"]) for d in done["versions"]), done["warnings"]

    got, warnings = run(roles=[{"name": "acme.web", "version": "v1.10.0"}, {"name": "acme.gone"}])
    assert got == [("acme.base", "1.1"), ("acme.web", "v1.10.0")] and warnings == ["role acme.gone: not found"]
    assert "https://github.com/acme/ansible-role-web/archive/v1.10.0.tar.gz" in urls
    got, _ = run(roles=[{"name": "acme"}], latest_count=1, dependencies=False)
    assert got == [("acme.base", "1.1"), ("acme.db", "0.1.0"), ("acme.web", "2.0.0-rc1")]
    assert "https://galaxy.test/dl/0.1.0" in urls
    got, _ = run(roles=[{"name": "acme.web"}], have_roles={"acme.web": ["1.9.0", "2.0.0-rc1"], "acme.base": ["1.0"]})
    assert got == [("acme.web", "v1.10.0")]  # the dependency acme.base is there already


def _git_repo(path):
    path.mkdir()

    def git(*args):
        return subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True, text=True).stdout

    git("init", "--quiet", "-b", "main")
    git("config", "user.email", "ci@example.com")
    git("config", "user.name", "CI")
    return git


def _git_sync(sync, tmp_path, monkeypatch, url, **src):
    out = tmp_path / f"out{len(list(tmp_path.iterdir()))}"
    out.mkdir()
    (out / "source.json").write_text(json.dumps({"kind": "git", "url": str(url), **src}))
    monkeypatch.setattr(sys, "argv", ["library_sync.py", str(out / "source.json"), str(out)])
    rc = sync.main()
    done = json.loads((out / "sync.json").read_text()) if (out / "sync.json").exists() else None
    return rc, out, done


def test_sync_git_tags(tmp_path, monkeypatch):
    """A repository with one role at its top: its tags are the versions, picked by the filters (pre-releases only
    when asked); each new one is packed alone with the role's name as the top directory, without what isn't
    committed. Tags the filters drop are named for removal, and a repository git can't read fails the sync with
    git's reason."""
    sync = _sync_script()
    repo = tmp_path / "repo"
    git = _git_repo(repo)
    for i, tag in enumerate(("v1.0.0", "v1.1.0", "v2.0.0", "v3.0.0-rc.1")):
        (repo / "meta").mkdir(exist_ok=True)
        (repo / "meta" / "main.yml").write_text(f"galaxy_info:\n  description: release {i}\n")
        git("add", "meta")
        git("commit", "--quiet", "-m", tag)
        git("tag", "-a", tag, "-m", tag) if i else git("tag", tag)
    (repo / ".ansible").mkdir()
    (repo / ".ansible" / "cache").write_text("local")
    roles = [{"name": "acme.firewall"}]

    rc, out, done = _git_sync(
        sync,
        tmp_path,
        monkeypatch,
        repo,
        roles=roles,
        latest_count=2,
        have_roles={"acme.firewall": ["v2.0.0"]},
        synced_roles={"acme.firewall": {"v1.0.0": None}, "other.role": {"v1.0.0": None}},
    )
    assert rc == 0 and [(d["name"], d["version"]) for d in done["versions"]] == [("acme.firewall", "v1.1.0")]
    assert done["remove"] == [{"kind": "role", "name": "acme.firewall", "version": "v1.0.0"}]
    assert set(done["seen"]) == {"v2.0.0", "v1.1.0"}
    assert done["seen"]["v1.1.0"]["roles"] == ["acme.firewall"]
    with tarfile.open(out / "files" / done["versions"][0]["file"]) as tar:
        assert tar.getnames() == ["firewall", "firewall/meta", "firewall/meta/main.yml"]
        assert tar.extractfile("firewall/meta/main.yml").read() == b"galaxy_info:\n  description: release 1\n"
    assert (
        hashlib.sha256((out / "files" / done["versions"][0]["file"]).read_bytes()).hexdigest()
        == done["versions"][0]["sha256"]
    )
    assert not (out / "git").exists() or not any((out / "git").iterdir())

    # Seen before and in the Library: not fetched again, still seen.
    rc, _, again = _git_sync(
        sync,
        tmp_path,
        monkeypatch,
        repo,
        roles=roles,
        latest_count=2,
        have_roles={"acme.firewall": ["v2.0.0", "v1.1.0"]},
        git_seen=done["seen"],
    )
    assert rc == 0 and again["versions"] == [] and again["seen"] == done["seen"]

    rc, _, pre = _git_sync(sync, tmp_path, monkeypatch, repo, roles=roles, prereleases=True, latest_count=1)
    assert [d["version"] for d in pre["versions"]] == ["v3.0.0-rc.1"]

    rc, _, none = _git_sync(sync, tmp_path, monkeypatch, repo, roles=roles, git_tag="v9")
    assert rc == 0 and none["warnings"] == ["tag v9: no such tag"]

    rc, out, done = _git_sync(sync, tmp_path, monkeypatch, tmp_path / "missing", roles=roles)
    assert rc == 1 and done is None


def test_sync_git_roles_folder(tmp_path, monkeypatch):
    """Several roles in roles/: a tag is every role's version. A namespace alone takes each directory that is a
    role (has meta/main.yml, as ansible-galaxy needs); a role in another directory has its path; a role a tag
    doesn't have yet is left out of it, and that tag isn't fetched again for it; a role no tag has is a
    warning."""
    sync = _sync_script()
    repo = tmp_path / "repo"
    git = _git_repo(repo)
    for role in ("nginx", "ssh"):
        (repo / "roles" / role / "meta").mkdir(parents=True)
        (repo / "roles" / role / "meta" / "main.yml").write_text(f"galaxy_info: {{description: {role}}}\n")
    (repo / "roles" / "README.md").write_text("not a role")
    (repo / "roles" / "tasks-only" / "tasks").mkdir(parents=True)
    (repo / "roles" / "tasks-only" / "tasks" / "main.yml").write_text("- name: no meta/main.yml\n")
    git("add", ".")
    git("commit", "--quiet", "-m", "one")
    git("tag", "1.0.0")
    (repo / "extra" / "fw" / "meta").mkdir(parents=True)
    (repo / "extra" / "fw" / "meta" / "main.yml").write_text("galaxy_info: {}\n")
    git("add", ".")
    git("commit", "--quiet", "-m", "two")
    git("tag", "1.1.0")
    roles = [{"name": "acme"}, {"name": "infra.firewall", "path": "extra/fw"}, {"name": "infra.gone"}]

    rc, out, done = _git_sync(sync, tmp_path, monkeypatch, repo, roles=roles, have_roles={"acme.ssh": ["1.0.0"]})
    assert rc == 0
    assert done["warnings"] == ["role infra.gone: not in roles/gone or the top (a role has meta/main.yml)"]
    assert sorted((d["name"], d["version"]) for d in done["versions"]) == [
        ("acme.nginx", "1.0.0"),
        ("acme.nginx", "1.1.0"),
        ("acme.ssh", "1.1.0"),
        ("infra.firewall", "1.1.0"),
    ]
    assert done["seen"]["1.0.0"]["roles"] == ["acme.nginx", "acme.ssh"]
    assert done["seen"]["1.1.0"]["roles"] == ["acme.nginx", "acme.ssh", "infra.firewall"]
    fw = next(d for d in done["versions"] if d["name"] == "infra.firewall")
    with tarfile.open(out / "files" / fw["file"]) as tar:
        assert tar.getnames() == ["firewall", "firewall/meta", "firewall/meta/main.yml"]

    have = {d["name"]: [] for d in done["versions"]}
    for d in done["versions"]:
        have[d["name"]].append(d["version"])
    have["acme.ssh"].append("1.0.0")
    rc, _, again = _git_sync(sync, tmp_path, monkeypatch, repo, roles=roles, have_roles=have, git_seen=done["seen"])
    assert rc == 0 and again["versions"] == [] and again["seen"] == done["seen"]


def test_sync_git_branch(tmp_path, monkeypatch):
    """Versions from a branch: its head's commit, 0.0.0+<date>.<time>.<commit>; the same head again fetches
    nothing; the latest filter removes this source's older branch versions, never its tags'."""
    sync = _sync_script()
    repo = tmp_path / "repo"
    git = _git_repo(repo)
    (repo / "meta").mkdir()
    (repo / "meta" / "main.yml").write_text("galaxy_info: {}\n")
    git("add", ".")
    git("commit", "--quiet", "-m", "one", "--date", "2026-12-08T14:30:12Z")
    git("checkout", "--quiet", "-b", "dev")
    roles = [{"name": "acme.web"}]
    commit = git("rev-parse", "HEAD").strip()

    rc, _, done = _git_sync(sync, tmp_path, monkeypatch, repo, roles=roles, git_mode="branch", git_branch="main")
    stamp = time.strftime("%Y%m%d.%H%M%S", time.gmtime(int(git("show", "-s", "--format=%ct", "HEAD"))))
    version = f"0.0.0+{stamp}.{commit[:7]}"
    assert rc == 0 and [(d["name"], d["version"]) for d in done["versions"]] == [("acme.web", version)]
    assert done["seen"] == {version: {"commit": commit, "roles": ["acme.web"]}}

    old = "0.0.0+20261201.101010.abcdef0"
    rc, _, again = _git_sync(
        sync,
        tmp_path,
        monkeypatch,
        repo,
        roles=roles,
        git_mode="branch",
        latest_count=1,
        have_roles={"acme.web": [version, old, "1.0.0"]},
        synced_roles={"acme.web": {version: None, old: None, "1.0.0": None}},
        git_seen=done["seen"],
    )
    assert rc == 0 and again["versions"] == [] and again["seen"] == done["seen"]  # the default branch: main
    assert again["remove"] == [{"kind": "role", "name": "acme.web", "version": old}]

    rc, _, missing = _git_sync(sync, tmp_path, monkeypatch, repo, roles=roles, git_mode="branch", git_branch="nope")
    assert rc == 1 and missing is None


def test_sync_plans_then_downloads_in_batches(tmp_path, monkeypatch):
    """The sync lists what's new without downloading it: the server's URL, SHA-256 and size; a batch is downloaded
    later and checked against the server's SHA-256, a failed one is a warning."""
    sync = _sync_script()
    good = b"tarball"

    class Fake:
        def __init__(self, src):
            self.url = "https://galaxy.test/"

        def discover(self, need=("v3",)):
            self.api = "https://galaxy.test/api/v3/"

        def versions(self, fqcn):
            return [{"version": "1.0.0"}, {"version": "2.0.0"}]

        def version(self, fqcn, version):
            return {
                "metadata": {"dependencies": {}},
                "download_url": f"/dl/{version}",
                "artifact": {"sha256": hashlib.sha256(good).hexdigest(), "size": 7},
            }

    def download(server, detail, dest, elsewhere=False):
        assert not elsewhere
        body = good if detail["download_url"].endswith("2.0.0") else b"tampered"
        dest.write_bytes(body)
        if hashlib.sha256(body).hexdigest() != detail["artifact"]["sha256"]:
            raise ValueError("the download doesn't match the server's SHA-256")
        return hashlib.sha256(body).hexdigest(), len(body)

    monkeypatch.setattr(sync, "Server", Fake)
    monkeypatch.setattr(sync, "download", download)
    out = tmp_path / "out"
    out.mkdir()
    (out / "source.json").write_text(json.dumps({"url": "https://galaxy.test/", "collections": [{"name": "a.a"}]}))
    monkeypatch.setattr(sys, "argv", ["library_sync.py", str(out / "source.json"), str(out)])
    assert sync.main() == 0
    planned = json.loads((out / "sync.json").read_text())["versions"]
    assert [(v["version"], v["url"], v["size"]) for v in planned] == [
        ("2.0.0", "https://galaxy.test/dl/2.0.0", 7),
        ("1.0.0", "https://galaxy.test/dl/1.0.0", 7),
    ]
    assert not list((out / "files").iterdir())
    (out / "batch.json").write_text(json.dumps(planned))
    monkeypatch.setattr(
        sys, "argv", ["library_sync.py", str(out / "source.json"), str(out), "2", str(out / "batch.json")]
    )
    assert sync.main() == 0
    fetched = json.loads((out / "fetch.json").read_text())
    assert [(v["version"], v["sha256"], v["size"]) for v in fetched["versions"]] == [
        ("2.0.0", hashlib.sha256(good).hexdigest(), 7)
    ]
    assert fetched["warnings"] == ["a.a 1.0.0: the download doesn't match the server's SHA-256"]
    assert sorted(f.name for f in (out / "files").iterdir()) == ["a-a-2.0.0.tar.gz"]


def test_sync_batches():
    """At most BATCH_BYTES by the server's sizes and BATCH_VERSIONS versions, in order; a version larger than a
    batch is a batch of its own."""
    mb = 1024 * 1024
    planned = [{"name": f"v{i}", "size": s * mb} for i, s in enumerate([100, 100, 100, 300, 0, 10])]
    got = [[v["name"] for v in b] for b in library.batches(planned)]
    assert got == [["v0", "v1"], ["v2"], ["v3"], ["v4", "v5"]]
    many = [{"name": str(i), "size": 0} for i in range(library.BATCH_VERSIONS + 1)]
    assert [len(b) for b in library.batches(many)] == [library.BATCH_VERSIONS, 1]
    assert library.batches([]) == []


def test_sync_events_follow_each_other():
    """Each run's event counters follow the last run's, so the job's output stays in order."""
    seen: list[int] = []
    relay = library._Relay(lambda ev: seen.append(ev["counter"]))
    for c in (1, 2, 3):
        relay({"counter": c})
    relay.next()
    for c in (1, 2):
        relay({"counter": c})
    relay.next()
    relay({"counter": 1})
    assert seen == [1, 2, 3, 4, 5, 6]


def test_sync_token_stays_with_the_server(monkeypatch):
    """A role's archive on GitHub doesn't get the remote source's token; the server's own URLs do."""
    sync = _sync_script()
    sent: list[tuple[str, str | None]] = []

    class Answer:
        def read(self):
            return b"{}"

    class Opener:
        def open(self, req, timeout=None):
            sent.append((req.full_url, req.get_header("Authorization")))
            return Answer()

    server = sync.Server({"url": "https://galaxy.test/", "token": "t0k"})
    server.opener = Opener()
    server.get("https://github.com/acme/r/archive/1.0.tar.gz", raw=True, elsewhere=True)
    server.get("https://galaxy.test/dl/1.0", raw=True, elsewhere=True)
    server.get("api/v1/roles/")
    assert sent == [
        ("https://github.com/acme/r/archive/1.0.tar.gz", None),
        ("https://galaxy.test/dl/1.0", "Token t0k"),
        ("https://galaxy.test/api/v1/roles/", "Token t0k"),
    ]


def test_sync_token_not_through_redirects_elsewhere():
    """A download the server redirects to another host (Automation Hub to its storage) goes there without the
    token; a redirect on the same host keeps it."""
    import http.server
    import threading

    seen: dict[str, str | None] = {}

    class Storage(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            seen[self.path] = self.headers.get("Authorization")
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"tarball")

    storage = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Storage)

    class Hub(Storage):
        def do_GET(self):
            if self.path == "/same":
                seen["/same"] = self.headers.get("Authorization")
                return Storage.do_GET(self)
            self.send_response(302)
            where = "/same" if self.path == "/to-same" else f"http://localhost:{storage.server_address[1]}/signed"
            self.send_header("Location", where)
            self.end_headers()

    hub = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Hub)
    for s in (storage, hub):
        threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        sync = _sync_script()
        server = sync.Server({"url": f"http://127.0.0.1:{hub.server_address[1]}/", "token": "t0k"})
        assert server.get("/to-storage", raw=True).read() == b"tarball"
        assert server.get("/to-same", raw=True).read() == b"tarball"
    finally:
        storage.shutdown()
        hub.shutdown()
    assert seen == {"/signed": None, "/same": "Token t0k"}


def test_sync_fetches_changed_namespace_icons(tmp_path):
    """Only the icons of namespaces it may set, only when the server's SHA-256 differs, at most 512 KB; a failed
    one is a warning."""
    sync = _sync_script()
    icons = {"a": b"new icon", "b": b"same", "c": b"not ours", "d": b"x" * (512 * 1024 + 1)}

    class Fake:
        api = "https://galaxy.test/api/v3/"

        def pages(self, url):
            name = url.rsplit("=", 1)[1]
            return [
                {
                    "name": name,
                    "avatar_url": f"https://cdn.test/{name}",
                    "avatar_sha256": hashlib.sha256(icons[name]).hexdigest(),
                }
            ]

        def get(self, url, raw=False, elsewhere=False):
            assert raw and elsewhere
            return io.BytesIO(icons[url.rsplit("/", 1)[1]])

    (tmp_path / "files").mkdir()
    warnings: list[str] = []
    src = {"avatars": {"a": None, "b": hashlib.sha256(b"same").hexdigest(), "d": None}}
    got = sync.fetch_avatars(Fake(), src, tmp_path, {"a", "b", "c", "d"}, warnings)
    assert [(g["namespace"], g["size"]) for g in got] == [("a", 8)]
    assert (tmp_path / "files" / got[0]["file"]).read_bytes() == b"new icon"
    assert warnings == ["namespace d's icon: larger than 512 KB"]
    assert not (tmp_path / "files" / "avatar-d").exists()
