# AGENTS.md: installing

Adds to the [repository's rules](../AGENTS.md). The guides are [`ansible/README.md`](ansible/README.md) and
[`helm/glodrik/README.md`](helm/glodrik/README.md).

## Rules

- `ansible/` installs Glodrik on one machine with rootless podman and Quadlets or rootless Docker and Compose, and its
  gateways: the guide and an
  Ansible playbook (`playbook.yml`, only plays that include roles). Everything else is in its roles: `glodrik`
  (Glodrik's containers, settings, secrets and database) and `glodrik_gateway` (the gateway's container and the
  key it trusts) have only their own steps. What both need is in `glodrik_runtime`: each play runs its main
  entry point first (the container engine, the service account and its directories) and passes the account's user ID
  on; the roles then use its `ports`, `images`, `networks`, `volumes`, `containers`, `compose` and `images_record` entry points.
  What differs between the engines is in pairs of files, `podman_*.yml` and `docker_*.yml`, which the shared steps
  include by `glodrik_container_engine`: a change to one needs a look at the other. Values from tasks (`register`,
  `set_fact`) never go in `vars/`: argument validation templates every variable there before the first task.
  Each Quadlet has `X-Glodrik-Component=<component>`, so one component never touches another's
  units, even with the same user. They use the collections in
  `collections/` (`ansible.posix`, `community.crypto`, `community.docker` with
  `community.library_inventory_filtering_v1`, `containers.podman`), which are in git so `ansible-core` is
  enough to run them. `collections/requirements.yml` pins their versions; an update is
  `ansible-galaxy collection install -r collections/requirements.yml -p collections --force`, without `__pycache__`
  and without `containers/podman/playbooks/examples/` (sample apps with their own dependencies, which security
  scanners report though the installer never runs them).
  The installer supports `ansible-core` 2.16 (Red Hat Enterprise Linux 10): `community.crypto` stays below 3 and
  `community.docker` below 5 (`renovate.json`), and `community.general` needs a newer `ansible-core`.
- The playbook installs Docker only from Debian's and Ubuntu's own repositories (`glodrik_runtime_docker_packages`);
  elsewhere it only checks for it: companies mirror Docker's repository under their own names. The rootless daemon's
  unit comes from a template, not `dockerd-rootless-setuptool.sh`, which expects its scripts and `docker` in one
  directory. Each service account has its own rootless daemon with `userland-proxy: false`, which keeps the users'
  addresses, and needs `br_netfilter` for it; before Docker 29 the playbook keeps the userland proxy, without which
  rootless Docker publishes no ports. Compose can't store secrets in rootless Docker, so they are files owned by the
  user ID that the container's user has on the host (`/etc/subuid`). `files/config/glodrik/seccomp.json` is podman's
  own profile from containers/common: Docker's doesn't let the worker's podman start containers.
- Rootless Quadlet units wait for the system's `network-online.target` (`podman-user-wait-network-online.service`,
  90 seconds, again for each unit). Nothing pulls it in on Debian with ifupdown, so the role adds it to
  `multi-user.target` as `systemctl add-wants` would, and starts it.
- Podman before 6 (Debian 13, Ubuntu 26.04) reads no drop-ins in the account's `~/.config/containers/storage.conf.d`,
  so the role writes `~/.config/containers/storage.conf` there instead, by the version `podman --version` reports.
- Ports open through firewalld or ufw, whichever is active. ufw through its command: `community.general.ufw` would
  need a newer `ansible-core` than the installer supports.
- With Podman, `glodrik-proxy.socket` opens `glodrik_port` on the host and hands it to nginx, which binds nothing itself: a
  port published by rootless podman would hide the users' addresses, which the audit log needs. nginx only takes over a
  socket that one of its `listen` lines matches, so `nginx.conf` listens on `glodrik_port` too.
- The proxy runs the frontend's image with `nginx` as its entrypoint, for its error pages (`frontend/README.md`), so
  there is no nginx image of its own. While `/run/user/<uid>/glodrik/maintenance` exists (`glodrik_maintenance_flag`,
  mounted at `/run/glodrik`), it answers everything but the error pages' images with the maintenance page. The role
  creates the flag before it stops Glodrik for an update, restarts only the proxy then, and removes the flag once
  Glodrik is started again; `glodrikctl stop` does the same without `--all`. The runtime directory is a tmpfs, so a
  reboot clears a forgotten flag.
- Users get the installer as a tarball from each GitHub release (`.github/scripts/installer.py`, run by the release
  workflow; CI builds one and checks its playbook): what `install/ansible/` has in git without the linters' settings,
  with `VERSION` set to the release, `images.txt` and the license texts. `VERSION` stays `latest` in git, so a run
  from a checkout (`dev/images.sh`, the lab) installs `latest`. The roles take their image tags from it
  (`glodrik_version`, `glodrik_gateway_version`), and `glodrik` records the installed version in
  `~/.config/glodrik/version` to stop an older installer.
- `glodrik_runtime` installs `/usr/bin/glodrikctl` (`files/usr/bin/glodrikctl`, Python's standard library only, 3.10
  and later) and `~/.config/glodrikctl.conf` (component, engine, the image of `glodrikctl debug` and the proxy that `stop` leaves
  running, written with the images) in
  the service account's home, owned by it: the team running Glodrik needs no root. Started as root, it finds the account by that file and runs itself again as
  that account, which reads it. It finds the component's Quadlets and sockets by their `X-Glodrik-Component` line and
  its Compose project in `~/.config/<component>`, so a new container, network, volume or socket needs no change there.
- The roles are idempotent: a second run changes nothing. They restart Glodrik only when an image, a setting or the
  database's version calls for it, because a stop lets the running job finish first.
- The guide is for people installing Glodrik: steps they run, in order, with what each one needs. Keep it in step
  with the Quadlets, the Compose projects, the images' settings (`api/README.md`, `worker/README.md`)
  and the gateway's setup.
- A new setting or service gets its place in the Quadlets (`glodrik_containers`), the Compose project
  (`glodrik_compose`) and the guide in the same change.
- The roles' `README.md` and `meta/argument_specs.yml` are generated by docsible from the variables' `# title:`,
  `# required:` and `# description:` comments, with the templates in `.github/docsible/`. Don't edit them: change
  the role and run `python3 .github/scripts/role_docs.py write` (docsible is in `requirements-lint.txt`). CI fails if
  they aren't current; a release writes the version and `dt_prod` into `.docsible`.
- Commands in the guide are run as written: test them on a clean machine (or VM) before changing them.
- `helm/glodrik/` installs the same services on Kubernetes and OpenShift; what one installer changes (a container's
  settings, a new secret or volume) needs a look at the other. Its pods run without root or capabilities, with
  OpenShift's `restricted-v2` (the cluster's user, group 0). The workers and the jobs' pods are in a namespace of their
  own, which the workers' Role is limited to. Check it with `helm lint` and `helm template`, and install it on
  OpenShift Local (CRC). In git it is version 0.0.0 with the images' `latest`; a release packages it with the
  release's version (as SemVer: `0.1.0rc1` is `0.1.0-rc.1`, `release.py chart`) and pushes it to
  `oci://ghcr.io/glodrik-forge/charts/glodrik` (`.github/scripts/chart.sh`).

## Checks

```sh
ANSIBLE_COLLECTIONS_PATH=install/ansible/collections ansible-lint install  # the production profile (../.ansible-lint)
python3 .github/scripts/role_docs.py check
cd install/ansible && ansible-playbook --syntax-check -i localhost, playbook.yml
```

CI tests an upgrade from the last release with Podman (`tests/upgrade/`); nothing else of the installation is tested
automatically: say which steps were tried and where.
