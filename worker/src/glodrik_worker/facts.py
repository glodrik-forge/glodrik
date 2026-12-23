# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The fact cache of a playbook job (spec.FactCache): Ansible's jsonfile cache, filled with the hosts' stored facts
before the playbook, read back after it; what the playbook gathered or changed goes to the API with the job's end.
ansible-runner sets the cache itself, in the job's artifacts (artifacts/<job>/fact_cache), and keeps what's there.

ansible-core 2.19 and later name a host's file s1_<host> and keep the facts as JSON text in it ({"__payload__": …}),
with values a playbook set (set_fact cacheable) tagged ({"value": …, "__ansible_type": …}); earlier ones name it
<host> and keep the facts as they are. Both are written, so either finds its own; each file's time is when the facts
were gathered, so Ansible leaves out those older than the timeout itself."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .spec import FactCache

PREFIX = "s1_"
PAYLOAD = "__payload__"
TAG = "__ansible_type"


def directory(eedir: Path, job_id: str) -> Path:
    return eedir / "artifacts" / job_id / "fact_cache"


def env(cache: FactCache) -> dict[str, str]:
    """The playbook's environment for the cache (ansible-runner sets the plugin and its place)."""
    return {"ANSIBLE_CACHE_PLUGIN_TIMEOUT": str(cache.timeout)}


def write(eedir: Path, job_id: str, cache: FactCache) -> None:
    """The stored facts as the cache's files; the directories are the EE's to write in."""
    where = directory(eedir, job_id)
    where.mkdir(mode=0o700, parents=True)
    for host, facts in cache.facts.items():
        at = cache.gathered.get(host)
        for path, content in ((where / host, facts), (where / f"{PREFIX}{host}", {PAYLOAD: json.dumps(facts)})):
            path.write_text(json.dumps(content))
            path.chmod(0o600)
            if at is not None:
                os.utime(path, (at, at))


def read(eedir: Path, job_id: str, cache: FactCache, hosts: set[str], mask: Callable[[Any], Any]) -> dict[str, dict]:
    """The facts the playbook gathered or changed, masked as the output (the stored ones are too), of the hosts given
    (the inventory's), by host: a host's newer-format file wins over the older one, and facts the same as stored
    are left out, and so are empty ones."""
    where = directory(eedir, job_id)
    out: dict[str, dict] = {}
    for host in sorted(hosts):
        stored = cache.facts.get(host)
        found = _load(where / f"{PREFIX}{host}", True, mask)
        if found is None or found == stored:
            found = _load(where / host, False, mask)
        if found and found != stored:  # empty: Ansible's for a host whose facts were too old, not new ones
            out[host] = found
    return out


def _load(path: Path, payload: bool, mask: Callable[[Any], Any]) -> dict | None:
    try:
        data = json.loads(path.read_text())
        if payload:
            data = json.loads(data[PAYLOAD])
    except OSError, ValueError, KeyError, TypeError:
        return None
    data = mask(untag(data))
    return data if isinstance(data, dict) else None


def untag(value: Any) -> Any:
    """Values without Ansible's tags: a tagged value is its value."""
    if isinstance(value, dict):
        if TAG in value:
            return untag(value["value"]) if "value" in value else {k: untag(v) for k, v in value.items() if k != TAG}
        return {k: untag(v) for k, v in value.items()}
    if isinstance(value, list):
        return [untag(v) for v in value]
    return value
