# :package: Install Glodrik with Podman or Docker

Use this guide to run the Glodrik web UI, API, worker, PostgreSQL, Valkey, and HTTPS proxy on one Linux machine, or
[on several](#on-several-machines) behind a load balancer. The services run as rootless containers, and systemd starts
them at boot.

**These are development releases. Don't use them in production.**

## :clipboard: Prerequisites

- A Linux machine (x86_64) with systemd. Tested on AlmaLinux 10.3 and Red Hat Enterprise Linux 10.3 with podman 6.1,
  Debian 13 with podman 5.4 and Ubuntu 26.04 LTS with podman 5.7.
- Podman, which the playbook installs, or [Docker](#docker), which the playbook installs on Debian and Ubuntu and which
  has to be installed already elsewhere.
- At least 3 GB of memory and 20 GB of free disk space, plus room for the Library's collections (volume `glodrik-library`).
- A machine to run the installer from, which can be the same one, with `ansible-core` 2.16 or newer. It signs in to the
  Glodrik machine over SSH as a user who can use `sudo`, or as root.

## :wrench: Install

Download the installer of a release from [the releases](https://github.com/glodrik-forge/glodrik/releases):
`glodrik-installer-<version>.tar.gz` and its `.sha256` file. It has a playbook with the roles `glodrik` and
`glodrik_gateway` (and `glodrik_runtime`, which both use), the collections they use, and `images.txt` with the images
of that release. Set `version` to the release you downloaded:

```sh
version=0.2.0
sha256sum -c "glodrik-installer-$version.tar.gz.sha256"
tar -xzf "glodrik-installer-$version.tar.gz"
cd "glodrik-installer-$version"
cp inventory.yml.example inventory.yml
```

`inventory.yml` installs Glodrik on the machine you run the playbook on, by its full hostname. For another machine,
replace `localhost` with the name or IPv4 address users open Glodrik with, and remove the two lines below it. The file
also has the user, the port, the registries and a gateway to uncomment. Then run the playbook with a password for the
first user, `admin` (at least 12 characters):

```sh
read -rsp "Password for admin: " GLODRIK_ADMIN_PASSWORD && export GLODRIK_ADMIN_PASSWORD
ansible-playbook playbook.yml
```

Then open Glodrik by that name on port 8443, such as `https://glodrik.example.com:8443`.

The playbook installs podman, creates the user `glodrik` with its services running at boot, opens port 8443 if
firewalld or ufw is active, and starts Glodrik as that user. Use the user for nothing else. Settings, keys and the certificate are
in its `~/.config/glodrik`.

| Variable | Default | Meaning |
|---|---|---|
| `glodrik_name` | the inventory name | The name or IPv4 address users open Glodrik with, only used on the first run |
| `glodrik_local_names` | `glodrik_url`'s host name if it's `glodrik_name` | Names the worker's jobs reach on this machine, such as the Library: rootless containers can't reach the machine's own address otherwise |
| `glodrik_trusted_certificates` | the certificate in `~/.config/glodrik/tls` | Certificates the worker's jobs trust when they install from the Library; empty for a publicly trusted one |
| `glodrik_admin_password` | `GLODRIK_ADMIN_PASSWORD` | The first admin's password, only needed on the first run |
| `glodrik_user` | `glodrik` | The user that runs Glodrik |
| `glodrik_pull` | `true` | `false`: use the images that are on the machine |

If GHCR requires authentication, sign in on the machine as the `glodrik` user before running the playbook. Use
`podman login ghcr.io --authfile ~/.config/containers/auth.json` with a GitHub token that has `read:packages`.
The playbook gives this login to the worker too, which pulls the images it runs jobs with itself.

## Docker

Glodrik runs with rootless Podman unless you choose Docker. On Debian and Ubuntu, the playbook installs Docker from
their own repositories (`docker.io`, their Compose plugin and `rootlesskit`). Elsewhere it doesn't install Docker:
install Docker Engine with the Compose plugin and the rootless extras (`docker-ce`, `docker-compose-plugin` and
`docker-ce-rootless-extras`) from [Docker's repository](https://docs.docker.com/engine/install/) or your own mirror of
it first. Without them, the playbook stops before it changes anything. Then set the engine in `inventory.yml`:

```yaml
glodrik_container_engine: docker
glodrik_gateway_container_engine: docker   # for gateways, independent of Glodrik's own
```

Glodrik runs with rootless Docker too: the user `glodrik` gets its own Docker daemon, so the system-wide one can stay
off (`sudo systemctl disable --now docker.service docker.socket`; Debian's and Ubuntu's packages start it). The
containers are the Compose project `~/.config/glodrik/compose.yml`. Tested on AlmaLinux 10.3 with Docker 29.10 and
Compose 5.8, Debian 13 with Docker 26.1 and Compose 2.26, and Ubuntu 26.04 LTS with Docker 29.1 and Compose 2.40.

- The secrets are files in `~/.config/glodrik/secrets`, which only the containers' users and root can read.
- SELinux doesn't separate the containers from each other, as it does with Podman.
- The playbook loads the kernel modules `nf_tables` and `br_netfilter` at boot, which rootless Docker needs.
- Before Docker 29 (Debian 13), rootless Docker publishes ports only through its userland proxy, so the audit log shows
  the container network's address instead of the users'.
- If GHCR requires authentication, use `docker login ghcr.io` instead of `podman login`.

To switch an existing installation to the other engine, [make a backup, remove it](#floppy_disk-backup-and-restore) and
restore the backup with the other engine set in `inventory.yml`.

## The certificate

The playbook makes a self-signed certificate, so browsers show a warning. To use your own, replace `tls.crt` (with its
chain) and `tls.key` in `~/.config/glodrik/tls`, run `chmod 644` on both, then `systemctl --user restart glodrik-proxy`
(Docker: `docker restart glodrik-proxy`).
Run the playbook again afterwards: the worker gets a copy of the certificate, which jobs trust when they install
collections and roles from the Library.

## Behind a load balancer

A load balancer in front of Glodrik (nginx, HAProxy, Traefik, NetScaler, …) holds Glodrik's address and forwards to
`glodrik_port` over HTTPS. Set `glodrik_url` to the address users open. So that the audit log shows the users'
addresses instead of the load balancer's, list the load balancers' addresses or networks in `glodrik_proxy_trusted`:
the proxy then takes the client's address from their `X-Forwarded-For` header, and from nobody else. If they pass the
connection on as TCP with the PROXY protocol instead, also set `glodrik_proxy_protocol: true`; Glodrik's port then
accepts only connections that start with it.

```yaml
glodrik_url: https://glodrik.example.com
glodrik_proxy_trusted: [192.0.2.10, 192.0.2.11]
```

## On several machines

Glodrik runs on two or more machines behind a load balancer, which takes a machine out while it's down or being
updated. Each machine in the group `glodrik` runs the proxy, web UI, API and worker, and a Valkey and a Sentinel for
the job queue: one Valkey is the primary, the others are its replicas, and the Sentinels make another one the primary
when its machine goes down. PostgreSQL is your own (`glodrik_database_url`) or the installer's on the one machine in
the group `glodrik_database`, without failover. With two Glodrik machines, the database's machine runs the third
Sentinel, so it must be a machine of its own; or use your own Valkey (`glodrik_valkey_url`).

The machines need:

- the same container engine;
- to reach each other at their default IPv4 addresses, which the containers know by the machines' inventory names (or
  `glodrik_name`);
- the Library's collections in an S3 bucket ([above](#the-library-in-an-s3-bucket)) or in a directory all Glodrik
  machines mount, owned by `glodrik`'s user ID (Docker: the API container's user ID on the host, `/etc/subuid`), which
  is then the same on all of them: create the user with that ID before the first run where it would differ. The
  playbook stops if the owner doesn't match. With SELinux, an NFS share needs the containers' label. In `/etc/fstab`,
  it's mounted before Glodrik starts at boot:

  ```text
  nfs.example.com:/export/glodrik-library /srv/glodrik-library nfs context="system_u:object_r:container_file_t:s0",_netdev 0 0
  ```

```yaml
glodrik:
  hosts:
    glodrik-1.example.com:
    glodrik-2.example.com:
  vars:
    glodrik_url: https://glodrik.example.com
    glodrik_proxy_trusted: [192.0.2.10]
    glodrik_library_dir: /srv/glodrik-library
glodrik_database:
  hosts:
    glodrik-db.example.com:
```

| Variable | Default | Meaning |
|---|---|---|
| `glodrik_database_url` | empty | Your own PostgreSQL, as `GLODRIK_DATABASE_URL` (`api/README.md`), instead of a machine in `glodrik_database`; on one machine too |
| `glodrik_database_ca` | empty | A PEM file on the machine with the CA of your own PostgreSQL, for `sslmode=verify-full` in its URL |
| `glodrik_valkey_url` | empty | Your own Valkey or Sentinels, as `GLODRIK_VALKEY_URL`; the installer then runs neither; on one machine too |
| `glodrik_library_dir` | empty | The directory for the Library's collections on each machine, instead of the volume `glodrik-library` |

Then run the playbook as for one machine. It installs the database's machine first, then the Glodrik machines one
after the other. The first Glodrik machine makes the secrets, the HTTPS certificate (with the load balancer's name and
each machine's) and a CA, and the others get copies. Valkey, the Sentinels and the installer's PostgreSQL talk TLS
with certificates from that CA, on ports open only to the other machines: 6379, 26379 and 5432.

The load balancer forwards to `glodrik_port` on each machine ([above](#behind-a-load-balancer)), checks
`GET /api/health` (200 while the machine works, 503 during its update) and keeps each browser on one machine, such as
with a cookie: during an update, the machines run different releases.

To add a machine, add it to the inventory and run the playbook with it and one that has Glodrik already, which it
takes the secrets from: `ansible-playbook playbook.yml --limit glodrik-1.example.com,glodrik-3.example.com`.
To remove one, stop it with `glodrikctl stop --all`, take it out of the inventory and the load balancer, and run the
playbook on the others: the Sentinels forget it. Then remove it on the topology page.

## Host requests

Hosts of your inventories, such as laptops, can ask Glodrik for a run of a template on themselves. They do it on a
port of their own, which serves nothing else, so only their networks need to reach it. Turn it on with
`glodrik_host_request_port`; `glodrik_host_request_sources` limits who may connect (empty: everyone), and
`glodrik_host_request_url` is the address hosts call (default `https://<glodrik_name>:<port>`, behind a load balancer
its address). The port uses Glodrik's certificate and asks hosts for a client certificate, which templates can require.

```yaml
glodrik_host_request_port: 8444
glodrik_host_request_sources: [10.20.0.0/16, 192.0.2.0/24]
```

A load balancer in front must pass this port on as TCP (with the PROXY protocol if you set
`glodrik_proxy_protocol`), not end TLS: otherwise the hosts' client certificates don't reach Glodrik.

## Workers on other machines

A worker on a machine of its own runs the jobs of a [worker zone](https://docs.glodrik.com/administration/worker-zones):
a network that Glodrik may not connect to, such as a DMZ. The machines in the group `glodrik_workers` run only a
worker. It connects to the Glodrik machines, never the other way round: over HTTPS to the worker port, which serves
only the workers' endpoints, and to Valkey with TLS. In a zone it gets the jobs' project commits from the API, so it
needs no access to your git servers. Without `glodrik_worker_zone` it is one more worker of the main zone: it syncs
projects too, and runs jobs of all projects.

```yaml
glodrik:
  hosts:
    glodrik.example.com:
  vars:
    glodrik_worker_port: 8445
glodrik_workers:
  hosts:
    worker-dmz.example.com:
      glodrik_worker_zone: dmz
```

| Variable | Default | Meaning |
|---|---|---|
| `glodrik_worker_port` | 0 | The HTTPS port on the Glodrik machines for the workers; required with machines in `glodrik_workers` |
| `glodrik_worker_sources` | the machines in `glodrik_workers` | Addresses that may connect to the worker port; empty: everyone |
| `glodrik_worker_zone` | empty | On a machine in `glodrik_workers`: its worker's zone (`GLODRIK_WORKER_ZONE`); empty: the main zone |
| `glodrik_worker_api_url` | `glodrik_url`'s host on `glodrik_worker_port` | The address the workers reach the worker port by |

Set the same container engine, user and registries for `glodrik_workers` as for `glodrik`, and `glodrik_valkey_url`
if you set it there. Then run the playbook with the Glodrik machines: it installs the workers last. Each gets the
worker token, Glodrik's certificate and the installer's CA, and registers under its `glodrik_name`.

Firewalls between the networks let the workers' machines connect to the Glodrik machines on:

- `glodrik_worker_port`;
- Valkey: with one Glodrik machine, port 6380 (Valkey's TLS port, which the playbook opens for them); with several,
  6379 on each and the Sentinels' 26379; your own Valkey (`glodrik_valkey_url`) on its ports.

With a load balancer in front, it forwards the worker port to each Glodrik machine as it does `glodrik_port`, and
`glodrik_url`'s host name reaches it from the workers' networks too, or set `glodrik_worker_api_url`.

## The Library in an S3 bucket

The Library keeps its collections in the volume `glodrik-library`. To keep them in an S3-compatible bucket instead
(AWS S3, Ceph, Garage, SeaweedFS, …), name the bucket:

```yaml
glodrik_library_s3_bucket: glodrik-library
glodrik_library_s3_endpoint: https://s3.example.com
glodrik_library_s3_region: eu-central-1
glodrik_library_s3_access_key: glodrik
glodrik_library_s3_secret_key: "{{ vault_glodrik_library_s3_secret_key }}"
```

| Variable | Default | Meaning |
|---|---|---|
| `glodrik_library_s3_bucket` | empty | The bucket; empty for the volume |
| `glodrik_library_s3_endpoint`, `glodrik_library_s3_region` | empty | The S3 server's address (empty for AWS S3) and the bucket's region |
| `glodrik_library_s3_prefix` | empty | A prefix for the Library's files in the bucket |
| `glodrik_library_s3_access_key`, `glodrik_library_s3_secret_key` | empty | The bucket's keys, kept as the secret `glodrik-library-s3-credentials`; empty for the machine's own, such as an AWS instance role |
| `glodrik_library_s3_ca` | empty | A PEM file on the machine with the CA of the S3 server, if it's not publicly trusted |

The bucket must exist. Files already in the volume move with any S3 client before the playbook runs, such as
`podman volume mount glodrik-library` (in `podman unshare`) and `aws s3 sync <that directory> s3://<bucket>/<prefix>`,
leaving out the directory `.incoming`.

## The first job

A job needs a project, an inventory, a credential and an execution environment. For a first try, use the image
`glodrik-management-ee` from `images.txt` as the execution environment's image.

With Podman, containers can't reach the machine they run on by its own address, so Glodrik can't manage its own machine
this way.

To see how that's set up, load the demo data into the organization `Default`: a credential, a project
(https://github.com/glodrik-forge/demo), an inventory and two templates that run on `localhost`, in the execution
environment. In **Templates**, open **Demo Template** for the hello playbook or **Demo Deployment** to try a survey with
conditional questions.

```sh
podman exec glodrik-api python -m glodrik_api demo-data            # --organization and --team for others
podman exec glodrik-api python -m glodrik_api demo-data --remove   # deletes them with their jobs
```

With Docker, use `docker exec` instead.

## Without internet access

The collections are in the installer, so the machine that runs it needs nothing from the internet. The machines need the
packages of their distribution and the images in `images.txt`, from your own registry or from files.

### Your own registry

Mirror these repositories with these tags. `<version>` is Glodrik's version:

| Repository | Tag | Needed by |
|---|---|---|
| `ghcr.io/glodrik-forge/glodrik-api` | `<version>` | Glodrik |
| `ghcr.io/glodrik-forge/glodrik-worker` | `<version>` | Glodrik |
| `ghcr.io/glodrik-forge/glodrik-frontend` | `<version>` | Glodrik |
| `ghcr.io/glodrik-forge/glodrik-broker` | `<version>` | Glodrik's worker |
| `ghcr.io/glodrik-forge/glodrik-management-ee` | `<version>` | Glodrik's worker |
| `ghcr.io/glodrik-forge/glodrik-gateway` | `<version>` | Gateways |
| `ghcr.io/glodrik-forge/glodrik-debug` | `<version>` | `glodrikctl debug`, on Glodrik's and the gateways' machines |
| `quay.io/hummingbird/postgresql` | `19` | Glodrik |
| `quay.io/hummingbird/valkey` | `9` | Glodrik |

The tags of `quay.io/hummingbird` get updates, so sync them regularly. Then set the registries in `inventory.yml`; the
name and tag of each image stay the same:

```yaml
glodrik_image_ghcr_registry: registry.example.com/glodrik-forge
glodrik_image_hummingbird_registry: registry.example.com/hummingbird
glodrik_gateway_image_ghcr_registry: registry.example.com/glodrik-forge
```

The last one is for gateways.

### Image files

1. On a machine with internet access and Podman, in the unpacked installer, download the images and save them:

   ```sh
   xargs -n 1 podman pull < images.txt
   podman save -m -o glodrik-images.tar $(grep -vE 'broker|management-ee|gateway' images.txt)
   podman save -m -o glodrik-worker-images.tar $(grep -E 'broker|management-ee' images.txt)
   podman save -o glodrik-gateway-image.tar $(grep gateway images.txt)
   ```

   The last file is only for gateways. With Docker, use `docker pull` and `docker save` without `-m`.

2. Copy the files to the Glodrik machine, where the user `glodrik` can read them, and the gateway's file to the
   gateways' machines.
3. Set `glodrik_pull: false` in `inventory.yml`, and `glodrik_gateway_pull: false` for gateways. Run the playbook. On a
   new machine, it sets up the user `glodrik` and stops with `Some required images are not present on the host.`
4. On the Glodrik machine, import the images as `glodrik`:

   ```sh
   export XDG_RUNTIME_DIR=/run/user/$(id -u)
   podman load -i glodrik-images.tar
   ```

   With Docker, use `docker load` instead of `podman load`.

5. Run the playbook again. It starts Glodrik. On new gateway machines, it then stops with the same message: import
   `glodrik-gateway-image.tar` there as in step 4 and run it once more.
6. The worker keeps its images in its own storage. On the Glodrik machine, import them as `glodrik`:

   ```sh
   podman exec -i glodrik-worker podman load < glodrik-worker-images.tar
   ```

   With Docker, use `docker exec` instead of `podman exec`.

For an update, import the new release's files on all machines before you run its playbook. Import the images of your own
execution environments as in step 6 too, and set their pull policy to **If missing** or **Never**.

## Gateways

A gateway lets Glodrik reach hosts in a network it has no direct access to. It runs on its own machine in that network,
never on Glodrik's: Glodrik's containers can't reach their own machine's address.
Uncomment `glodrik_gateways` in `inventory.yml`, replace `gateway.example.com` with that machine's name, and run the
playbook again.

The playbook creates the user `glodrik` there too, copies the public key of Glodrik's user CA to it (never the private
key), and starts the gateway on port 2222. If firewalld or ufw is active, only Glodrik's machine may reach that port.
Then it registers the gateway in Glodrik, owned by the organization `Default`, so the inventories can use it right away.

| Variable | Default | Meaning |
|---|---|---|
| `glodrik_gateway_allow_from` | empty: Glodrik's machine's default IPv4 address | The addresses that may reach port 2222, as the gateway sees them |
| `glodrik_gateway_glodrik_host` | the first machine in `glodrik` | The Glodrik machine whose user CA the gateway trusts |
| `glodrik_gateway_user` | `glodrik` | The user that runs the gateway |
| `glodrik_gateway_pull` | `true` | `false`: use the image that is on the machine |
| `glodrik_gateway_register` | `true` | `false`: don't register the gateway in Glodrik |
| `glodrik_gateway_name` | the inventory name | The gateway's name in Glodrik |
| `glodrik_gateway_address` | the machine's default IPv4 address | The address Glodrik's workers reach the gateway at |
| `glodrik_gateway_organization` | `Default` | The organization that owns the gateway in Glodrik |
| `glodrik_gateway_team` | empty: the whole organization | The team that owns the gateway in Glodrik |

## :gear: Manage the services

`glodrikctl` shows, starts and stops all of Glodrik's containers, with Podman or Docker. Run it as root or as the
user `glodrik`:

```sh
glodrikctl status
glodrikctl stop
glodrikctl start
glodrikctl restart
glodrikctl stop --all
```

`status` shows one line per container, network, volume and socket, and `maintenance-mode`, which is `on` while the proxy
shows the maintenance page. Its exit status is 3 if one of them isn't running or is missing, or while `maintenance-mode`
is `on`. Stopping lets a running job finish, for at most 5 minutes. `stop` leaves the proxy running: it shows a
maintenance page in browsers (and answers 503 to the API's clients) until `start`. `stop --all` stops the proxy too. A
stopped Glodrik starts again when the machine boots. On a gateway's machine, `glodrikctl` does the same for the gateway.

Glodrik's images have no shell or tools. To look into a running container, start a
[troubleshooting container](../../debug/README.md) beside it, with `ps`, `ss`, `curl`, `psql`, `strace`, `tcpdump` and
more. The shell starts in the container's files (`/proc/1/root`); `exit` removes it again:

```sh
glodrikctl debug glodrik-api
glodrikctl debug glodrik-worker ps -ef
```

The logs, as `glodrik`, after `sudo -iu glodrik` and `export XDG_RUNTIME_DIR=/run/user/$(id -u)`:

| Engine | Command |
|---|---|
| Podman | `podman logs glodrik-api` (or `-worker`, `-frontend`, `-proxy`, `-postgres`, `-valkey`) |
| Docker | `docker logs glodrik-api` (or `-worker`, `-frontend`, `-proxy`, `-postgres`, `-valkey`) |

Settings are on Glodrik's settings page. The playbook writes the files in `~/.config/glodrik` again each time, except
`ca` and `tls`, so changes to the others are lost.

## Update

Make a backup, then download and unpack the new release's installer as above. Copy the `inventory.yml` of the
installer you used before into its directory, and run the playbook there:

```sh
ansible-playbook playbook.yml
```

It pulls the new release's images ([mirror or import them](#without-internet-access) first without
internet access). If an image or a setting changed, it
updates the database and restarts Glodrik, with the maintenance page meanwhile. Gateways are updated the same way. An installer older than the installed
Glodrik stops before it changes anything: the database can't go back to an older version. If a run stops on its way,
the next one finishes the restart.

On several machines, it updates one machine after the other while the others keep Glodrik running. To update one
machine per run, such as one a day, limit the run to it: `ansible-playbook playbook.yml --limit glodrik-2.example.com`.
A release works beside the previous one only: the installer doesn't update a machine while another one runs an older
release. Update that one first, or remove it on the topology page if it's gone.

### From the UI

On several machines, a system administrator can update from the UI, under Administration › Topology › Machines: one
machine, or all that can be, one after the other. A worker runs this installer on the machine to update, over SSH.
That needs:

- A machine credential for the template "Update Glodrik" (team "Glodrik"), or for each machine: a user with sudo,
  as for the installer.
- SSH from the workers to the machines.
- Another worker that is online, in the machine's worker zone if it has one.

Update with the installer instead: the database's machine, the only machine that runs Glodrik, the only worker of a
zone, a machine the installer reaches without SSH, and machines whose images or version are set in the inventory.

Each run of the installer saves the machine's settings in `/etc/glodrik-installer/`, readable by root only: an update
from the UI has no inventory and takes them from there. After a change of the inventory, run the installer. To try such
an update from the command line, run `update.yml` for one machine:
`ansible-playbook -i glodrik-2.example.com, update.yml`.

Jobs running on the machine get 5 minutes to finish, then they are stopped. A gateway is updated once no job uses it,
or after 5 minutes.

When a release moves to a new PostgreSQL major version (its changelog says so), the old database can't be opened by
the new one: take the database out with the old version, start with an empty one, and put it back.

1. On the machine, as `glodrik`:

   ```sh
   podman exec glodrik-postgres pg_dump -U glodrik -Fc glodrik > glodrik.dump
   systemctl --user stop glodrik-worker glodrik-proxy.socket glodrik-proxy glodrik-frontend glodrik-api glodrik-postgres
   podman volume rm glodrik-postgres
   ```

   With Docker:

   ```sh
   docker exec glodrik-postgres pg_dump -U glodrik -Fc glodrik > glodrik.dump
   docker stop glodrik-worker glodrik-proxy glodrik-frontend glodrik-api glodrik-postgres
   docker rm glodrik-postgres
   docker volume rm glodrik-postgres
   ```

2. Update as above, with the new release's installer.
3. On the machine, as `glodrik`:

   ```sh
   systemctl --user stop glodrik-worker glodrik-proxy.socket glodrik-proxy glodrik-frontend glodrik-api
   podman exec glodrik-postgres dropdb -U glodrik glodrik
   podman exec glodrik-postgres createdb -U glodrik glodrik
   podman exec -i glodrik-postgres pg_restore -U glodrik -d glodrik < glodrik.dump
   ```

   With Docker:

   ```sh
   docker stop glodrik-worker glodrik-proxy glodrik-frontend glodrik-api
   docker exec glodrik-postgres dropdb -U glodrik glodrik
   docker exec glodrik-postgres createdb -U glodrik glodrik
   docker exec -i glodrik-postgres pg_restore -U glodrik -d glodrik < glodrik.dump
   ```

4. Run the playbook again.

## :floppy_disk: Backup and restore

A backup is the database, the Library's volume `glodrik-library` (its collection tarballs; with a bucket, the
bucket instead), the directory
`~/.config/glodrik` and the installation's secrets. **Without the key in the secret `glodrik-secret-key`, the
credentials stored in the database can't be read.** Keep them together somewhere safe.

```sh
umask 077
podman exec glodrik-postgres pg_dump -U glodrik -Fc glodrik > glodrik.dump
tar -C ~/.config -czf glodrik-config.tar.gz glodrik
podman volume export glodrik-library > glodrik-library.tar
for s in POSTGRES_PASSWORD=glodrik-postgres-password VALKEY_PASSWORD=glodrik-valkey-password \
  GLODRIK_WORKER_TOKEN=glodrik-worker-token GLODRIK_SECRET_KEY=glodrik-secret-key; do
  echo "${s%%=*}=$(podman secret inspect --showsecret --format '{{.SecretData}}' "${s#*=}")"
done > glodrik-secrets.env
```

With Docker, which makes the same files:

```sh
umask 077
docker exec glodrik-postgres pg_dump -U glodrik -Fc glodrik > glodrik.dump
tar -C ~/.config --exclude=glodrik/secrets --exclude=glodrik/user_ca --exclude=glodrik/compose.yml \
  -czf glodrik-config.tar.gz glodrik
docker cp -q glodrik-api:/var/lib/glodrik/library/. - > glodrik-library.tar
for s in POSTGRES_PASSWORD=glodrik-postgres-password VALKEY_PASSWORD=glodrik-valkey-password \
  GLODRIK_WORKER_TOKEN=glodrik-worker-token GLODRIK_SECRET_KEY=glodrik-secret-key; do
  echo "${s%%=*}=$(rootlesskit cat ~/.config/glodrik/secrets/"${s#*=}")"
done > glodrik-secrets.env
```

To restore on a new machine, with either engine:

1. As root there, create the user: `useradd -m glodrik`.
2. As `glodrik`, unpack the directory and put the secrets in it:

   ```sh
   mkdir -p ~/.config
   tar -C ~/.config -xpzf glodrik-config.tar.gz
   install -m 600 glodrik-secrets.env ~/.config/glodrik/secrets.env
   ```

3. Install as above, with the new machine in the inventory. The playbook takes over the secrets from
   `secrets.env` and removes the file.
4. On the machine, as `glodrik`, replace the database and the Library's files:

   ```sh
   systemctl --user stop glodrik-worker glodrik-proxy.socket glodrik-proxy glodrik-frontend glodrik-api
   podman exec glodrik-postgres dropdb -U glodrik glodrik
   podman exec glodrik-postgres createdb -U glodrik glodrik
   podman exec -i glodrik-postgres pg_restore -U glodrik -d glodrik < glodrik.dump
   podman volume import glodrik-library glodrik-library.tar
   ```

   With Docker:

   ```sh
   docker stop glodrik-worker glodrik-proxy glodrik-frontend glodrik-api
   docker exec glodrik-postgres dropdb -U glodrik glodrik
   docker exec glodrik-postgres createdb -U glodrik glodrik
   docker exec -i glodrik-postgres pg_restore -U glodrik -d glodrik < glodrik.dump
   docker cp - glodrik-api:/var/lib/glodrik/library < glodrik-library.tar
   rootlesskit chown -R 65532:65532 ~/.local/share/docker/volumes/glodrik-library/_data
   ```

5. Run the playbook again.
6. Sync the projects in Glodrik: their clones aren't in the backup.

## Remove

**This deletes all of Glodrik's data.**

```sh
glodrikctl stop --all
systemctl --user disable glodrik-proxy.socket
rm ~/.config/containers/systemd/glodrik* ~/.config/systemd/user/glodrik-proxy.socket
systemctl --user daemon-reload
podman volume rm glodrik-postgres glodrik-valkey glodrik-library glodrik-worker
podman network rm glodrik-web glodrik-api glodrik-db glodrik-valkey glodrik-egress
podman secret rm $(podman secret ls -q --filter name=glodrik-)
rm -rf ~/.config/glodrik ~/.local/share/glodrik ~/.config/glodrikctl.conf
```

On several machines, also remove the volume `glodrik-sentinel` where it exists. The database's own machine has no
proxy socket and fewer volumes and networks: errors about those are harmless.

With Docker:

```sh
docker compose -f ~/.config/glodrik/compose.yml down -v
rootlesskit rm -rf ~/.config/glodrik
rm ~/.config/glodrikctl.conf
```

Then, as root: `rm -r /usr/bin/glodrikctl /etc/glodrik-installer`.
