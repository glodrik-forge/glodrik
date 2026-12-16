# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Which hosts a job may connect to (docs: design/credentials-and-jump-hosts.md, Scope).

The planned hosts are every host the playbook's plays match after the limit,
as `ansible-playbook --list-hosts` reports it in the job's own EE, plus the
delegation targets declared on the template. Those are Ansible host patterns
(names, groups, wildcards, ~regex, ! and &), read together like a play's
hosts and resolved by `ansible --list-hosts` in the same EE, so the semantics
are Ansible's own; the limit doesn't apply to them. The broker opens their
connections at once; the job records them.

The scope, the hosts that may get a connection and a become password: by
default every host of the inventory, plus hosts added at run time with
add_host (the broker resolves those itself). With strict scope only the
planned hosts.
"""

from __future__ import annotations

import re
import subprocess

from . import containers
from .containers import Container
from .spec import PATTERN_CHARS, JobSpec

_HOSTS_HEADER = re.compile(r"^\s+hosts \(\d+\):\s*$")
_HOST_LINE = re.compile(r"^\s+(\S+)\s*$")


def parse_list_hosts(output: str) -> set[str]:
    """The hosts of `ansible-playbook --list-hosts` (every play) or `ansible --list-hosts`."""
    hosts, collecting = set(), False
    for line in output.splitlines():
        if _HOSTS_HEADER.match(line):
            collecting = True
        elif collecting and (m := _HOST_LINE.match(line)):
            hosts.add(m.group(1))
        else:
            collecting = False
    return hosts


def allowed(spec: JobSpec, planned: set[str]) -> set[str]:
    """The inventory hosts that may get a connection."""
    return set(planned) if spec.scope == "strict" else set(spec.hosts)


def delegate_pattern(spec: JobSpec) -> str | None:
    """The delegate entries as one pattern for `ansible`, or None when they are all known host names
    (no need to ask Ansible)."""
    if all(not (PATTERN_CHARS & set(d)) and d in spec.hosts for d in spec.delegate_hosts):
        return None
    return ",".join(spec.delegate_hosts)


def _run(c: Container, what: str, session: containers.Session) -> set[str]:
    with session(c) as cmd:
        r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"could not list {what}:\n{r.stdout[-2000:]}{r.stderr[-2000:]}")
    return parse_list_hosts(r.stdout)


def compute(
    spec: JobSpec,
    list_hosts_cmd: Container,
    delegates_cmd: Container | None = None,
    warnings: list[str] | None = None,
    session: containers.Session = containers.session,
) -> set[str]:
    """Run the list-hosts command (in the EE; session: where) and add the declared delegates: the command for
    their pattern if delegate_pattern() gave one, otherwise their names."""
    matched = _run(list_hosts_cmd, "the play's hosts", session)
    if delegates_cmd is None:
        delegates = set(spec.delegate_hosts)
    else:
        delegates = _run(delegates_cmd, "the delegate hosts", session)
        if not delegates and warnings is not None:
            warnings.append(f"The delegate hosts {', '.join(spec.delegate_hosts)} match no host of the inventory.")
    hosts = matched | delegates
    # Ansible's implicit localhost runs in the EE itself and needs no connection.
    if "localhost" not in spec.hosts:
        hosts.discard("localhost")
    unknown = hosts - spec.hosts.keys()
    if unknown:
        raise RuntimeError(f"--list-hosts returned hosts not in the inventory: {sorted(unknown)}")
    return hosts
