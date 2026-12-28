# :package: Glodrik management execution environment

Glodrik's management EE: the execution environment the worker runs its own work in, outside users' playbooks. That is project syncs, extracting a job's commit, cleaning up clones, and inventory source syncs (`ansible-inventory`). AAP calls this the control plane EE. The worker finds it through `GLODRIK_MANAGEMENT_EE`, default `localhost/glodrik-management-ee:latest`.

See the [worker guide](../worker/README.md) for how Glodrik uses this image.

## :toolbox: Included tools and plugins

| What | For |
|---|---|
| `ansible` (pinned in `requirements.txt`): ansible-core and the community collections | Glodrik's sync playbooks, `ansible-galaxy` for requirements files, `ansible-inventory` and the collections' inventory plugins |
| `pynetbox`, `pytz` | `netbox.netbox`, for sources with a `netbox` credential |
| `requests`, `boto3` | `theforeman.foreman` and `amazon.aws`, for Foreman / Red Hat Satellite and Amazon EC2 sources |
| `checkmk.general` (from its Git repository, pinned in `requirements.yml`) | Checkmk sources |
| `pypsrp`, `pywinrm` | Ansible's `psrp` and `winrm` connections, for playbooks on Windows hosts |
| `ansible-runner`, `dumb-init` | How the worker runs the playbooks; PID 1 under the entrypoint |
| `git`, `git-lfs` (as a system-wide filter), `ssh`, `ssh-keygen` | Project syncs over HTTPS and SSH, LFS files, submodules |
| Glodrik's installer of the same version, in `/usr/share/glodrik/installer` with the collections it pins and a `VERSION` file (build argument `GLODRIK_VERSION`, default `latest`) | Updates of Glodrik's machines from the UI |
| `bash`, coreutils, `find`, `grep`, `sed`, `tar`, `gzip` | ansible-runner, the shell module, and EEs built on this one |

Inventory sources that use a typed credential depend on the matching Ansible collection and Python libraries in this image.

## Layout

Configured as ansible-builder configures AAP's EEs, so the image works as an EE in Glodrik, AAP and AWX, existing EEs can stand in for it (a source's own EE), and other EEs can start `FROM` it:

- **Entrypoint** `entrypoint` ([`rootfs/usr/bin/entrypoint`](rootfs/usr/bin/entrypoint)), behaving as ansible-builder's: a UID missing from `/etc/passwd` gets an entry if it's writable, `HOME` is `/home/runner`, AWX's `LAUNCHED_BY_RUNNER` and `AWX_ISOLATED_DATA_DIR` are handled, and the command runs under `dumb-init`.
- **Command** `ansible-runner run /runner`. The worker passes its own commands (`ansible-runner run …`, `git archive …`); they run through the entrypoint too.
- **User** `1000:1000` (`runner`, home `/home/runner`). The worker runs it with `--userns keep-id:uid=1000,gid=1000`.
- **`/runner`**: working directory and volume, setgid and group-writable (`2775`).
- **`ANSIBLE_COLLECTIONS_PATH=/usr/share/ansible/collections`**. The `ansible` package's collections are in Python's `site-packages`, which Ansible searches as well.
- **Label** `ansible-execution-environment=true`.

It has no package manager on purpose, to stay small with few packages for scanners to report. Building on it with `FROM` works for files and pip packages; ansible-builder's `base_image` needs a package manager for system packages, so EEs that need those start from an image that has one (another EE, or `python:3.15-builder`).

## :hammer: Build the image

```sh
podman build -t localhost/glodrik-management-ee:latest -f management-ee/Containerfile .
```

It starts from `quay.io/hummingbird/python:3.15` (build argument `BASE`). That image has no shell or package manager, so the builder (`python:3.15-builder`) installs packages into a copy of it with `dnf --installroot` and pip with `--root`. The result has no package manager or compiler, and its rpm database lists every package in it for scanners. Two details differ from a plain `dnf install`:

- **git-lfs** is installed without its install script, which needs `/dev/null` in the new root. `rootfs/etc/gitconfig` holds what that script would write (`git lfs install --system`).
- **CA file**: Hummingbird ships `ca-certificates-bundle`, not `ca-certificates`, so `/etc/pki/tls/cert.pem` and `/etc/pki/tls/certs/ca-bundle.crt` are missing. The image links them to the bundle, as `ca-certificates` does. The syncs add a project's or source's CAs to that file.

## :test_tube: Tests

```sh
../worker/.venv/bin/pytest -q tests/
```

They build the image (or use `GLODRIK_MANAGEMENT_EE` if set) and check the layout, the tools and the plugins. The worker's tests and the system tests (`GLODRIK_MANAGEMENT_EE` built from here) run Glodrik's syncs in it.
