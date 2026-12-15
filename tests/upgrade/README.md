# :arrows_counterclockwise: Glodrik upgrade test

The last release installed with its own installer, data made in it, then upgraded with this checkout's installer and
images, as users update, and the data checked. CI runs it on GitHub's machine (`.github/workflows/upgrade.yml`) for
changes to the components, the installer and this test.

| Step | What it does |
|---|---|
| `install-old` | Downloads the installer of the newest release that isn't a pre-release (`UPGRADE_FROM`: another one) and installs Glodrik with Podman |
| `prepare` | Starts the system tests' git server (`../system/gitserver`) and makes a user, a team, a git credential, an application credential, a project, an inventory with a host and a group, and a template; syncs the project and runs a job |
| `install-new` | Loads the images `.github/scripts/images.sh` built into the service account's podman and runs `install/ansible` with `glodrik_pull=false`, with the same inventory; then loads the broker and the management EE into the worker |
| `check` | Signs in as the admin and the user, finds every object and the jobs from before with all their output, then syncs the project and runs the job again |
| `logs` | Shows the containers and their logs, the account's systemd units and journal, after a failure |

The sync and the job only succeed if the credentials' secrets still decrypt, the job only if the inventory's
variables and the application credential's value are the ones from before.

## :computer: Run it

On a throwaway machine where your user may use sudo, from the repository root, with Python 3.13 or later:

```sh
python3 -m venv tests/.venv && tests/.venv/bin/pip install --require-hashes -r tests/system/requirements.txt
.github/scripts/images.sh ~/images management-ee broker api worker frontend debug
export PATH=$PWD/tests/.venv/bin:$PATH
for step in install-old prepare install-new check; do tests/.venv/bin/python tests/upgrade/upgrade.py $step ~/upgrade || break; done
```

It installs Glodrik as `glodrik` on port 8443; `UPGRADE_ACCOUNT` and `UPGRADE_PORT` choose others on a machine
that has a Glodrik already. `~/upgrade/state.json` keeps what a step made for the next one, with the generated
passwords.
