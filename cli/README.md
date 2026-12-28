# :computer: Glodrik command-line client

Run a playbook from your working copy on a Glodrik worker, using your Glodrik inventory, credentials, and
gateways. The output appears in your terminal, and the run is recorded in Glodrik. You can try your changes
before committing them or creating a template.

Requires Python 3.12 or later.

## :package: Install

Glodrik serves it as one file:

```sh
mkdir -p ~/.local/bin
curl -fsSLo ~/.local/bin/glodrik https://glodrik.example.com/api/cli/glodrik.pyz && chmod +x ~/.local/bin/glodrik
```

Make sure `~/.local/bin` is on your `PATH`. To install from source, run `python3 -m pip install .`
in a virtual environment from this directory.

## :key: Sign in

Create a personal API token in Glodrik (account menu → API tokens), then:

```sh
glodrik login --url https://glodrik.example.com   # asks for the token; or --token-stdin
glodrik whoami
```

The token is stored in `~/.config/glodrik/config.json` (readable only by you). `GLODRIK_URL` and `GLODRIK_TOKEN` in the environment win over it (for CI); `GLODRIK_CA_FILE` or `login --ca-file` for a private CA.

## :arrow_forward: Run a playbook

```sh
glodrik run playbooks/site.yml -i lab --ee creator-ee -l web1 -e version=1.2
```

- **What goes up:** what git would commit, uncommitted changes and new files included, without what `.gitignore` ignores; outside git, every file but caches (`.git`, `__pycache__`, `.venv`, …). `--list-files` shows it. At most 50 MB compressed.
- **Where it runs:** on a worker, in the execution environment `--ee` names (one of the organization's you may use, `glodrik environments` lists them; its image works too), with the inventory's hosts, their credentials and gateways, as a template's job would. `--credential` names one for hosts that get none; `--vault-credential` (repeatable) the vault credentials for the project's encrypted variables and files, whose values are masked in the output; `--strict` limits the scope to the hosts the plays match; `--delegate` declares `delegate_to` hosts.
- **Requirements files:** `collections/requirements.yml` and `roles/requirements.yml` of the copy are installed before the run, as a project sync installs them: from the organization's Galaxy servers, into `.glodrik/` of the copy on the worker, first on Ansible's paths. `--no-requirements` (or `requirements = false`) skips it, when the EE or the copy has what's needed.
- **Roles and collections in the copy:** `--roles-path tests/roles` and `--collections-path vendor` (repeatable) name directories of the copy, which come first on Ansible's paths, before the installed requirements and the EE's own. As usual with Ansible, they replace `roles_path` and `collections_path` in the copy's `ansible.cfg`. A repository that is a role itself needs a link to it, such as `tests/roles/web -> ../..`.
- **Links** go up as links if they point into the copy; others are left out.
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
roles_path = ["tests/roles"]
collections_path = ["vendor"]
```

Flags win over the file.

## :test_tube: Contributor tests

```sh
PYTHONPATH=src python -m pytest tests
```

For tests against a running Glodrik stack, see [`tests/system/test_cli.py`](../tests/system/test_cli.py).
