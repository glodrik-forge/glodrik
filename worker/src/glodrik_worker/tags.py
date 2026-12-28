# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The tags of a synced commit's playbooks: what `ansible-playbook
--list-tags` reports per play, run after a successful sync in the management EE without network, with the
project's roles and collections and the installed requirements on the paths as a job has them.

Ansible lists the tags of a play and of its tasks, including statically imported ones (import_tasks,
import_role, roles:); dynamically included files (include_tasks, include_role) only show the include's own tags.
A playbook Ansible can't load without running it (a role or collection only the job's EE has, a vault-encrypted
vars file) gets its error instead.

All playbooks go into one ansible-playbook first; if any fails, they're listed one by one (one container) within a
time budget (PARALLEL at a time), so one broken playbook doesn't cost the others theirs.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from . import containers
from .containers import Container, Mount
from .jobdir import CONTENT_DIR, DEFAULT_COLLECTIONS, DEFAULT_ROLES

BATCH_TIMEOUT = 180
ONE_BY_ONE_BUDGET = 240  # seconds for the one-by-one pass, inside the container
MAX_TAGS = 200
MAX_TAG = 100
MAX_ERROR = 300

_PLAYBOOK = re.compile(r"^playbook: (.+)$")
_PLAY = re.compile(r"^\s+play #\d+ \((.*?)\): (.*?)\s*\tTAGS: \[(.*)\]\s*$")
_TASK_TAGS = re.compile(r"^\s+TASK TAGS: \[(.*)\]\s*$")
_MARK = "::glodrik-playbook "
_RC = "::glodrik-rc "


def _split(tags: str) -> list[str]:
    return [t[:MAX_TAG] for t in (x.strip() for x in tags.split(",")) if t][:MAX_TAGS]


def parse_list_tags(output: str) -> dict[str, list[dict]]:
    """{playbook as given: [{"play": its name (or hosts), "tags": every tag of the play and its tasks}]}."""
    out: dict[str, list[dict]] = {}
    plays: list[dict] | None = None
    for line in output.splitlines():
        if m := _PLAYBOOK.match(line):
            plays = out.setdefault(m.group(1).strip(), [])
        elif plays is not None and (m := _PLAY.match(line)):
            plays.append({"play": (m.group(2) or m.group(1)).strip()[:MAX_ERROR], "tags": _split(m.group(3))})
        elif plays and (m := _TASK_TAGS.match(line)):
            plays[-1]["tags"] = sorted(set(plays[-1]["tags"]) | set(_split(m.group(1))))[:MAX_TAGS]
    return out


def error_of(output: str) -> str:
    """Ansible's error message, its first line ("[ERROR]: …" since 2.19, "ERROR! …" before)."""
    for line in output.splitlines():
        for prefix in ("[ERROR]: ", "ERROR! "):
            if line.startswith(prefix):
                return line[len(prefix) :].strip()[:MAX_ERROR]
    lines = [x.strip() for x in output.splitlines() if x.strip() and not x.startswith("[WARNING]")]
    return (lines[-1] if lines else "ansible-playbook failed")[:MAX_ERROR]


def parse_one_by_one(output: str) -> dict[str, dict]:
    """{playbook: {"tags": [...]} or {"error": "..."}} from the one-by-one pass's marked output."""
    out: dict[str, dict] = {}
    for chunk in output.split(_MARK)[1:]:
        path, _, rest = chunk.partition("\n")
        body, _, rc = rest.rpartition(_RC)
        if not rc.strip():
            continue  # cut off by the budget
        if rc.strip().split()[0] == "0":
            out[path.strip()] = {"tags": parse_list_tags(body).get(path.strip(), [])}
        else:
            out[path.strip()] = {"error": error_of(body)}
    return out


def command(cache: Path, ee_uid: int, image: str, installed: bool, name: str, args: list[str]) -> Container:
    from .projects import CACHE_MOUNT  # the project's cache, mounted as the sync mounts it

    install = f"{CACHE_MOUNT}/.install/{CONTENT_DIR}"
    roles = f"{CACHE_MOUNT}/repo/roles" + (f":{install}/roles" if installed else "")
    collections = f"{CACHE_MOUNT}/repo/collections" + (f":{install}/collections" if installed else "")
    env = {
        "ANSIBLE_ROLES_PATH": f"{roles}:{DEFAULT_ROLES}",
        "ANSIBLE_COLLECTIONS_PATH": f"{collections}:{DEFAULT_COLLECTIONS}",
        "ANSIBLE_HOME": "/tmp/.ansible",  # noqa: S108
        "ANSIBLE_LOCAL_TEMP": "/tmp/.ansible/tmp",  # noqa: S108
        "ANSIBLE_NOCOLOR": "1",
        "ANSIBLE_LOCALHOST_WARNING": "False",
        "ANSIBLE_INVENTORY_UNPARSED_WARNING": "False",
        "ANSIBLE_DEPRECATION_WARNINGS": "False",
    }
    return Container(
        image,
        tuple(args),
        name=name,
        uid=ee_uid,
        stdin=True,
        network=containers.NO_NETWORK,
        own_image=True,
        mounts=(Mount(cache, CACHE_MOUNT, read_only=True, shared=True),),
        workdir=f"{CACHE_MOUNT}/repo",
        env=tuple(env.items()),
    )


PARALLEL = 4  # playbooks listed at once in the one-by-one pass
# Each playbook's output goes to a file of its own while PARALLEL run at once, then all are printed in order with
# markers; playbooks not started within the budget are left out.
ONE_BY_ONE = (
    f"end=$(( $(date +%s) + {ONE_BY_ONE_BUDGET} )); d=$(mktemp -d); i=0; n=0; "
    f'for p; do [ "$(date +%s)" -ge "$end" ] && break; i=$((i+1)); '
    f'( ansible-playbook --list-tags -i localhost, -- "$p" > "$d/$i" 2>&1; echo $? > "$d/$i.rc" ) & '
    f'n=$((n+1)); [ "$n" -ge {PARALLEL} ] && {{ wait; n=0; }}; done; wait; '
    f'i=0; for p; do i=$((i+1)); [ -f "$d/$i.rc" ] || continue; printf "\n{_MARK}%s\n" "$p"; cat "$d/$i"; '
    f'printf "{_RC}%s\n" "$(cat "$d/$i.rc")"; done'
)


def _run(c: Container, timeout: int) -> tuple[int | None, str, str]:
    """rc (None: timed out, the container removed), stdout and stderr."""
    with containers.session(c) as cmd:
        proc = subprocess.Popen(
            cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace"
        )
        try:
            out, err = proc.communicate(timeout=timeout)
            return proc.returncode, out, err
        except subprocess.TimeoutExpired:
            containers.remove(c.name or "")
            proc.kill()
            out, err = proc.communicate()
            return None, out, err


def add(playbooks: list[dict], cache: Path, ee_uid: int, image: str, installed: bool, job_id: str) -> str | None:
    """Sets each catalog playbook's "tags" ([{"play", "tags"}]) or "tags_error"; neither for those the budget
    didn't reach. Never fails the sync: returns why none could be listed."""
    paths = [pb["path"] for pb in playbooks]
    if not paths:
        return None
    name = f"glodrik-job-{job_id}-tags"
    try:
        rc, out, err = _run(
            command(
                cache,
                ee_uid,
                image,
                installed,
                name,
                ["ansible-playbook", "--list-tags", "-i", "localhost,", "--", *paths],
            ),
            BATCH_TIMEOUT,
        )
        if rc == 0:
            found = parse_list_tags(out)
            results = {p: {"tags": found.get(p, [])} for p in paths}
        else:
            rc, out, err = _run(
                command(cache, ee_uid, image, installed, name, ["sh", "-c", ONE_BY_ONE, "sh", *paths]),
                ONE_BY_ONE_BUDGET + 60,
            )
            results = parse_one_by_one(out)
            if not results:
                return containers.message(err) or (
                    "It took too long" if rc is None else f"The container stopped without a result (exit status {rc})"
                )
    except (OSError, containers.PodmanError) as e:
        return str(e)
    for pb in playbooks:
        r = results.get(pb["path"])
        if r is None:
            continue
        if "error" in r:
            pb["tags_error"] = r["error"]
        else:
            pb["tags"] = r["tags"][:50]
    return None
