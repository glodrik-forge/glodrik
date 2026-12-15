<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/readme/logo-dark.webp">
    <img src=".github/readme/logo-light.webp" alt="Glodrik" width="420">
  </picture>
</p>

<p align="center">
  Glodrik is a self-hosted automation platform for Ansible. Run your playbooks from Git as repeatable jobs,<br>
  follow them live, and see what changed on each host.
</p>

<p align="center">
  <a href="https://github.com/glodrik-forge/glodrik/releases/latest"><img src="https://img.shields.io/github/v/release/glodrik-forge/glodrik?label=release&color=2b7a78" alt="Latest release"></a>
  <a href="https://github.com/glodrik-forge/glodrik/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/glodrik-forge/glodrik/ci.yml?branch=main&label=CI" alt="CI status"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0--or--later-2b7a78" alt="License: AGPL-3.0-or-later"></a>
  <a href="https://docs.glodrik.com/"><img src="https://img.shields.io/badge/docs-docs.glodrik.com-2b7a78" alt="Documentation"></a>
</p>

<a href=".github/readme/overview.webp"><img src=".github/readme/overview.webp" alt="Glodrik's overview with job totals, success rate, activity charts, recent failures and upcoming schedules" width="100%"></a>

## :rocket: Get started

- [Install with rootless Podman or Docker](install/ansible/README.md) to try Glodrik on one Linux machine.
- [Run your first demo job](install/ansible/README.md#the-first-job) with a sample project, inventory, and templates.
- [Read the documentation](https://docs.glodrik.com/) to use and administer Glodrik.

These are development releases. Don't use them in production yet.

## :sparkles: Key features

- **Surveys that adapt.** Pages, questions, and choices depend on earlier answers. A map shows which answer leads
  where.
- **Live job output.** Filter it by host or result, compare two runs, and launch again with the same commit.
- **Protected logins.** The container that runs your playbook never gets the SSH keys and passwords for your hosts.
- **Linux and Windows.** Connect over SSH or WinRM, also through gateways into other networks.
- **Your own Galaxy server.** The Library hosts your collections and roles, and copies others from Ansible Galaxy or
  Automation Hub.
- **Inventories from your sources.** Sync hosts from Git, NetBox, Foreman or Red Hat Satellite, Amazon EC2, and
  Checkmk.
- **Access for teams.** Grant roles on organizations, teams, folders, or single resources. Sign in with OpenID Connect.
- **Runs from anywhere.** [Try a playbook from your working copy](cli/README.md) with the CLI before you commit it.

| Survey map | Job |
| --- | --- |
| <a href=".github/readme/survey.webp"><img src=".github/readme/survey.webp" alt="A survey's map: choosing production leads to extra questions, other answers skip them"></a> | <a href=".github/readme/job.webp"><img src=".github/readme/job.webp" alt="A finished job with its hosts, results and colored output"></a> |

## :link: Related projects

Configure Glodrik with the
[`glodrik.platform`](https://github.com/glodrik-forge/ansible-collection-glodrik.platform) collection, and see runs
from your own Ansible controllers in Glodrik with
[`glodrik.report`](https://github.com/glodrik-forge/ansible-collection-glodrik.report).
[All Glodrik projects](https://github.com/glodrik-forge)

## :hammer: Contribute

Start with the [contribution guide](CONTRIBUTING.md) and [local development setup](dev/README.md). To report a
problem, ask a question, or suggest an improvement, use the
[issue chooser](https://github.com/glodrik-forge/glodrik/issues/new/choose). Report vulnerabilities privately using
the [security policy](SECURITY.md).

### Where to work

| Directory | What it contains |
| --- | --- |
| [`api/`](api/README.md) | REST API, data model, permissions, audit log, and job dispatch |
| [`frontend/`](frontend/README.md) | React and PatternFly web interface |
| [`worker/`](worker/README.md) | Job execution, Git project syncs, and inventory source syncs |
| [`broker/`](broker/README.md) | SSH connections used by a job's execution environment |
| [`gateway/`](gateway/README.md) | Certificate-based TCP forwarding into a network zone |
| [`debug/`](debug/README.md) | Troubleshooting container started beside the others by `glodrikctl debug` |
| [`management-ee/`](management-ee/README.md) | Execution environment for Glodrik's sync and maintenance tasks |
| [`cli/`](cli/README.md) | Command-line client for local test runs |
| [`tests/system/`](tests/system/README.md) | Tests that exercise the application across its components |

## :robot: AI attribution

[AIA Primarily AI, New content, Human-initiated, Reviewed, Claude Opus 5.5, GPT-6.2 Sol v1.0](https://aiattribution.github.io/)

Glodrik is written with AI. Human authors decide what is built, and review and approve every change.

## :page_facing_up: License

Copyright © 2026 René Koch. Glodrik is licensed under the [GNU Affero General Public License v3.0 or later](LICENSE).
The UI's **About** page lists the third-party packages included in the build and their licenses.
