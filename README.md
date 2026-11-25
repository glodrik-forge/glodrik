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

The development setup (local PostgreSQL and Valkey, a test lab, system tests) and the design docs aren't published yet; some READMEs already refer to them.
