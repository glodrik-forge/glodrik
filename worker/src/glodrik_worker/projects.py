# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Git projects: sync jobs, the worker's clones, and extracting a commit.

The worker keeps one full clone per project in its project cache:

    <cache>/<project id>/repo     clone; refs/glodrik/<commit> for every synced commit

A sync runs Glodrik's own playbook (playbooks/sync.yml, ansible.builtin.git) in the
management EE, with the cache directory of that one project mounted. No code from
the repository runs. The source control credential is written to the sync's
tmpfs job directory and reaches git through an askpass script, so it never
ends up in the clone's configuration. An SSH key with a passphrase is
decrypted there first, because the git module doesn't let ssh ask.

A playbook job gets exactly its commit with `git archive`, run in the management EE
without network and with the clone mounted read-only. The archive is unpacked
with tarfile's "data" filter: no absolute paths, nothing outside the project,
no device files.

Settings: GLODRIK_MANAGEMENT_EE (needs git and ssh), GLODRIK_PROJECT_CACHE (default
~/.local/share/glodrik/projects).
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import IO, cast
from urllib.parse import quote

import yaml

from . import catalog, containers, images, tags
from .containers import Container, Mount
from .mask import Masker
from .spec import REF_RE, UUID_RE, SpecError, Submodule, SyncSpec, submodule_path
from .steps import Output

REVISION_RE = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?$")
CACHE_MOUNT = "/cache"  # playbooks/sync.yml uses it as is
SYNC_PLAYBOOK = "glodrik-sync.yml"  # in the job's project directory
SYNC_YML = resources.files(__package__).joinpath("playbooks", "sync.yml")  # the playbook itself
ASKPASS = resources.files(__package__).joinpath("scripts", "askpass.sh")  # GIT_ASKPASS in the management EE
PRUNE = resources.files(__package__).joinpath("scripts", "prune.sh")  # cleanup of a clone, in the management EE

# Directories that hold no playbooks of their own.
SKIP_DIRS = {
    "roles",
    "collections",
    "group_vars",
    "host_vars",
    "tasks",
    "handlers",
    "vars",
    "defaults",
    "templates",
    "files",
    "meta",
    "library",
    "module_utils",
    "filter_plugins",
    "plugins",
    "node_modules",
    "venv",
}
MAX_PLAYBOOK_SIZE = 512 * 1024
MAX_PLAYBOOKS = 1000
SHOWN = 20  # playbooks whose tags couldn't be listed, in the sync's output
PLAY_KEYS = {"hosts", "import_playbook", "ansible.builtin.import_playbook"}


class ProjectError(RuntimeError):
    pass


class MissingCommit(ProjectError):
    """This worker's clone lacks the commit (or there's no clone): copy it from the sync worker."""


class SourceMissing(ProjectError):
    """The sync worker has no clone of the project: the project needs a sync, the copying worker is fine."""


# Glodrik's management EE (management-ee/ in the repository), tagged like the broker image until releases
# publish both.
DEFAULT_MANAGEMENT_EE = "localhost/glodrik-management-ee:latest"


def management_ee() -> str:
    return os.environ.get("GLODRIK_MANAGEMENT_EE") or DEFAULT_MANAGEMENT_EE


def cache_root() -> Path:
    if root := os.environ.get("GLODRIK_PROJECT_CACHE"):
        return Path(root)
    data = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return data / "glodrik" / "projects"


def project_cache(project_id: str) -> Path:
    d = cache_root() / project_id
    d.mkdir(mode=0o700, parents=True, exist_ok=True)
    return d


@contextlib.contextmanager
def locked(project_id: str, shared: bool = False) -> Iterator[None]:
    """Worker processes on one machine share the cache: a sync has the project's clone to itself,
    extracting a commit only keeps syncs out."""
    root = cache_root()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(root / f"{project_id}.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_SH if shared else fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def _write(path: Path, content: str, mode: int = 0o600) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(fd, "w") as f:
        f.write(content)


# --- sync --------------------------------------------------------------------


def render_sync(spec: SyncSpec, eedir: Path) -> None:
    """ansible-runner's private data dir for a sync: the sync playbook, extra vars, the credential, and
    the environment with the proxy and CAs (git config through GIT_CONFIG_*, so nothing lands in the
    clone's configuration)."""
    eedir.mkdir(mode=0o700)
    for sub in ("project", "env", "bin", "secrets", "files"):
        (eedir / sub).mkdir(mode=0o700)
    _write(eedir / "project" / SYNC_PLAYBOOK, SYNC_YML.read_text())
    # The project's CAs, and Glodrik's own certificate for ansible-galaxy when it installs from the Library.
    found = [c for c in (spec.ca_certificates, trusted_ca() if spec.galaxy else None) if c]
    cas = "".join(c if c.endswith("\n") else c + "\n" for c in found) or None
    extra = {
        "glodrik_url": spec.url,
        "glodrik_branch": spec.branch or "",
        "glodrik_track_submodules": spec.track_submodules,
        "glodrik_lfs": spec.lfs,
        "glodrik_ca": cas is not None,
        "glodrik_install_requirements": spec.install_requirements,
    }
    env = {
        "ANSIBLE_FORCE_COLOR": "0",
        "ANSIBLE_LOCALHOST_WARNING": "False",
        # Checkouts never download LFS files: one missing on the server would fail the checkout.
        "GIT_LFS_SKIP_SMUDGE": "1",
        # Glodrik's report callback stays quiet inside jobs (jobdir.callbacks_env).
        "GLODRIK_JOB": "1",
    }
    if cas is not None:
        _write(eedir / "files" / "project-ca.pem", cas)  # sync.yml adds it to ca-bundle.pem
    # ansible-galaxy (requirements files): the organization's servers in order, through the project's proxy,
    # trusting its CAs (see sync.yml for the bundle).
    env.update(galaxy_env(spec.galaxy))
    git_env, git_extra = git_access(
        eedir, spec.credential, spec.proxy, cas is not None, spec.skip_tls_verify, spec.proxy_direct
    )
    env.update(git_env)
    extra.update(git_extra)
    _write(eedir / "env" / "extravars", json.dumps(extra))
    _write(eedir / "env" / "envvars", json.dumps(env))


def git_access(
    eedir: Path, cred, proxy, ca: bool, skip_tls_verify: bool, proxy_direct: bool
) -> tuple[dict[str, str], dict]:
    """How git reaches a repository from the management EE, for a project's sync and a git remote source's
    (library.py): the environment (the proxy, the CA bundle /runner/files/ca-bundle.pem the playbook makes, git's
    settings through GIT_CONFIG_*, so nothing lands in a clone's configuration) and the playbook's variables for
    the SSH key (glodrik_key_file, glodrik_key_passphrase). The credential goes to /runner/secrets, where
    bin/askpass answers git's questions from."""
    _write(eedir / "bin" / "askpass", ASKPASS.read_text(), 0o700)
    env: dict[str, str] = {}
    extra: dict = {}
    git_config = {}
    if proxy is not None:
        git_config["http.proxy"] = proxy_url(proxy)
    if ca:
        git_config["http.sslCAInfo"] = "/runner/files/ca-bundle.pem"  # the EE's CAs and these
    if skip_tls_verify:
        git_config["http.sslVerify"] = "false"  # the choice made: git and git-lfs don't check the certificate
    if proxy is not None:
        env["https_proxy"] = env["http_proxy"] = proxy_url(proxy)
    elif proxy_direct:
        # Connect directly: empty, so neither git (curl) nor ansible-galaxy use a proxy the image may set.
        for name in PROXY_VARS:
            env[name] = ""
    if ca:
        env["SSL_CERT_FILE"] = env["REQUESTS_CA_BUNDLE"] = "/runner/files/ca-bundle.pem"
    if git_config:
        env["GIT_CONFIG_COUNT"] = str(len(git_config))
        for i, (k, v) in enumerate(git_config.items()):
            env[f"GIT_CONFIG_KEY_{i}"], env[f"GIT_CONFIG_VALUE_{i}"] = k, v
    if cred is not None:
        if cred.username:
            _write(eedir / "secrets" / "username", cred.username)
        if cred.password:
            _write(eedir / "secrets" / "password", cred.password)
        if cred.ssh_private_key:
            key = cred.ssh_private_key
            _write(eedir / "secrets" / "key", key if key.endswith("\n") else key + "\n")
            extra["glodrik_key_file"] = "/runner/secrets/key"
        if cred.ssh_key_passphrase:
            _write(eedir / "secrets" / "passphrase", cred.ssh_key_passphrase)
            extra["glodrik_key_passphrase"] = True
    return env, extra


def trusted_ca() -> str | None:
    """Glodrik's own HTTPS certificate or its CAs, for what jobs fetch from Glodrik itself (the Library): the PEM
    file GLODRIK_TRUSTED_CA names (the installer gives the worker a copy of the certificate). None without one."""
    path = os.environ.get("GLODRIK_TRUSTED_CA")
    if not path:
        return None
    try:
        text = Path(path).read_text()
    except OSError:
        return None
    return text if "BEGIN CERTIFICATE" in text else None


def galaxy_env(servers) -> dict[str, str]:
    """ansible-galaxy's settings for the organization's servers, in order (none: its default, galaxy.ansible.com)."""
    env: dict[str, str] = {}
    if not servers:
        return env
    names = [f"glodrik{i}" for i in range(len(servers))]
    env["ANSIBLE_GALAXY_SERVER_LIST"] = ",".join(names)
    for name, g in zip(names, servers, strict=True):
        prefix = f"ANSIBLE_GALAXY_SERVER_{name.upper()}"
        env[f"{prefix}_URL"] = g.url
        if g.token:
            env[f"{prefix}_TOKEN"] = g.token
        if g.auth_url:
            env[f"{prefix}_AUTH_URL"] = g.auth_url
    return env


def proxy_url(proxy) -> str:
    """The proxy URL with its login, if any, URL-encoded (as git and git-lfs expect it)."""
    if not proxy.username:
        return proxy.url
    scheme, rest = proxy.url.split("://", 1)
    return f"{scheme}://{quote(proxy.username, safe='')}:{quote(proxy.password or '', safe='')}@{rest}"


PROXY_VARS = ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY")


def sync_command(spec: SyncSpec, eedir: Path, cache: Path, ee_uid: int) -> Container:
    # podman passes the worker's proxy variables into containers unless told not to; a direct sync doesn't take them.
    return Container(
        management_ee(),
        ("ansible-runner", "run", "/runner", "--ident", spec.job_id, "--playbook", SYNC_PLAYBOOK),
        name=f"glodrik-job-{spec.job_id}-sync",
        uid=ee_uid,
        own_image=True,
        proxy=not spec.proxy_direct,
        mounts=(Mount(eedir, "/runner"), Mount(cache, CACHE_MOUNT, shared=True)),
        follow=("/runner/artifacts",),
    )


@dataclass
class SyncResult:
    rc: int
    status: str
    events: list[dict]
    revision: str | None
    playbooks: list[str]
    ee_digest: str | None
    submodules: list[Submodule] = field(default_factory=list)
    error: str | None = None  # e.g. the timeout
    content: str | None = None  # the content commit with installed requirements, if any
    branch: str | None = None  # the branch synced (without one set: the repository's default branch)
    catalog: dict | None = None  # playbooks, roles and collections of the synced commit (catalog.py)


def run_sync(
    spec: SyncSpec,
    jobdir: Path,
    ee_uid: int,
    stream=None,
    on_event: Callable[[dict], None] | None = None,
    canceled: Callable[[], bool] | None = None,
) -> SyncResult:
    with locked(spec.project_id):
        return _run_sync(spec, jobdir, ee_uid, stream, on_event, canceled)


def _run_sync(
    spec: SyncSpec,
    jobdir: Path,
    ee_uid: int,
    stream=None,
    on_event: Callable[[dict], None] | None = None,
    canceled: Callable[[], bool] | None = None,
) -> SyncResult:
    from .runner import EventFollower, Stopper, _copy_masked

    cache = project_cache(spec.project_id)
    eedir = jobdir / "ee"
    render_sync(spec, eedir)
    secrets = spec.secrets()
    if spec.proxy is not None and spec.proxy.password:
        secrets.append(quote(spec.proxy.password, safe=""))  # as it appears in the proxy URL
    masker = Masker(secrets, spec.mask_patterns)
    output = Output(on_event, masker)
    follower = EventFollower(eedir / "artifacts" / spec.job_id / "job_events", output, masker)
    proc = containers.start(sync_command(spec, eedir, cache, ee_uid), jobdir, stream)
    copier = None
    if stream is not None:
        copier = threading.Thread(target=_copy_masked, args=(proc.stdout, stream, masker), daemon=True)
        copier.start()
    stopper = Stopper(f"glodrik-job-{spec.job_id}-sync", spec.timeout, canceled, grace=5)
    try:
        while proc.poll() is None:
            follower.poll()
            stopper.check()
            proc_wait(proc)
    finally:
        if proc.poll() is None:
            proc.kill()
    follower.poll()
    if copier is not None:
        copier.join(timeout=5)

    artifacts = eedir / "artifacts" / spec.job_id
    status_file, rc_file = artifacts / "status", artifacts / "rc"
    status = status_file.read_text().strip() if status_file.exists() else "error"
    rc = int(rc_file.read_text().strip()) if rc_file.exists() else proc.returncode or 1
    revision, submodules, content, branch = None, None, None, None
    for ev in follower.events:
        if ev.get("event") == "playbook_on_stats":
            stats = ev.get("event_data", {}).get("artifact_data") or {}
            value = stats.get("glodrik_revision")
            if isinstance(value, str) and REVISION_RE.match(value):
                revision = value
            submodules = parse_submodule_report(stats.get("glodrik_submodules"))
            made = stats.get("glodrik_content") or None
            content = made if isinstance(made, str) and REVISION_RE.match(made) else None
            name = stats.get("glodrik_branch")
            branch = name if isinstance(name, str) and REF_RE.match(name) else None
    playbooks: list[str] = []
    found: dict | None = None
    error = stopper.error(spec.timeout)
    if stopper.reason is not None:
        status, rc = stopper.status(status, rc)
    elif status == "successful":
        if revision is None or submodules is None:
            status, rc = "failed", rc or 1
            error = "The sync didn't report its commit"
        else:
            try:
                found = read_content(output, cache, ee_uid, bool(content), spec.job_id)
            finally:
                output.close()
            playbooks = [pb["path"] for pb in found["playbooks"]]
    elif status_file.exists():
        error = sync_failure_reason(follower.events)
    else:
        error = containers.failure(jobdir, proc.returncode, masker)
    output.close()
    shutil.rmtree(cache / ".install", ignore_errors=True)  # listed above; the content commit has it
    ok = status == "successful"
    return SyncResult(
        rc=rc,
        status=status,
        events=follower.events,
        revision=revision if ok else None,
        playbooks=playbooks,
        ee_digest=images.digest(management_ee()),
        submodules=submodules or [],
        content=content if ok else None,
        error=error,
        catalog=found if ok else None,
        branch=branch if ok else None,
    )


def read_content(output: Output, cache: Path, ee_uid: int, installed: bool, job_id: str) -> dict:
    """What the synced commit offers (catalog.py) with its playbooks' tags (tags.py), as tasks of the sync."""

    def count(n: int, what: str) -> str:
        return f"{n} {what}{'' if n == 1 else 's'}"

    with output.task("Read the project's playbooks, roles and collections") as task:
        found = catalog.scan(cache / "repo", cache / ".install" if installed else None)
        task.lines = [count(len(found[k]), k.removesuffix("s")) for k in ("playbooks", "roles", "collections")]
    books = found["playbooks"]
    if books:
        with output.task("List the playbooks' tags") as task:
            if error := tags.add(books, cache, ee_uid, management_ee(), installed, job_id):
                task.failed, task.lines = True, [error]
            else:
                failed = [f"{pb['path']}: {pb['tags_error']}" for pb in books if "tags_error" in pb]
                late = [pb["path"] for pb in books if "tags" not in pb and "tags_error" not in pb]
                listed = len(books) - len(failed) - len(late)
                task.lines = [f"Tags listed for {listed} of {count(len(books), 'playbook')}", *failed[:SHOWN]]
                if len(failed) > SHOWN:
                    task.lines.append(f"and {len(failed) - SHOWN} more with errors")
                if late:
                    task.lines.append(f"{count(len(late), 'playbook')} not listed in time")
    return found


# git's (and ssh's, curl's, git-lfs's, ansible-galaxy's) messages, first match wins: the reason a failed sync
# shows in lists. Only these fixed phrases are reported, never output text.
FAILURE_REASONS = [
    (re.compile(r"Permission denied \(publickey"), "Authentication failed (publickey)"),
    (re.compile(r"Proxy Authentication Required|\b407\b"), "Proxy authentication failed"),
    (
        re.compile(
            r"Authentication failed|could not read Username|could not read Password|\b401\b|"
            r"Invalid username or password|terminal prompts disabled"
        ),
        "Authentication failed",
    ),
    (re.compile(r"bad decrypt|incorrect passphrase|error in libcrypto", re.I), "The SSH key's passphrase is wrong"),
    (
        re.compile(
            r"SSL certificate problem|server certificate verification failed|certificate verify failed|"
            r"unable to get local issuer certificate",
            re.I,
        ),
        "Certificate not trusted",
    ),
    (
        re.compile(r"Could not resolve (host|proxy)|Name or service not known|Temporary failure in name resolution"),
        "Host not found",
    ),
    (
        re.compile(
            r"Connection refused|Connection timed out|Failed to connect|No route to host|"
            r"Network is unreachable|Connection reset",
            re.I,
        ),
        "Connection failed",
    ),
    (
        re.compile(
            r"Repository not found|does not appear to be a git repository|repository '.*' not found|"
            r"\b404\b",
            re.I,
        ),
        "Repository not found",
    ),
    (
        re.compile(
            r"Remote branch .* not found|couldn't find remote ref|did not match any|"
            r"Unable to find .* in remote|unknown revision",
            re.I,
        ),
        "Branch not found",
    ),
    (re.compile(r"has no git-lfs"), "The management EE has no git-lfs"),
]
REASON_BY_TASK = [
    ("Install collections", "Installing collections failed"),
    ("Install roles", "Installing roles failed"),
]


def sync_failure_reason(events: list[dict]) -> str | None:
    """A short reason for a failed sync from its failed task, e.g. "Authentication failed (publickey)"."""
    for ev in events:
        if ev.get("event") not in ("runner_on_failed", "runner_on_unreachable"):
            continue
        data = ev.get("event_data") or {}
        if data.get("ignore_errors"):
            continue
        res = data.get("res") or {}
        text = "\n".join(str(res.get(k) or "") for k in ("msg", "stderr", "stdout", "module_stderr"))
        for pattern, reason in FAILURE_REASONS:
            if pattern.search(text):
                return reason
        task = str(data.get("task") or "")
        for prefix, reason in REASON_BY_TASK:
            if task.startswith(prefix):
                return reason
        return f"Failed at: {task[:200]}" if task else None
    return None


def parse_submodule_report(lines) -> list[Submodule] | None:
    """The sync's lines "<commit> <git dir> <path>" (sync.yml); None if they aren't valid."""
    if not isinstance(lines, list):
        return None
    prefix = f"{CACHE_MOUNT}/repo/.git/"
    out = []
    try:
        for line in lines:
            commit, gitdir, path = str(line).split(" ", 2)
            if not REVISION_RE.match(commit) or not gitdir.startswith(prefix + "modules/"):
                return None
            module = submodule_path(gitdir.removeprefix(prefix), "submodule")
            out.append(Submodule(path=submodule_path(path, "submodule"), commit=commit, module=module))
    except ValueError, SpecError:
        return None
    return out


def proc_wait(proc: subprocess.Popen) -> None:
    try:
        proc.wait(timeout=0.25)
    except subprocess.TimeoutExpired:
        pass


def is_playbook(path: Path) -> bool:
    """A YAML file whose top level is a list of plays (or playbook imports)."""
    try:
        if path.stat().st_size > MAX_PLAYBOOK_SIZE:
            return False
        data = yaml.safe_load(path.read_text(errors="replace"))
    except OSError, yaml.YAMLError, RecursionError:
        return False
    return isinstance(data, list) and bool(data) and all(isinstance(p, dict) and PLAY_KEYS & p.keys() for p in data)


def find_playbooks(repo: Path) -> list[str]:
    """Playbooks in a checkout, as paths relative to it. Links aren't followed."""
    found: list[str] = []
    for dirpath, dirnames, filenames in os.walk(repo, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d not in SKIP_DIRS)
        for name in sorted(filenames):
            p = Path(dirpath) / name
            if p.suffix in (".yml", ".yaml") and not p.is_symlink() and is_playbook(p):
                found.append(p.relative_to(repo).as_posix())
                if len(found) >= MAX_PLAYBOOKS:
                    return found
    return found


# --- a commit for a job --------------------------------------------------------


def extract(
    project_id: str, revision: str, dest: Path, ee_uid: int, submodules: Sequence[Submodule] = (), lfs: bool = False
) -> list[str]:
    """Unpack the commit into dest (which must not exist yet), each submodule at its commit, and with lfs
    the LFS files the worker has, each submodule's from its own clone. Returns the files (relative to dest)
    that stayed LFS pointer files."""
    with locked(project_id, shared=True):
        if not REVISION_RE.match(revision):
            raise ProjectError(f"invalid commit {revision!r}")
        cache = cache_root() / project_id
        if not (cache / "repo").is_dir():
            raise MissingCommit("this worker has no copy of the project: sync the project")
        dest.mkdir(mode=0o700)
        try:
            _archive(cache, "", revision, dest, ee_uid, "the project")
            targets: dict[str, Path] = {}
            for sm in sorted(submodules, key=lambda s: s.path):
                targets[sm.path] = _inside(dest, sm.path)
                _archive(cache, sm.module, sm.commit, targets[sm.path], ee_uid, f"submodule {sm.path}")
            if not lfs:
                return []
            gitdir = cache / "repo" / ".git"

            def inner(path: str) -> list[Path]:  # submodules inside path: theirs, not path's
                return [t for p, t in targets.items() if p.startswith(path + "/") or (not path and p)]

            missing = fill_lfs(dest, gitdir / "lfs" / "objects", skip=inner(""))
            for sm in submodules:
                missing += [
                    f"{sm.path}/{f}"
                    for f in fill_lfs(targets[sm.path], gitdir / sm.module / "lfs" / "objects", skip=inner(sm.path))
                ]
            return sorted(missing)
        except BaseException:
            shutil.rmtree(dest, ignore_errors=True)
            raise


def _inside(dest: Path, path: str) -> Path:
    """dest/path as a directory, refusing links on the way (a submodule's place comes from the project)."""
    target = dest
    for part in path.split("/"):
        target = target / part
        if target.is_symlink() or (target.exists() and not target.is_dir()):
            raise ProjectError(f"submodule {path}: not a directory in the project")
    target.mkdir(parents=True, exist_ok=True)
    return target


def _archive(cache: Path, module: str, commit: str, dest: Path, ee_uid: int, what: str) -> None:
    """git archive of commit (from the clone, or its submodule's clone under .git/<module>) into dest."""
    gitdir = f"{CACHE_MOUNT}/repo/.git" + (f"/{module}" if module else "")
    # git archive runs filters: an EE with git-lfs installed would try to download LFS files (without
    # network, retrying for minutes). Pointer files pass through; fill_lfs puts the content in.
    archive = Container(
        management_ee(),
        ("git", "-c", "safe.directory=*", f"--git-dir={gitdir}", "archive", "--format=tar", f"{commit}^{{commit}}"),
        uid=ee_uid,
        stdin=True,
        network=containers.NO_NETWORK,
        own_image=True,
        env=(("GIT_LFS_SKIP_SMUDGE", "1"),),
        mounts=(Mount(cache, CACHE_MOUNT, read_only=True, shared=True),),
    )
    with containers.session(archive) as cmd:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        stderr = cast(IO[bytes], proc.stderr)
        try:
            with tarfile.open(fileobj=proc.stdout, mode="r|") as tar:
                tar.extractall(dest, filter="data")
        except tarfile.TarError as e:
            proc.kill()
            proc.wait()
            err = stderr.read().decode(errors="replace")
            if (
                "not a valid" in err
                or "Not a valid" in err
                or "unknown revision" in err
                or "not a git repository" in err
            ):
                raise MissingCommit(
                    f"{what}: commit {commit[:12]} is not in this worker's copy of the project. "
                    "Sync the project; if the job relaunches an old job, its commit may have been "
                    "removed after the retention period: launch with the latest commit"
                ) from None
            raise ProjectError(f"{what}: couldn't extract commit {commit[:12]}: {err.strip()[-500:] or e}") from None
        err = stderr.read().decode(errors="replace")
        if proc.wait() != 0:
            raise ProjectError(f"{what}: couldn't extract commit {commit[:12]}: {err.strip()[-500:]}")


LFS_POINTER = re.compile(rb"^version https://git-lfs\.github\.com/spec/v1\n(?:[a-z0-9.-]+ [^\n]*\n)*$")
LFS_OID = re.compile(rb"^oid sha256:([0-9a-f]{64})$", re.M)
LFS_SIZE = re.compile(rb"^size ([0-9]+)$", re.M)


def fill_lfs(dest: Path, objects: Path, skip: Sequence[Path] = ()) -> list[str]:
    """Replace LFS pointer files in dest (not in the directories in skip) by their content from the clone's
    LFS objects, checking each one's SHA-256 and size. Files the clone doesn't have stay pointer files;
    returns their paths, relative to dest."""
    missing: list[str] = []
    skipped = {Path(s) for s in skip}
    for dirpath, dirnames, filenames in os.walk(dest, followlinks=False):
        dirnames[:] = [d for d in dirnames if Path(dirpath) / d not in skipped]
        for name in filenames:
            f = Path(dirpath) / name
            if f.is_symlink() or f.stat().st_size > 1024:
                continue
            data = f.read_bytes()
            if not LFS_POINTER.match(data):
                continue
            oid, size = LFS_OID.search(data), LFS_SIZE.search(data)
            if oid is None or size is None:
                continue
            h = oid.group(1).decode()
            obj = objects / h[:2] / h[2:4] / h
            if not obj.is_file() or obj.stat().st_size != int(size.group(1)):
                missing.append(str(f.relative_to(dest)))
                continue
            tmp = f.with_name(f".{f.name}.glodrik-lfs")
            digest = hashlib.sha256()
            with obj.open("rb") as src, tmp.open("wb") as out:
                while chunk := src.read(1 << 20):
                    digest.update(chunk)
                    out.write(chunk)
            if digest.hexdigest() != h:
                tmp.unlink()
                missing.append(str(f.relative_to(dest)))
                continue
            tmp.chmod(f.stat().st_mode & 0o777)
            tmp.replace(f)
    return missing


# --- cleanup and retention ----------------------

LFS_OID_RE = re.compile(r"^([0-9a-f]{64}) ", re.M)


@dataclass
class Pruned:
    refs: int = 0  # refs/glodrik refs dropped
    lfs: int = 0  # LFS objects removed
    lfs_error: str | None = None  # LFS objects weren't checked


def cached_projects() -> set[str]:
    """The projects this worker has a clone of."""
    root = cache_root()
    if not root.is_dir():
        return set()
    return {d.name for d in root.iterdir() if UUID_RE.match(d.name) and d.is_dir() and not d.is_symlink()}


def remove(project_id: str) -> None:
    """Removes the clone of a project that no longer exists (or isn't a git project any more)."""
    if not UUID_RE.match(project_id):
        raise ProjectError(f"invalid project id {project_id!r}")
    root = cache_root()
    with locked(project_id):
        shutil.rmtree(root / project_id)
    (root / f"{project_id}.lock").unlink(missing_ok=True)


def git_dirs(cache: Path) -> list[Path]:
    """The clone's git directory and its submodules' (nested ones too, under modules/)."""
    top = cache / "repo" / ".git"
    if not top.is_dir():
        return []
    found = []
    for dirpath, dirnames, _files in os.walk(top):
        d = Path(dirpath)
        if (d / "HEAD").is_file() and (d / "objects").is_dir():
            found.append(d)
            dirnames[:] = ["modules"] if "modules" in dirnames else []
    return found


def glodrik_refs(gitdir: Path) -> set[str]:
    """The commits kept with refs/glodrik/<commit> in a git directory, loose or packed."""
    refs: set[str] = set()
    packed = gitdir / "packed-refs"
    if packed.is_file():
        for line in packed.read_text(errors="replace").splitlines():
            _, _, ref = line.partition(" ")
            if ref.startswith("refs/glodrik/") and REVISION_RE.match(c := ref.removeprefix("refs/glodrik/")):
                refs.add(c)
    loose = gitdir / "refs" / "glodrik"
    if loose.is_dir():
        refs.update(f.name for f in loose.iterdir() if REVISION_RE.match(f.name) and f.is_file())
    return refs


def ee_command(cache: Path, ee_uid: int, argv: list[str]) -> Container:
    """argv in the management EE without network, with the project's directory at /cache."""
    return Container(
        management_ee(),
        tuple(argv),
        uid=ee_uid,
        stdin=True,
        network=containers.NO_NETWORK,
        own_image=True,
        env=(("GIT_CONFIG_COUNT", "1"), ("GIT_CONFIG_KEY_0", "safe.directory"), ("GIT_CONFIG_VALUE_0", "*")),
        mounts=(Mount(cache, CACHE_MOUNT, shared=True),),
    )


def prune(project_id: str, ask: Callable[[], set[str] | None], ee_uid: int, timeout: int = 3600) -> Pruned:
    """Drops refs/glodrik refs of commits not in ask()'s answer, runs git gc where refs went, and removes LFS
    objects no commit references any more. ask() runs under the project's lock, so no sync of this worker
    runs between the answer and the cleanup; None: leave the project alone (a sync isn't reported yet)."""
    if not UUID_RE.match(project_id):
        raise ProjectError(f"invalid project id {project_id!r}")
    cache = cache_root() / project_id
    result = Pruned()
    with locked(project_id):
        keep = ask()
        if keep is None:
            return result
        drops = [(gd, c) for gd in git_dirs(cache) for c in sorted(glodrik_refs(gd)) if c not in keep]
        if not drops:
            return result
        lines = "".join(f"{gd.relative_to(cache)} {c}\n" for gd, c in drops)
        with containers.session(
            ee_command(cache, ee_uid, ["sh", "-c", PRUNE.read_text(), "glodrik-prune", CACHE_MOUNT])
        ) as cmd:
            r = subprocess.run(cmd, input=lines, capture_output=True, text=True, timeout=timeout)
        if r.returncode != 0:
            raise ProjectError(f"cleanup failed: {(r.stderr or r.stdout).strip()[-500:]}")
        result.refs = len(drops)
        top = cache / "repo" / ".git"
        for gd in sorted({gd for gd, _ in drops}):
            objects = gd / "lfs" / "objects"
            if not objects.is_dir():
                continue
            # Every LFS pointer in every commit any ref still reaches; objects of none of them go. The clone
            # is asked in its working tree, a submodule's clone by its git directory.
            where = ["-C", f"{CACHE_MOUNT}/repo"] if gd == top else [f"--git-dir={CACHE_MOUNT}/{gd.relative_to(cache)}"]
            with containers.session(
                ee_command(cache, ee_uid, ["git", *where, "lfs", "ls-files", "--all", "--long"])
            ) as cmd:
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
            if r.returncode != 0:
                result.lfs_error = f"{gd.relative_to(cache)}: {(r.stderr or r.stdout).strip()[-500:]}"
            else:
                result.lfs += prune_lfs(objects, set(LFS_OID_RE.findall(r.stdout)))
    return result


def prune_lfs(objects: Path, used: set[str]) -> int:
    """Removes LFS objects (objects/ab/cd/abcd...) not in used; returns how many."""
    removed = 0
    for f in objects.glob("??/??/*"):
        if f.is_file() and re.fullmatch(r"[0-9a-f]{64}", f.name) and f.name not in used:
            f.unlink()
            removed += 1
    return removed


# --- copying clones between workers ----------------

PULL_ATTEMPTS = 3


def pull_timeout() -> int:
    return int(os.environ.get("GLODRIK_PROJECT_PULL_TIMEOUT", "600"))


def own_source() -> str | None:
    """Where other workers copy this worker's clones from (GLODRIK_PROJECT_SOURCE), if it syncs."""
    return os.environ.get("GLODRIK_PROJECT_SOURCE") or None


def rsync_command(project_id: str, source: str, dest: Path) -> list[str]:
    """rsync of a project's directory from source (a path, or ssh://[user@]host[:port][/path]; with rrsync
    on the other end, "/" is its directory) into dest, deleting what the source doesn't have."""
    if not UUID_RE.match(project_id):
        raise ProjectError(f"invalid project id {project_id!r}")
    cmd = ["rsync", "-a", "--delete", "--timeout=60"]
    if source.startswith("ssh://"):
        rest = source.removeprefix("ssh://")
        hostpart, _, path = rest.partition("/")
        host, _, port = hostpart.rpartition(":") if ":" in hostpart else (hostpart, "", "")
        ssh = [
            "ssh",
            "-o",
            "BatchMode=yes",
            "-o",
            "StrictHostKeyChecking=no",
            "-o",
            "UserKnownHostsFile=/dev/null",
            "-o",
            "LogLevel=ERROR",
        ]
        if port:
            ssh += ["-p", port]
        if key := os.environ.get("GLODRIK_PROJECT_SSH_KEY"):
            ssh += ["-o", "IdentitiesOnly=yes", "-i", key]
        cmd += ["-e", " ".join(ssh), f"{host}:/{path.strip('/') + '/' if path.strip('/') else ''}{project_id}/"]
    else:
        cmd.append(f"{source.rstrip('/')}/{project_id}/")
    return cmd + [f"{dest}/"]


def pull(project_id: str, source: str, attempts: int = PULL_ATTEMPTS, timeout: int | None = None) -> None:
    """Copies the project's clone from the sync worker, under the project's lock. Retries, because a copy
    taken while the sync worker writes can be incomplete; raises ProjectError if every attempt fails."""
    timeout = pull_timeout() if timeout is None else timeout
    dest = cache_root() / project_id
    error = ""
    for attempt in range(1, attempts + 1):
        with locked(project_id):
            dest.mkdir(mode=0o700, parents=True, exist_ok=True)
            try:
                r = subprocess.run(
                    rsync_command(project_id, source, dest), capture_output=True, text=True, timeout=timeout
                )
                if r.returncode == 0:
                    return
                error = (r.stderr or r.stdout).strip()[-500:]
                if project_id in error and "No such file or directory" in error:
                    raise SourceMissing(f"the sync worker ({source}) has no copy of this project: sync the project")
            except subprocess.TimeoutExpired:
                error = f"timed out after {timeout} s"
        if attempt < attempts:
            time.sleep(5 * attempt)
    raise ProjectError(f"couldn't copy the project from {source}: {error}")
