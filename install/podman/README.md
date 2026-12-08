# :package: Install Glodrik with Podman

Use this guide to run the Glodrik web UI, API, worker, PostgreSQL, Valkey, and HTTPS proxy on one Linux machine.
The services run as rootless containers, and systemd starts them at boot.

**These are development releases. Don't use them in production.** The images are tagged `latest`, which includes
pre-releases.

## :clipboard: Prerequisites

- A Linux machine (x86_64) with systemd and podman 5.6 or newer. Tested on Red Hat Enterprise Linux 10.3 with podman 6.1.
- At least 3 GB of memory and 20 GB of free disk space, plus room for the Library's collections (volume `glodrik-library`).
- `git`, `openssl`, `curl` and `ssh-keygen`.

## :wrench: Install

As root: create the user `glodrik` and open the port. The worker starts the jobs' containers through
this user's podman socket. **Whoever takes over the worker can do everything this user can, and so read the secret key
and all stored credentials.** Use the user for nothing else.

```sh
dnf install podman git openssl
useradd -m glodrik
loginctl enable-linger glodrik                # its services also run while it isn't signed in
firewall-cmd --permanent --add-port=8443/tcp  # if firewalld runs
firewall-cmd --reload
```

Then sign in as the user:

```sh
sudo -iu glodrik
git clone https://github.com/glodrik-forge/glodrik.git
glodrik/install/podman/setup.sh glodrik.example.com
```

Replace `glodrik.example.com` with the name or IPv4 address users open Glodrik with. `setup.sh` asks for a password for
the first user, `admin` (at least 12 characters). Then open `https://glodrik.example.com:8443`.

If GHCR requires authentication, sign in as the `glodrik` user before running the installer. Use
`podman login ghcr.io --authfile ~/.config/containers/auth.json` with a GitHub token that has `read:packages`.

## The certificate

`setup.sh` makes a self-signed certificate, so browsers show a warning. To use your own, replace `tls.crt` (with its
chain) and `tls.key` in `~/.config/glodrik/tls`, run `chmod 644` on both, then `systemctl --user restart glodrik-proxy`.

## The first job

A job needs a project, an inventory, a credential and an execution environment. For a first try, use
`ghcr.io/glodrik-forge/glodrik-management-ee:latest` as the execution environment's image.

Containers can't reach the machine they run on by its own address, so Glodrik can't manage its own machine this way.

To see how that's set up, load the demo data into the organization `Default`: a credential, a project
(https://github.com/glodrik-forge/demo), an inventory and two templates that run on `localhost`, in the execution
environment. In **Templates**, open **Demo Template** for the hello playbook or **Demo Deployment** to try a survey with
conditional questions.

```sh
podman exec glodrik-api python -m glodrik_api demo-data            # --organization and --team for others
podman exec glodrik-api python -m glodrik_api demo-data --remove   # deletes them with their jobs
```

## Gateways

A gateway lets Glodrik reach hosts in a network it has no direct access to. It runs on its own machine in that network.

1. On that machine, as root:

   ```sh
   dnf install podman
   useradd -m glodrik
   loginctl enable-linger glodrik
   ```

2. Open port 2222 there for Glodrik's machine only.
3. Sign in there with `sudo -iu glodrik`. Copy `~/.config/glodrik/ca/user_ca.pub` from Glodrik's machine to
   `~/.config/glodrik-gateway/user_ca.pub`, and [`gateway/glodrik-gateway.container`](gateway/glodrik-gateway.container)
   to `~/.config/containers/systemd/`. Never copy `user_ca`, the private key.
4. Start it:

   ```sh
   export XDG_RUNTIME_DIR=/run/user/$(id -u)
   systemctl --user daemon-reload
   systemctl --user start glodrik-gateway
   ```

5. Add the gateway in Glodrik with that machine's address and port 2222.

## :gear: Manage the services

All commands run as the user `glodrik`. After `sudo -iu glodrik`, first run `export XDG_RUNTIME_DIR=/run/user/$(id -u)`.

| What | Command |
|---|---|
| State | `systemctl --user status 'glodrik-*'` |
| Logs | `podman logs glodrik-api` (or `-worker`, `-frontend`, `-proxy`, `-postgres`, `-valkey`) |
| Stop | `systemctl --user stop glodrik-worker glodrik-proxy.socket glodrik-proxy glodrik-frontend glodrik-api glodrik-postgres glodrik-valkey` |
| Start | `systemctl --user start glodrik-worker glodrik-proxy` |

Stopping the worker lets a running job finish, for at most 5 minutes.

Settings are on Glodrik's settings page. `setup.sh` writes the files in `~/.config/glodrik` again each time, except
`secrets.env`, `ca` and `tls`, so changes to the others are lost.

## Update

Make a backup, then:

```sh
git -C ~/glodrik pull
~/glodrik/install/podman/setup.sh
```

It pulls the new images, updates the database and restarts everything.

When a release moves to a new PostgreSQL major version (its changelog says so), the old database can't be opened by
the new one: take the database out with the old version, start with an empty one, and put it back. Before the update:

```sh
podman exec glodrik-postgres pg_dump -U glodrik -Fc glodrik > glodrik.dump
systemctl --user stop glodrik-worker glodrik-proxy.socket glodrik-proxy glodrik-frontend glodrik-api glodrik-postgres
podman volume rm glodrik-postgres
git -C ~/glodrik pull
~/glodrik/install/podman/setup.sh
systemctl --user stop glodrik-worker glodrik-proxy.socket glodrik-proxy glodrik-frontend glodrik-api
podman exec glodrik-postgres dropdb -U glodrik glodrik
podman exec glodrik-postgres createdb -U glodrik glodrik
podman exec -i glodrik-postgres pg_restore -U glodrik -d glodrik < glodrik.dump
~/glodrik/install/podman/setup.sh
```

## :floppy_disk: Backup and restore

A backup is the database, the Library's volume `glodrik-library` (its collection tarballs) and the directory
`~/.config/glodrik`. **Without the key in `secrets.env`, the credentials
stored in the database can't be read.** Keep both somewhere safe.

```sh
podman exec glodrik-postgres pg_dump -U glodrik -Fc glodrik > glodrik.dump
tar -C ~/.config -czf glodrik-config.tar.gz glodrik
podman volume export glodrik-library > glodrik-library.tar
```

To restore on a new machine, unpack the directory, install as above, and then replace the database:

```sh
mkdir -p ~/.config
tar -C ~/.config -xzf glodrik-config.tar.gz
~/glodrik/install/podman/setup.sh
systemctl --user stop glodrik-worker glodrik-proxy.socket glodrik-proxy glodrik-frontend glodrik-api
podman exec glodrik-postgres dropdb -U glodrik glodrik
podman exec glodrik-postgres createdb -U glodrik glodrik
podman exec -i glodrik-postgres pg_restore -U glodrik -d glodrik < glodrik.dump
podman volume import glodrik-library glodrik-library.tar
~/glodrik/install/podman/setup.sh
```

## Remove

**This deletes all of Glodrik's data.**

```sh
systemctl --user stop glodrik-worker glodrik-proxy.socket glodrik-proxy glodrik-frontend glodrik-api glodrik-postgres glodrik-valkey
systemctl --user stop glodrik-network glodrik-postgres-volume glodrik-valkey-volume glodrik-library-volume
systemctl --user disable glodrik-proxy.socket
rm ~/.config/containers/systemd/glodrik* ~/.config/systemd/user/glodrik-proxy.socket
systemctl --user daemon-reload
podman volume rm glodrik-postgres glodrik-valkey glodrik-library
podman network rm glodrik
rm -r ~/.config/glodrik ~/.local/share/glodrik
```
