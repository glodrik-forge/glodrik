"""Git projects (docs: design/projects.md): sync jobs, the worker's clones, and extracting a commit.

The worker keeps one full clone per project in its project cache:

    <cache>/<project id>/repo     clone; refs/sindri/<commit> for every synced commit

A sync runs Sindri's own playbook (SYNC_PLAYBOOK, ansible.builtin.git) in the
sync EE, with the cache directory of that one project mounted. No code from
the repository runs. The source control credential is written to the sync's
tmpfs job directory and reaches git through an askpass script, so it never
ends up in the clone's configuration. An SSH key with a passphrase is
decrypted there first, because the git module doesn't let ssh ask.

A playbook job gets exactly its commit with `git archive`, run in the sync EE
without network and with the clone mounted read-only. The archive is unpacked
with tarfile's "data" filter: no absolute paths, nothing outside the project,
no device files.

Settings: SINDRI_SYNC_EE (needs git and ssh), SINDRI_PROJECT_CACHE (default
~/.local/share/sindri/projects).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tarfile
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import yaml

from .mask import Masker
from .spec import SyncSpec

REVISION_RE = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?$")
CACHE_MOUNT = "/cache"
SYNC_PLAYBOOK = "sindri-sync.yml"

# Directories that hold no playbooks of their own.
SKIP_DIRS = {"roles", "collections", "group_vars", "host_vars", "tasks", "handlers", "vars", "defaults",
             "templates", "files", "meta", "library", "module_utils", "filter_plugins", "plugins",
             "node_modules", "venv"}
MAX_PLAYBOOK_SIZE = 512 * 1024
MAX_PLAYBOOKS = 1000
PLAY_KEYS = {"hosts", "import_playbook", "ansible.builtin.import_playbook"}

SYNC_YML = f"""\
# Sindri's project sync. Variables come from the job's extra vars.
- name: Sync project
  hosts: localhost
  connection: local
  gather_facts: false
  tasks:
    # The git module forces BatchMode, so ssh can't ask for a passphrase: the key is decrypted in
    # the job's tmpfs directory instead.
    - name: Unlock the SSH key
      ansible.builtin.command:
        argv: [ssh-keygen, -q, -p, -N, "", -f, /runner/secrets/key,
               -P, "{{{{ lookup('ansible.builtin.file', '/runner/secrets/passphrase') }}}}"]
      when: sindri_key_passphrase | default(false)
      changed_when: false
      no_log: true

    - name: Fetch {{{{ sindri_url }}}}
      ansible.builtin.git:
        repo: "{{{{ sindri_url }}}}"
        dest: {CACHE_MOUNT}/repo
        version: "{{{{ sindri_branch | default('HEAD', true) }}}}"
        force: true
        update: true
        accept_hostkey: true
        key_file: "{{{{ sindri_key_file | default(omit, true) }}}}"
        ssh_opts: "-o UserKnownHostsFile=/dev/null -o GlobalKnownHostsFile=/dev/null -o StrictHostKeyChecking=no"
      environment:
        GIT_ASKPASS: /runner/bin/askpass
        GIT_TERMINAL_PROMPT: "0"
      register: sindri_fetched

    - name: Keep commit {{{{ sindri_fetched.after }}}}
      ansible.builtin.command:
        argv: [git, -C, {CACHE_MOUNT}/repo, update-ref, "refs/sindri/{{{{ sindri_fetched.after }}}}",
               "{{{{ sindri_fetched.after }}}}"]
      changed_when: false

    - name: Report the commit
      ansible.builtin.set_stats:
        data:
          sindri_revision: "{{{{ sindri_fetched.after }}}}"
"""

# git asks for "Username for ..." and "Password for ...".
ASKPASS = """#!/bin/sh
case "$1" in
  Username*) f=username ;;
  *) f=password ;;
esac
[ -f /runner/secrets/$f ] && cat /runner/secrets/$f
"""


class ProjectError(RuntimeError):
    pass


def podman() -> str:
    return os.environ.get("SINDRI_PODMAN", "podman")


def sync_ee() -> str:
    ee = os.environ.get("SINDRI_SYNC_EE")
    if not ee:
        raise ProjectError("SINDRI_SYNC_EE is not set: the worker can't sync or use git projects")
    return ee


def cache_root() -> Path:
    if root := os.environ.get("SINDRI_PROJECT_CACHE"):
        return Path(root)
    data = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return data / "sindri" / "projects"


def project_cache(project_id: str) -> Path:
    d = cache_root() / project_id
    d.mkdir(mode=0o700, parents=True, exist_ok=True)
    return d


def _write(path: Path, content: str, mode: int = 0o600) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(fd, "w") as f:
        f.write(content)


# --- sync --------------------------------------------------------------------


def render_sync(spec: SyncSpec, eedir: Path) -> None:
    """ansible-runner's private data dir for a sync: the sync playbook, extra vars and the credential."""
    eedir.mkdir(mode=0o700)
    for sub in ("project", "env", "bin", "secrets"):
        (eedir / sub).mkdir(mode=0o700)
    _write(eedir / "project" / SYNC_PLAYBOOK, SYNC_YML)
    _write(eedir / "bin" / "askpass", ASKPASS, 0o700)
    extra = {"sindri_url": spec.url, "sindri_branch": spec.branch or ""}
    cred = spec.credential
    if cred is not None:
        if cred.username:
            _write(eedir / "secrets" / "username", cred.username)
        if cred.password:
            _write(eedir / "secrets" / "password", cred.password)
        if cred.ssh_private_key:
            key = cred.ssh_private_key
            _write(eedir / "secrets" / "key", key if key.endswith("\n") else key + "\n")
            extra["sindri_key_file"] = "/runner/secrets/key"
        if cred.ssh_key_passphrase:
            _write(eedir / "secrets" / "passphrase", cred.ssh_key_passphrase)
            extra["sindri_key_passphrase"] = True
    _write(eedir / "env" / "extravars", json.dumps(extra))
    _write(eedir / "env" / "envvars", json.dumps({"ANSIBLE_FORCE_COLOR": "0", "ANSIBLE_LOCALHOST_WARNING": "False"}))


def sync_command(spec: SyncSpec, eedir: Path, cache: Path, ee_uid: int) -> list[str]:
    return [podman(), "run", "--rm", "--name", f"sindri-job-{spec.job_id}-sync", "--pull=never",
            "--userns", f"keep-id:uid={ee_uid},gid={ee_uid}",
            "-v", f"{eedir}:/runner:Z", "-v", f"{cache}:{CACHE_MOUNT}:z",
            sync_ee(), "ansible-runner", "run", "/runner", "--ident", spec.job_id,
            "--playbook", SYNC_PLAYBOOK]


@dataclass
class SyncResult:
    rc: int
    status: str
    events: list[dict]
    revision: str | None
    playbooks: list[str]
    ee_digest: str | None


def run_sync(spec: SyncSpec, jobdir: Path, ee_uid: int, stream=None,
             on_event: Callable[[dict], None] | None = None) -> SyncResult:
    from .runner import EventFollower, _copy_masked, image_digest

    cache = project_cache(spec.project_id)
    eedir = jobdir / "ee"
    render_sync(spec, eedir)
    masker = Masker(spec.secrets())
    follower = EventFollower(eedir / "artifacts" / spec.job_id / "job_events", on_event, masker)
    proc = subprocess.Popen(sync_command(spec, eedir, cache, ee_uid),
                            stdout=subprocess.PIPE if stream is not None else subprocess.DEVNULL,
                            stderr=subprocess.STDOUT, text=stream is not None)
    copier = None
    if stream is not None:
        copier = threading.Thread(target=_copy_masked, args=(proc.stdout, stream, masker), daemon=True)
        copier.start()
    try:
        while proc.poll() is None:
            follower.poll()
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
    revision = None
    for ev in follower.events:
        if ev.get("event") == "playbook_on_stats":
            value = (ev.get("event_data", {}).get("artifact_data") or {}).get("sindri_revision")
            if isinstance(value, str) and REVISION_RE.match(value):
                revision = value
    playbooks: list[str] = []
    if status == "successful":
        if revision is None:
            status, rc = "failed", rc or 1
        else:
            playbooks = find_playbooks(cache / "repo")
    return SyncResult(rc=rc, status=status, events=follower.events, revision=revision,
                      playbooks=playbooks, ee_digest=image_digest(sync_ee()))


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
    except (OSError, yaml.YAMLError, RecursionError):
        return False
    return (isinstance(data, list) and bool(data)
            and all(isinstance(p, dict) and PLAY_KEYS & p.keys() for p in data))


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


def extract(project_id: str, revision: str, dest: Path, ee_uid: int) -> None:
    """Unpack the commit into dest (which must not exist yet)."""
    if not REVISION_RE.match(revision):
        raise ProjectError(f"invalid commit {revision!r}")
    cache = cache_root() / project_id
    if not (cache / "repo").is_dir():
        raise ProjectError("this worker has no copy of the project: sync the project")
    cmd = [podman(), "run", "--rm", "-i", "--network", "none", "--pull=never",
           "--userns", f"keep-id:uid={ee_uid},gid={ee_uid}",
           "-v", f"{cache}:{CACHE_MOUNT}:ro,z", sync_ee(),
           "git", "-c", f"safe.directory={CACHE_MOUNT}/repo", "-C", f"{CACHE_MOUNT}/repo",
           "archive", "--format=tar", f"{revision}^{{commit}}"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    dest.mkdir(mode=0o700)
    try:
        with tarfile.open(fileobj=proc.stdout, mode="r|") as tar:
            tar.extractall(dest, filter="data")
    except tarfile.TarError as e:
        proc.kill()
        proc.wait()
        err = proc.stderr.read().decode(errors="replace")
        shutil.rmtree(dest, ignore_errors=True)
        if "not a valid" in err or "Not a valid" in err or "unknown revision" in err:
            raise ProjectError(f"commit {revision[:12]} is not in this worker's copy of the project: "
                               "sync the project") from None
        raise ProjectError(f"couldn't extract commit {revision[:12]}: {err.strip()[-500:] or e}") from None
    err = proc.stderr.read().decode(errors="replace")
    if proc.wait() != 0:
        shutil.rmtree(dest, ignore_errors=True)
        raise ProjectError(f"couldn't extract commit {revision[:12]}: {err.strip()[-500:]}")
