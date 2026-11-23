# Glodrik

An automation platform for Ansible: projects, inventories, templates and jobs, with a web UI and an API.
Still being renamed from its working name Sindri, so the code and images say `sindri` for now.

One directory per container, each with its own README, Containerfile and tests:

| Directory | What it is |
|---|---|
| `api/` | REST API (FastAPI, PostgreSQL, Valkey): the data, permissions, audit log and job dispatch |
| `worker/` | Takes jobs from the queue and runs them in execution environments |
| `broker/` | Runs beside a job's execution environment and holds its SSH connections, so the job never gets a key or password |
| `gateway/` | An sshd in each network zone that only forwards the connections a job's certificate allows |
| `frontend/` | The web UI (React, PatternFly); its rules for UI changes are in `frontend/AGENTS.md` |

The development setup (local PostgreSQL and Valkey, a test lab, system tests) and the design docs aren't published yet; some READMEs already refer to them.
