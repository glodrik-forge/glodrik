"""Which hosts a job may connect to (docs: design/credentials-and-jump-hosts.md, Scope).

The planned hosts are every host the playbook's plays match after the limit,
as `ansible-playbook --list-hosts` reports it in the job's own EE, plus the
delegation targets declared on the template. The broker opens their
connections at once; the job records them.

The scope, the hosts that may get a connection and a become password: by
default every host of the inventory, plus hosts added at run time with
add_host (the broker resolves those itself). With strict scope only the
planned hosts.
"""

from __future__ import annotations

import re
import subprocess

from .spec import JobSpec

_HOSTS_HEADER = re.compile(r"^\s+hosts \(\d+\):\s*$")
_HOST_LINE = re.compile(r"^\s{6}(\S+)\s*$")


def parse_list_hosts(output: str) -> set[str]:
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


def compute(spec: JobSpec, list_hosts_cmd: list[str]) -> set[str]:
    """Run the list-hosts command (in the EE) and add the declared delegates."""
    r = subprocess.run(list_hosts_cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"could not list the play's hosts:\n{r.stdout[-2000:]}{r.stderr[-2000:]}")
    matched = parse_list_hosts(r.stdout)
    # Ansible's implicit localhost runs in the EE itself and needs no connection.
    if "localhost" not in spec.hosts:
        matched.discard("localhost")
    unknown = matched - spec.hosts.keys()
    if unknown:
        raise RuntimeError(f"--list-hosts returned hosts not in the inventory: {sorted(unknown)}")
    return matched | set(spec.delegate_hosts)
