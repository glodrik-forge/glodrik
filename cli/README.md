# glodrik CLI

Glodrik's command line client. For now it does **test runs**: a playbook from your working copy runs on a Glodrik worker with an inventory's hosts, credentials and gateways (no template, nothing to commit), and its output comes back to your terminal. Design: docs `design/cli-and-test-runs.md`.

Python 3.11 or later, nothing else.

## Install

Glodrik serves it as one file:

```sh
curl -fsSLo ~/.local/bin/glodrik https://glodrik.example.com/api/cli/glodrik.pyz && chmod +x ~/.local/bin/glodrik
```

or from this directory: `pip install .` (the `glodrik` command).

## Sign in

Create a personal API token in Glodrik (account menu → API tokens), then:

```sh
glodrik login --url https://glodrik.example.com   # asks for the token; or --token-stdin
glodrik whoami
```

The token is stored in `~/.config/glodrik/config.json` (readable only by you). `GLODRIK_URL` and `GLODRIK_TOKEN` in the environment win over it (for CI); `GLODRIK_CA_FILE` or `login --ca-file` for a private CA.

## Test runs

```sh
glodrik run playbooks/site.yml -i lab --ee creator-ee -l web1 -e version=1.2
```

- **What goes up:** what git would commit, uncommitted changes and new files included, without what `.gitignore` ignores; outside git, every file but caches (`.git`, `__pycache__`, `.venv`, …). `--list-files` shows it. At most 50 MB compressed.
- **Where it runs:** on a worker, in the execution environment `--ee` names (one of the organization's you may use, `glodrik environments` lists them; its image works too), with the inventory's hosts, their credentials and gateways, as a template's job would. `--credential` names one for hosts that get none; `--vault-credential` (repeatable) the vault credentials for the project's encrypted variables and files, whose values are masked in the output; `--strict` limits the scope to the hosts the plays match; `--delegate` declares `delegate_to` hosts.
- **Requirements files:** `collections/requirements.yml` and `roles/requirements.yml` of the copy are installed before the run, as a project sync installs them: from the organization's Galaxy servers, into `.glodrik/` of the copy on the worker, first on Ansible's paths. `--no-requirements` (or `requirements = false`) skips it, when the EE or the copy has what's needed.
- **Who may:** the **Tester** role on the team the run goes in (the inventory's, or `--team`).
- **The output** follows in the terminal. **Ctrl-C** cancels the run (again: leaves it running). The exit code is the run's: 0 successful, Ansible's (2) when it failed, 1 for an error, 130 canceled.
- In Glodrik it's a job labelled **External** and **Test run**, with where it came from (machine, directory, git commit, uncommitted changes, the upload's SHA-256). It sends no notifications and can't be launched again; the uploaded copy is deleted when it ends.

Defaults for a repository go in `.glodrik.toml` (the nearest one upwards):

```toml
[run]
inventory = "lab"
team = "Linux"
ee = "creator-ee"
credential = "deploy"
vault_credentials = ["lab-vault"]
limit = "test*"
exclude = ["docs/", "*.iso"]
timeout = 1800
requirements = false
```

Flags win over the file.

## Tests

```sh
PYTHONPATH=src python -m pytest tests
```

Against a real Glodrik: `deploy/tests/system/test_cli.py`.
