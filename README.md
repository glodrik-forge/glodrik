# :hammer_and_wrench: Glodrik

Glodrik is a self-hosted automation platform for Ansible. Sync playbooks from Git, manage inventories and
credentials, and launch repeatable jobs from templates. Follow job output live and review the results for each host.

## :rocket: Get started

- [Install with rootless Podman](install/podman/README.md) to try Glodrik on one Linux machine.
- [Run your first demo job](install/podman/README.md#the-first-job) with a sample project, inventory, and templates.
- [Try the CLI](cli/README.md) to run a playbook from your working copy through Glodrik.
- [Report runs from your own Ansible controller](https://github.com/glodrik-forge/ansible-collection-glodrik.report)
  to see them in Glodrik alongside jobs launched in the app.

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
| [`management-ee/`](management-ee/README.md) | Execution environment for Glodrik's sync and maintenance tasks |
| [`cli/`](cli/README.md) | Command-line client for local test runs |
| [`tests/system/`](tests/system/README.md) | Tests that exercise the application across its components |

## :robot: AI attribution

[AIA Primarily AI, New content, Human-initiated, Reviewed, Claude Opus 5.5, GPT-6.2 Sol v1.0](https://aiattribution.github.io/)

Glodrik is written with AI. Human authors decide what is built, and review and approve every change.

## :page_facing_up: License

Copyright © 2026 René Koch. Glodrik is licensed under the [GNU Affero General Public License v3.0 or later](LICENSE).
The UI's **About** page lists the third-party packages included in the build and their licenses.
