# Glodrik

An automation platform for Ansible: projects, inventories, templates and jobs, with a web UI and an API.

One directory per container, each with its own README, Containerfile and tests:

| Directory | What it is |
|---|---|
| `api/` | REST API (FastAPI, PostgreSQL, Valkey): the data, permissions, audit log and job dispatch |
| `worker/` | Takes jobs from the queue and runs them in execution environments |
| `broker/` | Runs beside a job's execution environment and holds its SSH connections, so the job never gets a key or password |
| `gateway/` | An sshd in each network zone that only forwards the connections a job's certificate allows |
| `management-ee/` | Glodrik's management EE: the image project and inventory syncs run in (git, git-lfs, ssh, Ansible, the plugins of Glodrik's typed credentials) |
| `frontend/` | The web UI (React, PatternFly); its rules for UI changes are in `frontend/AGENTS.md` |
| `cli/` | The `glodrik` command line client: personal API tokens, test runs of a working copy (not a container; the API serves it as `glodrik.pyz`) |
| `collection/` | The `glodrik.report` Ansible collection: a callback plugin that reports `ansible-playbook` runs on other machines as external runs (not a container; the API serves it as a tarball) |

To install Glodrik with rootless podman, see [`install/podman`](install/podman/README.md).

The development setup (local PostgreSQL and Valkey, a test lab, system tests) and the design docs aren't published yet; some READMEs already refer to them.

## License

Copyright (C) 2026 René Koch.

Glodrik is free software: you can redistribute it and/or modify it under the terms of the GNU Affero General Public
License as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later
version ([`LICENSE`](LICENSE), `AGPL-3.0-or-later`). It comes without any warranty. Whoever offers a modified
Glodrik to users over a network must offer them its source, as the AGPL's section 13 says; the About page links to it.

The `glodrik.report` collection is under the GNU General Public License, version 3 or later
([`collection/LICENSE`](collection/LICENSE), `GPL-3.0-or-later`), as Ansible's plugins are. Every source file names
its license (`SPDX-License-Identifier`). The UI's build lists the open source packages it holds, with their license
texts (`third-party-licenses.json` and `.txt`, shown on the About page).

Contributing: see [`CONTRIBUTING.md`](CONTRIBUTING.md).
