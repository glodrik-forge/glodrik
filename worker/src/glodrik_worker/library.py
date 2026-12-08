# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Library's jobs (docs: design/library.md): importing a collection's or role's version (kind
"library_import") and a remote source's sync (kind "library_sync"), from a Galaxy server or a role's git
repository (its tags, packed with git archive; git connects as for a project sync, projects.git_access).

Both run Glodrik's own playbook (playbooks/library.yml) with ansible-runner in the management EE. An import
gets the tarball from the API (GET /api/internal/jobs/{id}/library-artifact) and runs scripts/library_import.py
in a container without network: it runs ansible-doc, which reads the collection's code. A sync first runs
scripts/library_sync.py with network (the source's proxy and CAs as a project sync has them) to download what's
new, then imports the downloads in a second container without network (several at once: the worker's
GLODRIK_WORKER_LIBRARY_THREADS, serve.py), sends each tarball to the API (PUT
/api/internal/jobs/{id}/library-artifacts/{sha256}) and reports the versions with their imports. The second
run's events follow the first's in the job's output.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

from . import projects
from .jobdir import EE_ROOT
from .mask import Masker
from .projects import _write, proxy_url
from .spec import LibraryImportSpec, LibrarySyncSpec

PLAYBOOK = resources.files(__package__).joinpath("playbooks", "library.yml")
SCRIPTS = ("library_import.py", "library_sync.py")
PLAYBOOK_NAME = "glodrik-library.yml"
MAX_RESULT = 32 * 1024 * 1024
DOWNLOADS = (4, 8)  # threads for downloads: at least (they wait on the network), at most (kind to the server)
# git's ssh for a git source, as the project sync's (playbooks/sync.yml): no prompts, no host key checks.
SSH_COMMAND = (
    "ssh -o BatchMode=yes -o UserKnownHostsFile=/dev/null -o GlobalKnownHostsFile=/dev/null -o StrictHostKeyChecking=no"
)


@dataclass
class LibraryResult:
    rc: int
    status: str
    ee_digest: str | None
    result: dict | None = None  # what the API's lifecycle applies (library_jobs.py)
    error: str | None = None
    warnings: list[str] = field(default_factory=list)


def render(eedir: Path, stage: str, extravars: dict) -> None:
    eedir.mkdir(mode=0o700)
    for sub in ("env", "bin", "secrets", "files", "out", "project"):
        (eedir / sub).mkdir(mode=0o700)
    _write(eedir / "bin" / PLAYBOOK_NAME, PLAYBOOK.read_text())
    for name in SCRIPTS:
        _write(eedir / "bin" / name, resources.files(__package__).joinpath("scripts", name).read_text())
    if not (eedir / "secrets" / "environment.json").exists():
        _write(eedir / "secrets" / "environment.json", "{}")
    _write(eedir / "env" / "extravars", json.dumps({"glodrik_stage": stage, **extravars}))
    _write(
        eedir / "env" / "envvars",
        json.dumps({"ANSIBLE_FORCE_COLOR": "0", "ANSIBLE_LOCALHOST_WARNING": "False", "GLODRIK_JOB": "1"}),
    )


def command(job_id: str, eedir: Path, ee_uid: int, name: str, network: bool, proxy_direct: bool = False) -> list[str]:
    isolation = [] if network else ["--network", "none"]
    direct = ["--http-proxy=false"] if proxy_direct or not network else []
    return [
        projects.podman(),
        "run",
        "--rm",
        "--name",
        name,
        "--pull=never",
        *isolation,
        *direct,
        "--userns",
        f"keep-id:uid={ee_uid},gid={ee_uid}",
        "-v",
        f"{eedir}:{EE_ROOT}:Z",
        projects.management_ee(),
        "ansible-runner",
        "run",
        EE_ROOT,
        "--ident",
        job_id,
        "--playbook",
        f"{EE_ROOT}/bin/{PLAYBOOK_NAME}",
    ]


def _run(
    job_id: str,
    eedir: Path,
    cmd: list[str],
    name: str,
    timeout: int,
    on_event,
    masker: Masker,
    canceled,
    stream,
) -> tuple[str, int, list[dict], str | None]:
    """ansible-runner in the EE: (status, rc, events, the stopper's error)."""
    from .runner import EventFollower, Stopper, _copy_masked

    follower = EventFollower(eedir / "artifacts" / job_id / "job_events", on_event, masker)
    stopper = Stopper(name, timeout, canceled, grace=5)
    if stopper.asked():
        return "canceled", 1, [], None
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE if stream is not None else subprocess.DEVNULL,
        stderr=subprocess.STDOUT,
        text=stream is not None,
    )
    if stream is not None:
        import threading

        threading.Thread(target=_copy_masked, args=(proc.stdout, stream, masker), daemon=True).start()
    try:
        while proc.poll() is None:
            follower.poll()
            stopper.check()
            projects.proc_wait(proc)
    finally:
        if proc.poll() is None:
            proc.kill()
    follower.poll()
    artifacts = eedir / "artifacts" / job_id
    status = (artifacts / "status").read_text().strip() if (artifacts / "status").exists() else "error"
    rc = int((artifacts / "rc").read_text().strip()) if (artifacts / "rc").exists() else proc.returncode or 1
    error = None
    if stopper.reason is not None:
        status, rc = stopper.status(status, rc)
        error = stopper.error(timeout)
    return status, rc, follower.events, error


def _failed_reason(events: list[dict]) -> str | None:
    for ev in events:
        if ev.get("event") != "runner_on_failed":
            continue
        res = (ev.get("event_data") or {}).get("res") or {}
        lines = [x for x in (res.get("stdout_lines") or []) if x.startswith("Failed: ")]
        if lines:
            return lines[-1].removeprefix("Failed: ")[:500]
        text = str(res.get("msg") or res.get("stderr") or "").strip().splitlines()
        return text[-1][:500] if text else None
    return None


def _imports(eedir: Path, entries: list[dict]) -> list[dict]:
    out = []
    for i, _ in enumerate(entries):
        path = eedir / "out" / f"{i}.json"
        try:
            if path.stat().st_size > MAX_RESULT:
                out.append({"ok": False, "error": "The import's result is too large"})
                continue
            out.append(json.loads(path.read_text()))
        except OSError, ValueError:
            out.append({"ok": False, "error": "The import wrote no result"})
    return out


def run_import(
    spec: LibraryImportSpec,
    jobdir: Path,
    ee_uid: int,
    fetch: Callable[[Path], None],
    stream=None,
    on_event=None,
    canceled=None,
    threads: int = 1,
) -> LibraryResult:
    """fetch(path) writes the version's tarball there."""
    from .runner import image_digest

    eedir = jobdir / "ee"
    filename = f"{spec.namespace}-{spec.name}-{spec.version}.tar.gz"
    entries = [
        {
            "file": f"{EE_ROOT}/files/{filename}",
            "namespace": spec.namespace,
            "name": spec.name,
            "version": spec.version,
            "kind": spec.content,
        }
    ]
    render(eedir, "import", {"glodrik_threads": threads})
    fetch(eedir / "files" / filename)
    _write(eedir / "files" / "imports.json", json.dumps(entries))
    name = f"glodrik-job-{spec.job_id}-library"
    try:
        status, rc, events, error = _run(
            spec.job_id,
            eedir,
            command(spec.job_id, eedir, ee_uid, name, network=False),
            name,
            spec.timeout,
            on_event,
            Masker([], spec.mask_patterns),
            canceled,
            stream,
        )
    finally:
        subprocess.run([projects.podman(), "rm", "-f", "-t", "5", name], capture_output=True)
    digest = image_digest(projects.management_ee())
    result = _imports(eedir, entries)[0]
    if error is not None:
        return LibraryResult(rc, status, digest, None, error)
    if status != "successful":
        return LibraryResult(rc, status, digest, result, result.get("error") or _failed_reason(events))
    return LibraryResult(rc, status, digest, result, warnings=result.get("warnings") or [])


def git_environment(spec: LibrarySyncSpec, eedir: Path) -> dict[str, str]:
    """A git source's: git's settings and credential as a project sync has them (the playbook's variables for the
    SSH key added to the extra vars), and git's askpass and ssh."""
    env, extra = projects.git_access(
        eedir,
        spec.git_credential,
        spec.proxy,
        spec.ca_certificates is not None,
        spec.skip_tls_verify,
        spec.proxy_direct,
    )
    extravars = eedir / "env" / "extravars"
    current = json.loads(extravars.read_text())
    extravars.unlink()
    _write(extravars, json.dumps({**current, **extra}))
    key = extra.get("glodrik_key_file")
    return {
        **env,
        "GIT_ASKPASS": f"{EE_ROOT}/bin/askpass",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_SSH_COMMAND": f"{SSH_COMMAND} -o IdentitiesOnly=yes -i {key}" if key else SSH_COMMAND,
    }


def sync_environment(spec: LibrarySyncSpec) -> dict[str, str]:
    env: dict[str, str] = {}
    if spec.proxy is not None:
        env["https_proxy"] = env["http_proxy"] = env["HTTPS_PROXY"] = env["HTTP_PROXY"] = proxy_url(spec.proxy)
    if spec.ca_certificates is not None:
        env["SSL_CERT_FILE"] = f"{EE_ROOT}/files/ca-bundle.pem"
    return env


def run_sync(
    spec: LibrarySyncSpec,
    jobdir: Path,
    ee_uid: int,
    send: Callable[[str, Path], None],
    stream=None,
    on_event=None,
    canceled=None,
    threads: int = 1,
) -> LibraryResult:
    """send(sha256, path) hands a downloaded tarball to the API. threads: versions imported at once; downloads
    and sends use at least DOWNLOADS[0] and at most DOWNLOADS[1]."""
    from .runner import image_digest

    masker = Masker(spec.secrets(), spec.mask_patterns)
    digest = image_digest(projects.management_ee())
    down = jobdir / "download"
    loading = min(max(threads, DOWNLOADS[0]), DOWNLOADS[1])
    render(down, "sync", {"glodrik_ca": spec.ca_certificates is not None, "glodrik_threads": loading})
    source = {
        k: getattr(spec, k)
        for k in (
            "kind",
            "url",
            "token",
            "auth_url",
            "collections",
            "roles",
            "git_mode",
            "git_tag",
            "git_branch",
            "version_regex",
            "latest_count",
            "ansible_version",
            "prereleases",
            "dependencies",
            "skip_tls_verify",
        )
    }
    _write(
        down / "secrets" / "source.json",
        json.dumps(
            {
                **source,
                "have": spec.have,
                "have_roles": spec.have_roles,
                "synced": spec.synced,
                "synced_roles": spec.synced_roles,
                "avatars": spec.avatars,
                "git_seen": spec.git_seen,
            }
        ),
    )
    env = git_environment(spec, down) if spec.kind == "git" else sync_environment(spec)
    (down / "secrets" / "environment.json").unlink()
    _write(down / "secrets" / "environment.json", json.dumps(env))
    if spec.ca_certificates is not None:
        _write(down / "files" / "source-ca.pem", spec.ca_certificates)
    name = f"glodrik-job-{spec.job_id}-library"
    offset = 0

    def first(ev: dict) -> None:
        nonlocal offset
        offset = max(offset, int(ev.get("counter") or 0))
        if on_event:
            on_event(ev)

    try:
        status, rc, events, error = _run(
            spec.job_id,
            down,
            command(spec.job_id, down, ee_uid, name, network=True, proxy_direct=spec.proxy_direct),
            name,
            spec.timeout,
            first,
            masker,
            canceled,
            stream,
        )
    finally:
        subprocess.run([projects.podman(), "rm", "-f", "-t", "5", name], capture_output=True)
    if error is not None or status != "successful":
        return LibraryResult(rc, status, digest, None, error or _failed_reason(events) or "The download failed")
    try:
        listed = json.loads((down / "out" / "sync.json").read_text())
    except OSError, ValueError:
        return LibraryResult(1, "failed", digest, None, "The download wrote no result")
    versions = [v for v in listed.get("versions") or [] if isinstance(v, dict)]
    warnings = [str(w) for w in listed.get("warnings") or []]
    remove = [r for r in listed.get("remove") or [] if isinstance(r, dict)]
    seen = listed.get("seen") if isinstance(listed.get("seen"), dict) else None
    avatars = [
        a
        for a in listed.get("avatars") or []
        if isinstance(a, dict) and isinstance(a.get("file"), str) and "/" not in a["file"]
    ]
    for a in avatars:
        send(a["sha256"], down / "out" / "files" / a.pop("file"))
    if versions:
        imp = jobdir / "import"
        render(imp, "import", {"glodrik_fail_on_error": False, "glodrik_threads": threads})
        entries = []
        for v in versions:
            src = down / "out" / "files" / v["file"]
            ns, coll = v["name"].split(".")
            shutil.move(src, imp / "files" / v["file"])
            entries.append(
                {
                    "file": f"{EE_ROOT}/files/{v['file']}",
                    "namespace": ns,
                    "name": coll,
                    "version": v["version"],
                    "kind": v.get("kind", "collection"),
                }
            )
        _write(imp / "files" / "imports.json", json.dumps(entries))

        def second(ev: dict) -> None:
            if on_event:
                on_event({**ev, "counter": int(ev.get("counter") or 0) + offset})

        try:
            status, rc, events, error = _run(
                spec.job_id,
                imp,
                command(spec.job_id, imp, ee_uid, name, network=False),
                name,
                spec.timeout,
                second,
                masker,
                canceled,
                stream,
            )
        finally:
            subprocess.run([projects.podman(), "rm", "-f", "-t", "5", name], capture_output=True)
        if error is not None or status != "successful":
            return LibraryResult(rc, status, digest, None, error or _failed_reason(events) or "The import failed")
        for v, result in zip(versions, _imports(imp, entries), strict=True):
            v["import"] = result
        with ThreadPoolExecutor(max_workers=loading) as pool:
            list(pool.map(lambda v: send(v["sha256"], imp / "files" / v["file"]), versions))
        for v in versions:
            v.pop("file", None)
    return LibraryResult(
        rc,
        "successful",
        digest,
        {
            "versions": versions,
            "remove": remove,
            "avatars": avatars,
            "warnings": warnings,
            **({"seen": seen} if seen is not None else {}),
        },
        warnings=warnings[:20],
    )


def run(spec, jobdir: Path, ee_uid: int, api, **kw) -> LibraryResult:
    """Either job, in jobdir (removed afterwards by the caller); kw: stream, on_event, canceled, threads."""
    if isinstance(spec, LibraryImportSpec):
        return run_import(spec, jobdir, ee_uid, lambda dest: api.library_artifact(spec.job_id, dest), **kw)
    return run_sync(spec, jobdir, ee_uid, lambda sha, path: api.put_library_artifact(spec.job_id, sha, path), **kw)
