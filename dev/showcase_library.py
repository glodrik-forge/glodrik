# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Library's content for dev/showcase.py: the fictional Acme's collections and roles, and public collections.

Acme's are written down here and packed as ansible-galaxy would. The public ones (PUBLIC) are the management EE's own
copies, packed again under their versions there and a few made-up earlier ones. prepare() runs both through Glodrik's
import (worker: scripts/library_import.py) in that EE without network, so READMEs, contents, documentation and import
logs are what a worker would report.

This file also runs in the EE, as the packer of the public collections: standard library only.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import subprocess
import sys
import tarfile
import tempfile
from dataclasses import dataclass
from pathlib import Path
from textwrap import dedent

REPO = Path(__file__).resolve().parents[1]
IMPORTER = REPO / "worker" / "src" / "glodrik_worker" / "scripts" / "library_import.py"
COPYRIGHT = "# Copyright Acme Corporation\n"
GIT = "https://gitlab.acme.example/infra"

# Public collections by the remote source that brings them, with earlier versions before the EE's own.
PUBLIC = {
    "ansible.posix": ["2.2.0", "2.2.1"],
    "ansible.windows": ["3.8.0", "3.9.0"],
    "microsoft.ad": ["1.11.0", "1.12.0"],
    "microsoft.iis": ["1.2.0"],
    "community.crypto": ["3.5.0"],
    "community.general": ["14.0.0", "14.0.1"],
    "community.library_inventory_filtering_v1": [],
    "community.postgresql": ["5.1.0", "5.1.2"],
    "community.windows": ["3.2.0"],
}


def _t(text: str) -> str:
    return dedent(text).lstrip("\n")


def _module(name: str, short: str, description: str, options: str, examples: str, returned: str) -> str:
    """A module's documentation (the code doesn't matter: nothing runs it). options, examples and returned: YAML."""

    def block(text: str, by: int) -> str:
        return "".join(" " * by + line if line.strip() else line for line in _t(text).splitlines(keepends=True))

    return (
        COPYRIGHT
        + f'DOCUMENTATION = r"""\nmodule: {name}\nshort_description: {short}\ndescription:\n  - {description}\n'
        + f'author:\n  - Acme IT operations\noptions:\n{block(options, 2)}"""\n\n'
        + f'EXAMPLES = r"""\n{_t(examples)}"""\n\nRETURN = r"""\n{_t(returned)}"""\n'
    )


def _role(
    name: str,
    description: str,
    options: dict[str, tuple[str, str, object]],
    example: str,
    tags: list[str],
    platforms: list[str],
    namespace: str,
    dependencies: tuple[str, ...] = (),
    readme: str = "",
) -> dict[str, str]:
    """A role's files. options: name -> (type, description, default, or ... if it's required)."""
    title = name.replace("_", " ")
    rows = "".join(
        f"| `{k}` | {t} | {'required' if d is ... else '`' + json.dumps(d) + '`'} | {text} |\n"
        for k, (t, text, d) in options.items()
    )
    specs = {
        "argument_specs": {
            "main": {
                "short_description": description,
                "options": {
                    k: {"type": t, "description": text, **({"required": True} if d is ... else {"default": d})}
                    for k, (t, text, d) in options.items()
                },
            }
        }
    }
    meta = {
        "galaxy_info": {
            "namespace": namespace,
            "role_name": name,
            "author": "Acme IT operations",
            "description": description,
            "company": "Acme Corporation",
            "license": "GPL-3.0-or-later",
            "min_ansible_version": "2.18",
            "platforms": [{"name": p, "versions": ["all"]} for p in platforms],
            "galaxy_tags": tags,
        },
        "dependencies": [{"role": d} for d in dependencies],
    }
    defaults = "".join(f"{k}: {json.dumps(d)}\n" for k, (_t2, _d2, d) in options.items() if d is not ...)
    return {
        "README.md": f"# {title}\n\n{description}.\n\n{_t(readme)}\n"
        f"## Variables\n\n| Variable | Type | Default | Description |\n| --- | --- | --- | --- |\n{rows}\n"
        f"## Example\n\n```yaml\n{_t(example)}```\n\n## License\n\nGPL-3.0-or-later\n",
        # JSON is YAML too
        "meta/main.yml": json.dumps(meta, indent=2) + "\n",
        "meta/argument_specs.yml": json.dumps(specs, indent=2) + "\n",
        "defaults/main.yml": "---\n" + defaults,
        "tasks/main.yml": "---\n- name: Include the tasks\n  ansible.builtin.include_tasks: install.yml\n",
        "tasks/install.yml": "---\n[]\n",
    }


def _in(role: str, files: dict[str, str]) -> dict[str, str]:
    return {f"roles/{role}/{path}": text for path, text in files.items()}


@dataclass
class Content:
    kind: str  # collection or role
    name: str  # namespace.name
    versions: list[str]
    files: dict[str, str]
    info: dict


@dataclass
class Imported:
    """A version as the showcase files it: its tarball, its manifest and what the import found and logged."""

    kind: str
    name: str
    version: str
    data: bytes
    manifest: dict
    result: dict
    log: list[str]

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.data).hexdigest()


def _collection(
    name: str, versions: list[str], description: str, tags: list[str], deps: dict, files: dict[str, str]
) -> Content:
    info = {
        "authors": ["Acme IT operations"],
        "readme": "README.md",
        "description": description,
        "tags": tags,
        "license": ["GPL-3.0-or-later"],
        "license_file": None,
        "dependencies": deps,
        "repository": f"{GIT}/{name.replace('.', '-')}",
        "documentation": f"{GIT}/{name.replace('.', '-')}/-/wikis/home",
        "homepage": f"{GIT}/{name.replace('.', '-')}",
        "issues": f"{GIT}/{name.replace('.', '-')}/-/issues",
    }
    files = {"meta/runtime.yml": '---\nrequires_ansible: ">=2.18.0"\n', **files}
    return Content("collection", name, versions, files, info)


TOOLKIT = _collection(
    "acme.toolkit",
    ["1.3.0", "1.4.0", "1.5.0"],
    "What every Acme team needs: the CMDB, maintenance windows and change tickets",
    ["acme", "cmdb", "monitoring", "tools"],
    {},
    {
        "README.md": _t("""
            # Acme toolkit

            Modules and filters every team at Acme uses: CMDB records, maintenance windows and change tickets.

            ## Contents

            | Name | Type | What it does |
            | --- | --- | --- |
            | `acme.toolkit.cmdb_host` | module | Keeps a server's CMDB record up to date |
            | `acme.toolkit.maintenance` | module | Silences the monitoring during changes |
            | `acme.toolkit.change_ticket` | module | Opens and closes change tickets |
            | `acme.toolkit.cost_center` | filter | Finds the cost center of a service |

            ## Install

            ```yaml
            collections:
              - name: acme.toolkit
                version: ">=1.5.0"
            ```

            ## Use it

            ```yaml
            - name: Silence the monitoring for an hour
              acme.toolkit.maintenance:
                host: "{{ inventory_hostname }}"
                minutes: 60
                comment: Monthly patches
              delegate_to: localhost
            ```

            :bulb: The modules read the server and the token from `ACME_API_URL` and `ACME_API_TOKEN`: add them as an
            application credential to the template.
            """),
        "plugins/modules/cmdb_host.py": _module(
            "cmdb_host",
            "Keep a server's CMDB record up to date",
            "Creates or updates the record of a server in the CMDB, and retires it when the server is gone.",
            """
            name:
              description: The server's name, as in the inventory.
              type: str
              required: true
            owner:
              description: The team that runs the server.
              type: str
            service:
              description: The business service the server belongs to.
              type: str
            environment:
              description: Where the server belongs.
              type: str
              choices: [production, staging, development]
              default: production
            state:
              description: V(retired) keeps the record, marked as gone.
              type: str
              choices: [present, retired]
              default: present
            """,
            """
            - name: Record the server
              acme.toolkit.cmdb_host:
                name: "{{ inventory_hostname }}"
                owner: Linux
                service: shop
              delegate_to: localhost
            """,
            """
            record:
              description: The record after the change.
              returned: success
              type: dict
              sample: {id: 4711, name: web-01, owner: Linux, service: shop}
            """,
        ),
        "plugins/modules/maintenance.py": _module(
            "maintenance",
            "Set a maintenance window in the monitoring",
            "Silences a host's alerts for a while, or ends its window early.",
            """
            host:
              description: The host to silence.
              type: str
              required: true
            minutes:
              description: How long the window lasts.
              type: int
              default: 30
            comment:
              description: Why, shown to the people on call.
              type: str
            state:
              description: V(absent) ends the window now.
              type: str
              choices: [present, absent]
              default: present
            """,
            """
            - name: Silence the host while it restarts
              acme.toolkit.maintenance:
                host: "{{ inventory_hostname }}"
                minutes: 15
                comment: Rolling reboot
              delegate_to: localhost
            """,
            """
            until:
              description: When the window ends.
              returned: when O(state=present)
              type: str
              sample: "2026-12-01T22:45:00+01:00"
            """,
        ),
        "plugins/modules/change_ticket.py": _module(
            "change_ticket",
            "Open and close change tickets",
            "Opens a change ticket before work on production starts, and closes it with the result.",
            """
            title:
              description: What changes.
              type: str
              required: true
            risk:
              description: How risky the change is. V(high) needs an approval before the module returns.
              type: str
              choices: [low, medium, high]
              default: low
            state:
              description: Whether the ticket is open or closed.
              type: str
              choices: [open, closed]
              default: open
            """,
            """
            - name: Open a change
              acme.toolkit.change_ticket:
                title: Deploy shop {{ shop_version }}
                risk: medium
              register: change
              delegate_to: localhost
            """,
            """
            number:
              description: The ticket's number.
              returned: success
              type: str
              sample: CHG-20418
            """,
        ),
        "plugins/filter/cost_center.py": COPYRIGHT
        + "class FilterModule:\n    def filters(self):\n        return {'cost_center': lambda v: 'IT-4200'}\n",
        "plugins/filter/cost_center.yml": _t("""
            DOCUMENTATION:
              name: cost_center
              short_description: The cost center of a service
              description: Looks up the cost center a service is billed to.
              options:
                _input:
                  description: The service's name.
                  type: str
                  required: true
            EXAMPLES: |
              center: "{{ 'shop' | acme.toolkit.cost_center }}"
            RETURN:
              _value:
                description: The cost center.
                type: str
            """),
    },
)

LINUX = _collection(
    "acme_linux.baseline",
    ["2.0.0", "2.1.0", "2.2.0", "2.3.0"],
    "Acme's baseline for Linux servers: SSH, time, users, updates and CIS Level 1",
    ["linux", "hardening", "cis", "ssh"],
    {"ansible.posix": ">=2.0.0", "community.general": ">=13.0.0"},
    {
        "README.md": _t("""
            # Linux baseline

            How every Linux server at Acme is set up. The Linux team keeps it, and it runs on production every 6 hours.

            ## Roles

            - **common**: base packages, message of the day, locale
            - **sshd**: a hardened SSH daemon, keys only
            - **chrony**: Acme's time servers
            - **cis**: checks and fixes for CIS Level 1

            ## Example

            ```yaml
            - name: Baseline configuration
              hosts: all
              become: true
              roles:
                - acme_linux.baseline.common
                - acme_linux.baseline.sshd
                - acme_linux.baseline.chrony
            ```

            ## Supported systems

            | System | Versions |
            | --- | --- |
            | Rocky Linux | 9, 10 |
            | Red Hat Enterprise Linux | 9, 10 |
            | Debian | 13 |

            ## Changes in 2.3.0

            - `sshd`: post-quantum key exchange by default
            - `cis`: a report per host, as JSON
            """),
        "playbooks/baseline.yml": "---\n- name: Baseline\n  hosts: all\n  roles:\n    - acme_linux.baseline.common\n",
        "playbooks/cis_audit.yml": "---\n- name: CIS audit\n  hosts: all\n  roles:\n    - acme_linux.baseline.cis\n",
        "plugins/modules/reboot_required.py": _module(
            "reboot_required",
            "Check whether a server needs a reboot",
            "Compares the running kernel and libraries with the installed ones.",
            """
            services:
              description: Also look for services that still use old libraries.
              type: bool
              default: true
            """,
            """
            - name: Does it need a reboot?
              acme_linux.baseline.reboot_required:
              register: reboot
            """,
            """
            required:
              description: Whether the server needs a reboot.
              returned: always
              type: bool
            reasons:
              description: The packages that need it.
              returned: always
              type: list
              elements: str
              sample: [kernel, glibc]
            """,
        ),
        **_in(
            "common",
            _role(
                "common",
                "Base packages, message of the day and locale",
                {
                    "common_packages": ("list", "Packages every server has", ["vim-enhanced", "tmux", "tcpdump"]),
                    "common_motd": ("str", "The message of the day", "Managed by Glodrik"),
                    "common_locale": ("str", "The system's locale", "en_US.UTF-8"),
                },
                "- hosts: all\n  roles:\n    - acme_linux.baseline.common\n",
                ["system"],
                ["EL", "Debian"],
                "acme_linux",
            ),
        ),
        **_in(
            "sshd",
            _role(
                "sshd",
                "A hardened SSH daemon that takes keys only",
                {
                    "sshd_port": ("int", "The port it listens on", 22),
                    "sshd_allow_groups": ("list", "Groups that may log in", ["ops", "ansible"]),
                    "sshd_permit_root": ("bool", "Whether root may log in", False),
                },
                "- hosts: all\n  roles:\n    - role: acme_linux.baseline.sshd\n      sshd_allow_groups: [ops]\n",
                ["ssh", "hardening"],
                ["EL", "Debian"],
                "acme_linux",
            ),
        ),
        **_in(
            "chrony",
            _role(
                "chrony",
                "Acme's time servers",
                {"chrony_servers": ("list", "The time servers", ["ntp1.acme.example", "ntp2.acme.example"])},
                "- hosts: all\n  roles:\n    - acme_linux.baseline.chrony\n",
                ["ntp"],
                ["EL", "Debian"],
                "acme_linux",
            ),
        ),
        **_in(
            "cis",
            _role(
                "cis",
                "Checks and fixes for CIS Level 1",
                {
                    "cis_fix": ("bool", "Fix what fails instead of reporting it", False),
                    "cis_skip": ("list", "Rules to leave out, by their number", []),
                    "cis_report_dir": ("path", "Where the reports go", "/var/log/cis"),
                },
                "- hosts: all\n  roles:\n    - role: acme_linux.baseline.cis\n      cis_fix: true\n",
                ["cis", "audit"],
                ["EL"],
                "acme_linux",
            ),
        ),
    },
)

WINDOWS = _collection(
    "acme_windows.server",
    ["1.0.0", "1.1.0", "1.2.0"],
    "Acme's Windows servers: baseline, updates, IIS sites and service accounts",
    ["windows", "iis", "active_directory", "updates"],
    {"ansible.windows": ">=3.0.0", "microsoft.ad": ">=1.10.0", "microsoft.iis": ">=1.2.0"},
    {
        "README.md": _t("""
            # Windows servers

            Everything the Windows team needs to run Acme's servers from Glodrik: no scripts on file shares, no RDP.

            ## Roles

            - **baseline**: security policy, Defender, event logs and time
            - **updates**: installs updates ring by ring and restarts if needed
            - **iis_site**: a website with its application pool and certificate

            ## Modules

            | Module | What it does |
            | --- | --- |
            | `win_update_report` | Lists missing updates with their severity |
            | `win_service_account` | Gives a service a group managed service account |
            | `win_defender_status` | Reads Defender's signatures and last scan |

            ## Example

            ```yaml
            - name: Install updates
              hosts: ring1
              roles:
                - role: acme_windows.server.updates
                  updates_categories: [SecurityUpdates, CriticalUpdates]
                  updates_reboot: true
            ```

            ## Requirements

            - Windows Server 2022 or 2025, reachable over WinRM with HTTPS
            - A domain account with administrator rights on the servers
            """),
        "playbooks/baseline.yml": "---\n- name: Baseline\n  hosts: all\n  roles:\n    - acme_windows.server.baseline\n",
        "playbooks/updates.yml": "---\n- name: Updates\n  hosts: all\n  roles:\n    - acme_windows.server.updates\n",
        "plugins/modules/win_update_report.ps1": COPYRIGHT + "#AnsibleRequires -CSharpUtil Ansible.Basic\n",
        "plugins/modules/win_update_report.py": _module(
            "win_update_report",
            "List the updates a Windows server misses",
            "Asks Windows Update or WSUS for missing updates, without installing anything.",
            """
            categories:
              description: The categories to look for.
              type: list
              elements: str
              default: [SecurityUpdates, CriticalUpdates]
            server:
              description: V(wsus) asks the server's WSUS, V(microsoft) Windows Update.
              type: str
              choices: [wsus, microsoft]
              default: wsus
            """,
            """
            - name: What is missing?
              acme_windows.server.win_update_report:
              register: report

            - name: Show it
              ansible.builtin.debug:
                var: report.updates
            """,
            """
            updates:
              description: The missing updates.
              returned: always
              type: list
              elements: dict
              sample: [{kb: KB5072033, severity: Critical, size_mb: 812}]
            """,
        ),
        "plugins/modules/win_service_account.ps1": COPYRIGHT + "#AnsibleRequires -CSharpUtil Ansible.Basic\n",
        "plugins/modules/win_service_account.py": _module(
            "win_service_account",
            "Give a service a group managed service account",
            "Installs a group managed service account on the server and lets a Windows service run as it.",
            """
            service:
              description: The service's name.
              type: str
              required: true
            account:
              description: The account, such as V(ACME\\\\svc-intranet$).
              type: str
              required: true
            restart:
              description: Restart the service if its account changed.
              type: bool
              default: true
            """,
            """
            - name: Run the intranet's worker as its own account
              acme_windows.server.win_service_account:
                service: AcmeIntranetWorker
                account: ACME\\svc-intranet$
            """,
            """
            previous:
              description: The account before the change.
              returned: changed
              type: str
              sample: LocalSystem
            """,
        ),
        "plugins/modules/win_defender_status.ps1": COPYRIGHT + "#AnsibleRequires -CSharpUtil Ansible.Basic\n",
        "plugins/modules/win_defender_status.py": _module(
            "win_defender_status",
            "Read Microsoft Defender's state",
            "Returns the age of the signatures, the last scan and whether real-time protection is on.",
            """
            max_signature_age:
              description: Fail if the signatures are older, in days. V(0) never fails.
              type: int
              default: 0
            """,
            """
            - name: Signatures must be fresh
              acme_windows.server.win_defender_status:
                max_signature_age: 3
            """,
            """
            signature_age:
              description: The signatures' age in days.
              returned: always
              type: int
              sample: 0
            """,
        ),
        **_in(
            "baseline",
            _role(
                "baseline",
                "Security policy, Defender, event logs and time",
                {
                    "baseline_smb1": ("bool", "Whether SMBv1 stays on", False),
                    "baseline_eventlog_mb": ("int", "Size of the security event log", 1024),
                    "baseline_timezone": ("str", "The time zone", "W. Europe Standard Time"),
                },
                "- hosts: windows\n  roles:\n    - acme_windows.server.baseline\n",
                ["windows", "hardening"],
                ["Windows"],
                "acme_windows",
            ),
        ),
        **_in(
            "updates",
            _role(
                "updates",
                "Installs Windows updates ring by ring",
                {
                    "updates_categories": ("list", "What to install", ["SecurityUpdates", "CriticalUpdates"]),
                    "updates_reboot": ("bool", "Restart if an update needs it", True),
                    "updates_reboot_timeout": ("int", "Seconds to wait for the server", 3600),
                },
                "- hosts: ring1\n  roles:\n    - acme_windows.server.updates\n",
                ["windows", "updates"],
                ["Windows"],
                "acme_windows",
            ),
        ),
        **_in(
            "iis_site",
            _role(
                "iis_site",
                "A website in IIS with its application pool and certificate",
                {
                    "iis_site_name": ("str", "The site's name", ...),
                    "iis_site_host": ("str", "Its host name", ...),
                    "iis_site_path": ("path", "Its directory", "D:\\sites"),
                },
                "- hosts: iis\n  roles:\n    - role: acme_windows.server.iis_site\n"
                "      iis_site_name: intranet\n      iis_site_host: intranet.acme.example\n",
                ["windows", "iis"],
                ["Windows"],
                "acme_windows",
            ),
        ),
    },
)

SHOP = _collection(
    "acme_shop.release",
    ["4.1.0", "4.2.0"],
    "Releases of the Acme shop: download, migrate, switch and roll back",
    ["shop", "deployment", "nginx"],
    {"acme.toolkit": ">=1.4.0", "community.general": ">=13.0.0"},
    {
        "README.md": _t("""
            # Shop releases

            Deploys the Acme shop without downtime: every release gets a directory of its own, and a symbolic link
            switches between them.

            1. Download and unpack the release
            2. Run the database migrations, once
            3. Switch the link and restart
            4. Wait until `/health` answers

            Rolling back switches the link to the previous release.

            ```yaml
            - name: Deploy the shop
              hosts: web:app
              serial: 50%
              roles:
                - role: acme_shop.release.shop
                  shop_version: 4.21.0
            ```
            """),
        "playbooks/deploy.yml": "---\n- name: Deploy\n  hosts: all\n  roles:\n    - acme_shop.release.shop\n",
        "playbooks/rollback.yml": "---\n- name: Roll back\n  hosts: all\n  roles:\n    - acme_shop.release.shop\n",
        "plugins/modules/release_switch.py": _module(
            "release_switch",
            "Switch the running release",
            "Points the link to another release's directory, and keeps the last ones for a rollback.",
            """
            path:
              description: The directory with the releases.
              type: path
              default: /srv/shop
            version:
              description: The release to run. V(previous) rolls back.
              type: str
              required: true
            keep:
              description: How many releases stay on disk.
              type: int
              default: 5
            """,
            """
            - name: Roll back
              acme_shop.release.release_switch:
                version: previous
            """,
            """
            previous:
              description: The release that ran before.
              returned: changed
              type: str
              sample: 4.20.2
            """,
        ),
        **_in(
            "shop",
            _role(
                "shop",
                "The shop's frontend and API",
                {
                    "shop_version": ("str", "The release to deploy", ...),
                    "shop_migrate": ("bool", "Run the database migrations", True),
                    "shop_health_path": ("str", "What must answer before the next batch", "/health"),
                },
                "- hosts: web:app\n  roles:\n    - role: acme_shop.release.shop\n      shop_version: 4.21.0\n",
                ["shop"],
                ["EL"],
                "acme_shop",
            ),
        ),
    },
)

LEGACY = _collection(
    "acme.legacy_monitoring",
    ["0.9.4"],
    "Agents of the old monitoring. Use acme.toolkit instead",
    ["monitoring"],
    {},
    {
        "README.md": "# Legacy monitoring\n\nFor the old monitoring, which is switched off at the end of the year.\n"
        "Use `acme.toolkit.maintenance` instead.\n",
        "playbooks/remove_agent.yml": "---\n- name: Remove the agent\n  hosts: all\n  tasks: []\n",
    },
)


def _standalone(name: str, versions: list[str], files: dict[str, str]) -> Content:
    return Content("role", name, versions, files, {})


HAPROXY = _standalone(
    "acme_linux.haproxy",
    ["1.3.0", "1.4.0"],
    _role(
        "haproxy",
        "HAProxy with TLS, health checks and a status page",
        {
            "haproxy_frontends": ("list", "The addresses it listens on, with their backends", ...),
            "haproxy_backends": ("list", "Groups of servers behind it", ...),
            "haproxy_certificate": ("path", "The certificate and key, as one PEM file", "/etc/pki/haproxy.pem"),
            "haproxy_stats": ("bool", "Serve the status page on port 8404", True),
        },
        "- hosts: lb\n  roles:\n    - role: acme_linux.haproxy\n      haproxy_backends:\n"
        "        - name: shop\n          servers: \"{{ groups['web'] }}\"\n",
        ["haproxy", "loadbalancer", "tls", "web"],
        ["EL", "Debian"],
        "acme_linux",
        readme="The configuration is checked before HAProxy reloads, so a typo never takes the load balancer down.\n",
    ),
)
NODE_EXPORTER = _standalone(
    "acme_linux.node_exporter",
    ["2.4.0"],
    _role(
        "node_exporter",
        "Prometheus node exporter with TLS and a firewall rule",
        {
            "node_exporter_port": ("int", "The port it listens on", 9100),
            "node_exporter_collectors": ("list", "Extra collectors", ["systemd", "processes"]),
            "node_exporter_allow": ("list", "Addresses that may read the metrics", ["10.20.4.11"]),
        },
        "- hosts: all\n  roles:\n    - acme_linux.node_exporter\n",
        ["monitoring", "prometheus", "metrics"],
        ["EL", "Debian"],
        "acme_linux",
    ),
)
SQL_BACKUP = _standalone(
    "acme_windows.sql_backup",
    ["1.0.0"],
    _role(
        "sql_backup",
        "Backups of SQL Server databases to a file share",
        {
            "sql_backup_share": ("str", "The share the backups go to", ...),
            "sql_backup_databases": ("list", "The databases, all if empty", []),
            "sql_backup_keep_days": ("int", "Days to keep them", 14),
        },
        "- hosts: mssql\n  roles:\n    - role: acme_windows.sql_backup\n      sql_backup_share: '\\\\fs-01\\backup'\n",
        ["windows", "mssql", "backup"],
        ["Windows"],
        "acme_windows",
    ),
)
# From the database team's git repository, whose tags are the versions of both.
PGBOUNCER = _standalone(
    "acme_db.pgbouncer",
    ["1.0.0", "1.1.0", "1.2.0"],
    _role(
        "pgbouncer",
        "PgBouncer in front of PostgreSQL",
        {
            "pgbouncer_pool_mode": ("str", "When connections go back to the pool", "transaction"),
            "pgbouncer_max_clients": ("int", "Clients at once", 1000),
            "pgbouncer_databases": ("list", "The databases it serves", ...),
        },
        "- hosts: db\n  roles:\n    - role: acme_db.pgbouncer\n      pgbouncer_databases: [shop]\n",
        ["postgresql", "pgbouncer", "database"],
        ["EL"],
        "acme_db",
    ),
)
PG_EXPORTER = _standalone(
    "acme_db.postgres_exporter",
    ["1.1.0", "1.2.0"],
    _role(
        "postgres_exporter",
        "Prometheus metrics of PostgreSQL",
        {
            "postgres_exporter_port": ("int", "The port it listens on", 9187),
            "postgres_exporter_queries": ("path", "More queries, as a YAML file", "/etc/postgres_exporter.yml"),
        },
        "- hosts: db\n  roles:\n    - acme_db.postgres_exporter\n",
        ["postgresql", "monitoring", "prometheus"],
        ["EL"],
        "acme_db",
    ),
)

OWN = [TOOLKIT, LINUX, WINDOWS, SHOP, LEGACY, HAPROXY, NODE_EXPORTER, SQL_BACKUP, PGBOUNCER, PG_EXPORTER]
BROKEN = ("acme_windows.server", "1.1.0")  # its README was changed after the build: the import refuses it


def icon(color: str, shape: str) -> bytes:
    """A namespace's icon: a white drawing (SVG) on a rounded square."""
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
        f'<rect width="64" height="64" rx="14" fill="{color}"/>'
        f'<g fill="none" stroke="#fff" stroke-width="4" stroke-linecap="round" stroke-linejoin="round">{shape}</g>'
        "</svg>"
    ).encode()


ICONS = {
    "acme": icon("#1f5f8b", '<path d="M16 48 32 16l16 32M23 37h18"/>'),
    "acme_linux": icon(
        "#b45309", '<rect x="13" y="16" width="38" height="32" rx="4"/><path d="m21 27 6 5-6 5M32 38h10"/>'
    ),
    "acme_windows": icon(
        "#0369a1",
        '<rect x="14" y="14" width="15" height="15" rx="2"/><rect x="35" y="14" width="15" height="15" rx="2"/>'
        '<rect x="14" y="35" width="15" height="15" rx="2"/><rect x="35" y="35" width="15" height="15" rx="2"/>',
    ),
    "acme_shop": icon(
        "#15803d", '<path d="M13 17h6l5 22h20l5-16H21"/><circle cx="27" cy="48" r="2"/><circle cx="42" cy="48" r="2"/>'
    ),
    "acme_db": icon(
        "#0f766e",
        '<ellipse cx="32" cy="19" rx="16" ry="6"/>'
        '<path d="M16 19v26c0 3 7 6 16 6s16-3 16-6V19M16 32c0 3 7 6 16 6s16-3 16-6"/>',
    ),
    # What the syncs bring with the public ones: neutral, not the projects' own logos.
    "ansible": icon("#4b5563", '<circle cx="32" cy="32" r="17"/><path d="m25 40 7-17 7 17-11-8"/>'),
    "community": icon(
        "#475569",
        '<circle cx="24" cy="26" r="6"/><circle cx="41" cy="26" r="6"/>'
        '<path d="M13 46c1-12 21-12 22 0M39 37c8 0 11 4 12 9"/>',
    ),
    "microsoft": icon("#334155", '<path d="M15 20h34v22H15zM26 50h12M32 42v8"/>'),
}


# --- tarballs ----------------------------------------------------------------------------------------


def _tar(files: dict[str, bytes]) -> bytes:
    """Reproducible: the same files give the same SHA-256."""
    raw = io.BytesIO()
    with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as gz, tarfile.open(fileobj=gz, mode="w") as tar:
        for path, data in files.items():
            info = tarfile.TarInfo(path)
            info.size, info.mode = len(data), 0o644
            tar.addfile(info, io.BytesIO(data))
    return raw.getvalue()


def pack_collection(name: str, version: str, info: dict, files: dict[str, bytes]) -> tuple[bytes, dict]:
    """The tarball as ansible-galaxy collection build makes it, and its collection_info."""
    dirs = sorted({p.as_posix() for f in files for p in Path(f).parents if p.as_posix() != "."})
    listed: list[dict] = [{"name": d, "ftype": "dir", "chksum_type": None, "chksum_sha256": None} for d in [".", *dirs]]
    listed += [
        {"name": f, "ftype": "file", "chksum_type": "sha256", "chksum_sha256": hashlib.sha256(d).hexdigest()}
        for f, d in files.items()
    ]
    files_json = json.dumps({"files": [{**x, "format": 1} for x in listed], "format": 1}, indent=1).encode()
    ns, short = name.split(".")
    info = {"namespace": ns, "name": short, "version": version, **info}
    manifest = {
        "collection_info": info,
        "file_manifest_file": {
            "name": "FILES.json",
            "ftype": "file",
            "chksum_type": "sha256",
            "chksum_sha256": hashlib.sha256(files_json).hexdigest(),
            "format": 1,
        },
        "format": 1,
    }
    head = {"MANIFEST.json": json.dumps(manifest, indent=1).encode(), "FILES.json": files_json}
    return _tar({**head, **files}), info


def _pack_own(c: Content, version: str) -> tuple[bytes, dict]:
    files = {path: text.encode() for path, text in c.files.items()}
    if c.kind == "role":
        return _tar({f"{c.name.split('.')[1]}-{version}/{path}": data for path, data in files.items()}), {}
    data, info = pack_collection(c.name, version, c.info, files)
    if (c.name, version) == BROKEN:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
            whole = {m.name: f.read() for m in tar if (f := tar.extractfile(m)) is not None}
        data = _tar({**whole, "README.md": whole["README.md"] + b"\nTODO: describe the new modules\n"})
    return data, info


def pack_public(out: Path) -> None:
    """In the management EE: the public collections' tarballs, <name>-<version>.tar.gz, and index.json."""
    import ansible_collections

    root = Path(next(iter(ansible_collections.__path__)))
    index = []
    for name, earlier in PUBLIC.items():
        d = root.joinpath(*name.split("."))
        info = json.loads((d / "MANIFEST.json").read_text())["collection_info"]
        files = {
            p.relative_to(d).as_posix(): p.read_bytes()
            for p in sorted(d.rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts and p.name not in ("MANIFEST.json", "FILES.json")
        }
        current = info["version"]
        rest = {k: v for k, v in info.items() if k not in ("namespace", "name", "version")}
        for version in [*earlier, current]:
            data, made = pack_collection(name, version, rest, files)
            (out / f"{name}-{version}.tar.gz").write_bytes(data)
            index.append({"name": name, "version": version, "manifest": made, "current": version == current})
    (out / "index.json").write_text(json.dumps(index))


# --- the import --------------------------------------------------------------------------------------


def _ee(image: str, work: Path, *command: str) -> str:
    r = subprocess.run(
        # root in the container is this user outside, so both can write to work
        ["podman", "run", "--rm", "--network", "none", "--user", "0", "--security-opt", "label=disable"]
        + ["-v", f"{work}:/work", "-v", f"{Path(__file__)}:/showcase/dev/pack.py:ro", "-v", f"{IMPORTER}:/import.py:ro"]
        + [image, *command],
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        sys.exit(f"showcase: the management EE {image} failed:\n{(r.stderr or r.stdout)[-2000:]}")
    return r.stdout


def prepare(image: str) -> dict[tuple[str, str], Imported]:
    """Every version of the Library's content, imported: (name, version) -> Imported."""
    out: dict[tuple[str, str], Imported] = {}
    with tempfile.TemporaryDirectory(prefix="glodrik-showcase-") as tmp:
        work = Path(tmp)
        (work / "results").mkdir()
        _ee(image, work, "python3", "/showcase/dev/pack.py", "/work")
        index = json.loads((work / "index.json").read_text())
        jobs: list[dict] = []
        tarballs: dict[tuple[str, str], tuple[str, bytes, dict]] = {}
        for entry in index:
            at = (entry["name"], entry["version"])
            data = (work / f"{at[0]}-{at[1]}.tar.gz").read_bytes()
            tarballs[at] = ("collection", data, entry["manifest"])
        for c in OWN:
            for version in c.versions:
                data, info = _pack_own(c, version)
                tarballs[(c.name, version)] = (c.kind, data, info)
                (work / f"{c.name}-{version}.tar.gz").write_bytes(data)
        # An earlier version of a public one has the same content: imported once.
        current = {e["name"]: e["version"] for e in index if e["current"]}
        for (name, version), (kind, _data, _info) in tarballs.items():
            if current.get(name, version) != version:
                continue
            ns, short = name.split(".")
            file = f"/work/{name}-{version}.tar.gz"
            jobs.append({"file": file, "namespace": ns, "name": short, "version": version, "kind": kind})
        (work / "jobs.json").write_text(json.dumps(jobs))
        printed = _ee(image, work, "python3", "/import.py", "/work/jobs.json", "/work/results", "4")
        logs: dict[tuple[str, str], list[str]] = {}
        lines: list[str] = []
        for line in printed.splitlines():
            if line.startswith("Importing "):
                name, version = line.split()[-2:]
                lines = logs.setdefault((name, version), [])
            lines.append(line)
        results = {
            (f"{j['namespace']}.{j['name']}", j["version"]): json.loads((work / "results" / f"{i}.json").read_text())
            for i, j in enumerate(jobs)
        }
    for (name, version), (kind, data, info) in tarballs.items():
        ref = (name, current.get(name, version))
        result = results[ref]
        if not result["ok"] and (name, version) != BROKEN:
            sys.exit(f"showcase: {name} {version} doesn't import: {result['error']}")
        log = [line.replace(ref[1], version) for line in logs[ref]]
        out[(name, version)] = Imported(kind, name, version, data, info or result.get("manifest") or {}, result, log)
    return out


if __name__ == "__main__":
    pack_public(Path(sys.argv[1]))
