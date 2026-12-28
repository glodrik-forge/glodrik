# :gear: Glodrik worker

The worker takes jobs from Valkey, fetches their specifications from the API, runs playbooks or syncs, and
streams results back. Playbook jobs use rootless Podman to run an execution environment (EE) beside a
[connection broker](../broker/README.md), which manages their SSH and WinRM connections.

Use `serve` for the queue. Use `run` for a single job specification during development or debugging.

## :computer: Run a job locally

```
python3.15 -m venv .venv && .venv/bin/pip install -e '.[test]'
GLODRIK_DEV_CA=/path/to/user_ca .venv/bin/python -m glodrik_worker run spec.json --events events.jsonl
.venv/bin/python -m glodrik_worker render spec.json /tmp/eedir   # EE directory only, no secrets
.venv/bin/pytest
```

`run` exits with the playbook's return code.

| Setting | Meaning |
|---|---|
| `GLODRIK_DEV_CA` | Development CA key for standalone `run`. With `serve`, the API signs gateway certificates. |
| `GLODRIK_BROKER_IMAGE` | Default `localhost/glodrik-broker:latest` |
| `GLODRIK_JOB_ROOT` | Default `$XDG_RUNTIME_DIR/glodrik/jobs`, a tmpfs (in the image: `/run/user/65532/glodrik/jobs`) |
| `GLODRIK_EE_UID` | The EE's UID, default 1000. The broker runs as 65532; both map to the worker's own user. |
| `GLODRIK_PODMAN` | Default `podman` |

The system tests (`../tests/system`) run the worker with the backend, the broker and real EEs.

## :electric_plug: Run the queue worker

```
set -a; . ~/.local/state/glodrik-dev/env; set +a     # from dev/dev.py
.venv/bin/python -m glodrik_worker serve
```

For each job, the worker:
1. Tells the API it started it. The API refuses if the job isn't pending any more.
2. Fetches the spec and runs the job. Once it knows the hosts in scope, before the playbook starts, it reports them (`PUT /api/internal/jobs/{id}/scope`), so the job runs list shows how many are done; a failed report is only logged. Until the output starts, it reports what it does (`PUT /api/internal/jobs/{id}/step`): pulling or preparing an image, copying or reading the project, starting the playbook. The job's page shows it.
3. Masks each ansible-runner event and writes it to the Valkey event stream as soon as ansible-runner writes it.
4. Reports status, rc, EE digest, scope and the number of events sent.
5. Acknowledges the queue entry.

After a crash, it first looks at the entries it had read but not acknowledged; the API doesn't start those jobs again, and ends the ones that ran when the worker was stopped, with an error saying so. Jobs that waited for a free slot run then. On SIGTERM it finishes the running jobs, starts no waiting one, then exits.

| Setting | Meaning |
|---|---|
| `GLODRIK_API_URL`, `GLODRIK_WORKER_TOKEN` | The API and the worker's token. `GLODRIK_WORKER_TOKEN_FILE` names a file with the token instead |
| `GLODRIK_VALKEY_URL`, `GLODRIK_VALKEY_PREFIX` | Queue and event stream; the prefix must match the API's. `GLODRIK_VALKEY_URL_FILE` names a file with the URL instead |
| `GLODRIK_WORKER_NAME` | Default the hostname. The API knows the worker, its copies and its queue by this name, so it should stay the same across restarts; set it for several workers on one machine |
| `GLODRIK_MANAGEMENT_EE` | EE for project and inventory syncs and for extracting commits, default `localhost/glodrik-management-ee:latest`: Glodrik's management EE, built from `management-ee/` |
| `GLODRIK_PROJECT_CACHE` | The worker's clones of git projects, default `~/.local/share/glodrik/projects` (in the image: `/var/lib/glodrik/projects`) |
| `GLODRIK_WORKER_JOBS` | `all` (default), `syncs` or `playbooks`: which queues the worker takes jobs from |
| `GLODRIK_WORKER_ZONE` | The worker zone it runs jobs for (made at its first heartbeat if no admin made it); unset: the main zone. A worker in a zone runs the jobs of the hosts set to it and the syncs of the sources set to it, and nothing else. It copies no clones: it downloads each job's commit from the API, which the worker that synced it makes and sends when the API asks (`archives.py`) |
| `GLODRIK_WORKER_PARALLEL_JOBS` | Playbook jobs, project and inventory syncs the worker runs at a time. Set, it wins and locks the field in **Topology → Workers**; otherwise an admin's choice there (the heartbeat's answer, applied at once), else one per 2 CPUs, as many as fit into half of the RAM beyond 1.5 GB at 512 MB each, at least 1 |
| `GLODRIK_WORKER_LIBRARY_JOBS` | Library jobs (imports, remote source syncs) the worker runs at a time, beside its other jobs. Set, it wins and locks the field in **Topology → Workers**; otherwise an admin's choice there (the heartbeat's answer, applied to the next job), else one per 4 CPUs, as many as fit into the other half of the RAM beyond 1.5 GB, at least 1 |
| `GLODRIK_WORKER_LIBRARY_THREADS` | Collection versions each Library job imports at once; as `GLODRIK_WORKER_LIBRARY_JOBS` it wins over the UI; default the CPUs divided by the jobs, fewer if the RAM is short. An import uses one CPU and about 150 MB while it runs. Downloads and sends use at least 4 and at most 8 at once |
| `GLODRIK_PROJECT_SOURCE` | On a worker taking syncs: where other workers copy its clones from, a path or `ssh://[user@]host[:port][/path]` (with rrsync, `/` is its directory) |
| `GLODRIK_PROJECT_SSH_KEY` | On workers copying clones: the SSH private key for the source |
| `GLODRIK_PROJECT_PULL_TIMEOUT` | Seconds one copy may take, default 600 |
| `GLODRIK_PROJECT_CLEANUP_INTERVAL` | Seconds between cleanups of the project cache, default 3600 (the first five minutes after start); 0 turns it off |
| `OTEL_EXPORTER_OTLP_ENDPOINT` and the other standard `OTEL_*` variables | OpenTelemetry over OTLP/HTTP (`telemetry.py`), as the API's. The worker sends where the API's settings page says (its heartbeat answer's `telemetry`, followed within 15 s), unless its own `OTEL_EXPORTER_OTLP_ENDPOINT` names another; without an endpoint nothing is sent. Traces: a span per job (`job`, with its kind and status); the calls to the API carry its trace context. Metrics: `glodrik.worker.jobs.running`, `glodrik.worker.job.duration` (by kind and status), `glodrik.worker.image.pulls` (by result), `glodrik.worker.disk.utilization` (the project cache's file system), `glodrik.broker.connections` (by gateway id, `direct` without one, and result: ok, auth_failed, unreachable, failed) and `glodrik.broker.connect.duration` (by gateway), from the broker's `connections.jsonl`, `glodrik.gateway.up` (1 or 0, by gateway id: the latest check of each gateway this worker connects to directly) and `glodrik.gateway.check.duration` (by gateway, until the sshd's greeting), the host's CPU, memory and file systems, the process's CPU and memory. Logs with their job's trace. `service.name` `glodrik-worker`, `service.instance.id` the worker's name. |

Gateway certificates come from the API (`POST /api/internal/jobs/{id}/certificate`), so the worker never holds the CA. `GLODRIK_DEV_CA` is only for `run`.

Plays with `hosts: localhost` run in the EE and need no connection, so `localhost` isn't part of the scope. A job that uses no gateway needs no certificate.

## :package: Run in a container

```sh
podman build -t localhost/glodrik-worker:latest -f worker/Containerfile .    # from the repository's root
```

The image has podman: the worker starts the jobs' containers with its **own rootless podman, inside its container**.
It has no access to the host's podman or to the other services' containers. Its images (execution environments, the
broker, the management EE) and the projects' clones are in a volume:

```sh
podman run -d --name glodrik-worker --env-file worker.env --network host \
    --security-opt label=type:container_engine_t --security-opt unmask=ALL --device /dev/net/tun \
    --tmpfs /run/user/65532:rw,mode=0700,U -v glodrik-worker:/var/lib/glodrik \
    localhost/glodrik-worker:latest
```

- `label=type:container_engine_t` is SELinux's type for containers that run containers. Inside, SELinux doesn't
  separate anything: the jobs' containers have the worker's label, and their users map to the worker's user (step 6).
  They are kept apart from the worker and each other by their namespaces (mounts, processes, network) only.
- `unmask=ALL`: podman inside masks the paths of `/proc` and `/sys` for its containers itself, and can't over the
  outer podman's masks.
- `/dev/net/tun` for pasta, the jobs' network.
- Glodrik's own name (the Library's address) maps to the host's gateway address (`--add-host <name>:host-gateway`): a rootless container's network has the host's IP address, so the host isn't reachable by it. The worker's [containers.conf](containers.conf) turns off pasta's own mapping of that address (`--map-guest-addr none`), so the jobs pass it on to the worker's network.
- `GLODRIK_TRUSTED_CA` names a PEM file with Glodrik's own HTTPS certificate or its CAs (the installer gives the worker a copy of the certificate): project syncs add it to their CA bundle, and test runs to the one ansible-galaxy uses in their EE, so both can install from the Library with a self-signed certificate. The worker trusts it for its own calls too, when `GLODRIK_API_URL` is HTTPS (a worker on another machine, through the proxy's worker port).
- `/run/user/65532` (a tmpfs) is `XDG_RUNTIME_DIR`: the job directories (secrets included, `GLODRIK_JOB_ROOT`) and
  podman's runtime files. The usual place, which AppArmor's profile for pasta (Ubuntu) allows its network namespaces in.
- `/var/lib/glodrik`: podman's storage (`storage.conf`) and the clones (`GLODRIK_PROJECT_CACHE`).
- The container's processes run under catatonit, which collects the processes podman leaves behind.
- The jobs' containers share the worker's UTS namespace (`containers.conf`): inside a rootless container, they can't
  have one of their own.
- Glodrik's own images are pulled when needed (step 6b), with the logins in `REGISTRY_AUTH_FILE` if set. An image
  built on the host goes in with `podman save IMAGE | podman exec -i glodrik-worker podman load`.
- In rootless Docker, the options are `--security-opt seccomp=seccomp.json` with podman's own list of system calls
  (`install/ansible/roles/glodrik/files/config/glodrik/seccomp.json`), `--security-opt systempaths=unconfined`,
  `--device /dev/net/tun` and `--tmpfs /run/user/65532:rw,exec,mode=0700,uid=65532,gid=65532`: Docker mounts a tmpfs
  `noexec`, and jobs run programs from their directory.
- `--network host` reaches a backend on the host's loopback, as in development. On the backend's container network,
  use that network instead.

## :cloud: Run on Kubernetes or OpenShift

With `GLODRIK_RUNTIME=kubernetes` the worker (the same image) starts no containers itself: each job, sync and
inspection becomes a pod, created, run and removed with `kubectl`. Removing waits until the pod and its pull secret are
gone, as `podman rm` does, because steps of one job reuse pod names (a sync's tag listing, a Library sync's steps). A playbook job is one pod: the broker and the EE
side by side, sharing the pod's network and the broker's connections; the steps before the playbook (reading the
vaulted content, the hosts in scope) run in its EE too. Each container of a pod sleeps until the worker runs its command
with `kubectl exec`; the worker's directories go in and out through `exec` as well (secret variables as a file, never
in the pod's definition), and ansible-runner's events come back while it writes them. The node pulls the images: an
EE with its pull policy (`Always`, `IfNotPresent`, `Never`) and its registry login as a pull secret that goes with the
pod; Glodrik's own images when missing.

Run the workers as a StatefulSet in a namespace of their own, apart from the API, PostgreSQL and Valkey: their pods
start there, and the project clones are on a volume of each worker that the pods mount.

| Setting | Meaning |
|---|---|
| `GLODRIK_RUNTIME` | `kubernetes`; default `podman` |
| `GLODRIK_KUBE_NAMESPACE` | The namespace of the pods: the worker's own (from `metadata.namespace`) |
| `GLODRIK_WORKER_NAME` | The worker's pod name (`metadata.name`): its pods carry it (`glodrik.com/worker`), and a worker removes those it left behind when it starts again |
| `GLODRIK_KUBE_CACHE_CLAIM` | The worker's ReadWriteOnce volume claim, mounted at `GLODRIK_PROJECT_CACHE`: the pods mount the clones from it. Without one, they are copied into each pod and back |
| `GLODRIK_KUBE_NODE` | The worker's node (`spec.nodeName`): with a claim, the pods run there |
| `GLODRIK_KUBE_UID` | Plain Kubernetes: the user the pods run as. OpenShift picks one from the namespace's range |
| `GLODRIK_KUBECTL` | The client, default `kubectl` (`oc` works too) |
| `GLODRIK_JOB_ROOT` | A memory volume (`emptyDir` with `medium: Memory`): the job directories hold secrets |
| `/var/lib/glodrik` | The image's home is its own user's only (its rootless podman needs that): mount an `emptyDir` there for the user Kubernetes or OpenShift picks, and the claim at `/var/lib/glodrik/projects` |

The worker's service account needs, in its namespace:

```yaml
rules:
  - apiGroups: [""]
    resources: [pods]
    verbs: [create, get, list, delete]
  - apiGroups: [""]
    resources: [pods/exec]
    verbs: [create, get]
  - apiGroups: [""]
    resources: [secrets]               # the EEs' pull secrets
    verbs: [create, patch, list, delete]
```

The pods run without a service account token, as a non-root user without capabilities, with the default seccomp
profile. Pods that need no network carry the label
`glodrik.com/network=none`: a NetworkPolicy without rules for them takes their network away.

## Git projects

[`projects.py`](src/glodrik_worker/projects.py) handles Git syncs. A spec of kind `project_sync` runs Glodrik's own sync playbook ([`src/glodrik_worker/playbooks/sync.yml`](src/glodrik_worker/playbooks/sync.yml), `ansible.builtin.git`, clean under ansible-lint's production profile) in `GLODRIK_MANAGEMENT_EE` with only that project's clone mounted; nothing from the repository runs.

Run commands, every team's template of Glodrik's own, has its playbook in the worker: a spec's `built_in` (`run_commands`, instead of `project_dir` or a commit) is [`src/glodrik_worker/built_in/run_commands/`](src/glodrik_worker/built_in/run_commands/), copied as a local project's directory. It includes the task file of the survey's `run_module` (`ping`, `setup`, `command` or `shell`, with `run_arguments` or the facts filter `run_filter`) and shows the command's output or the facts gathered.

Update Glodrik (`built_in` `update_glodrik`) only imports the playbook `/usr/share/glodrik/installer/update.yml` of the [management EE](../management-ee/README.md) it runs in, the one of the version to install, so a worker can install a newer Glodrik than its own. The job gets that installer's collections and pipelining. When a heartbeat's answer asks for it (`release_tags`), the worker lists the management EE's tags with `podman search --list-tags` and reports them.

The source control credential goes to the sync's tmpfs job directory and reaches git through an askpass script ([`src/glodrik_worker/scripts/askpass.sh`](src/glodrik_worker/scripts/askpass.sh), clean under shellcheck), so it never lands in the clone's configuration; a key's passphrase is removed from the copy there, because the git module doesn't let ssh ask. A sync fetches the spec's branch, or the remote's default branch (`git ls-remote --symref`; the git module's `HEAD` would follow whatever an earlier sync of a template's branch checked out). Every synced commit gets `refs/glodrik/<commit>`, and so does every submodule commit in the submodule's clone. Submodules are always fetched at their pinned commits; with track submodules, `git submodule update --remote` moves them to their branch. The sync reports each submodule's path, commit and clone, and jobs extract each one at its recorded commit. The project's proxy (with the proxy credential's login) and CAs (added to the EE's bundle by the playbook) reach git and git-lfs as `GIT_CONFIG_*` environment variables, so nothing lands in the clone's configuration. `GIT_LFS_SKIP_SMUDGE=1` keeps checkouts and `git archive` from downloading LFS files; with Git LFS on, the sync runs `git lfs fetch` for the commit and in every submodule for its commit (files missing on the server are a warning, not an error, and the EE needs `git-lfs`), and the extraction replaces pointer files by their content from the clone (a submodule's from its own clone), checking SHA-256 and size; files it doesn't have stay pointer files, and the job reports them as a warning. A failed sync reports a short reason from git's messages (`projects.sync_failure_reason`: fixed phrases such as "Authentication failed (publickey)", never output text).

When **Install requirements** is enabled, the sync installs `collections/requirements.yml` and `roles/requirements.yml` with `ansible-galaxy` (the organization's servers as `ANSIBLE_GALAXY_SERVER_LIST`, through the project's proxy and CAs) into a directory beside the clone, and commits them on top of the synced commit as `.glodrik/` with a temporary index (`git commit-tree`); the clone's branch, index and working tree stay as they are. It reports that content commit; jobs extract it instead of the synced commit, and get `.glodrik/collections` and `.glodrik/roles` first in `ANSIBLE_COLLECTIONS_PATH` and `ANSIBLE_ROLES_PATH`. Worker processes on one machine share the clones: a sync locks its project (`<project>.lock` next to the clones), extracting a commit only keeps syncs out. A sync or job past its timeout (from the spec) has its containers stopped and is reported `failed`, "timed out after N s". A canceled one (the API sets `<prefix>:cancel:<job>`, checked every second) has them stopped the same way and is reported `canceled`; a sync first removes git lock files a stopped sync may have left in the clone. The worker then reads what the commit offers and lists its playbooks' tags, as tasks in the sync's output before its recap ([`steps.py`](src/glodrik_worker/steps.py)); a playbook whose tags can't be listed is named there and doesn't fail the sync. The tags come from `ansible-playbook --list-tags` ([`tags.py`](src/glodrik_worker/tags.py)), which can run the project's code (its plugins), so it gets a container of its own: without network, the credential or a writable clone. It reports the commit with that ([`src/glodrik_worker/catalog.py`](src/glodrik_worker/catalog.py)): the playbooks (YAML files whose top level is a list of plays, outside `roles/`, `collections/`, `group_vars/`, `host_vars/` and hidden directories) with the first play's name, the roles in `roles/` directories, vendored collections, and the roles and collections installed from the requirements files with their versions, read from the install directory before the worker removes it. Texts are shortened, lists capped, links not followed.

A playbook job of a Git project gets exactly its recorded commit: `git archive` runs in the management EE without network, and the worker unpacks it with tarfile's `data` filter, so links out of the project, absolute paths and device files are refused.

Once an hour (`GLODRIK_PROJECT_CLEANUP_INTERVAL`), the worker removes clones of projects the API no longer lists; a worker that syncs also asks the API per project, under the project's lock, which commits to keep, drops the other `refs/glodrik` refs (in submodules' clones too), expires reflogs and runs `git gc`, and removes LFS objects no remaining commit references (`git lfs ls-files --all`). That runs in the management EE without network ([`src/glodrik_worker/scripts/prune.sh`](src/glodrik_worker/scripts/prune.sh), clean under shellcheck). A project whose sync the API still sees as pending or running is skipped.

## Inventory sources

[`inventory.py`](src/glodrik_worker/inventory.py) handles inventory syncs. A spec of kind `inventory_sync` runs Glodrik's own playbook ([`src/glodrik_worker/playbooks/inventory.yml`](src/glodrik_worker/playbooks/inventory.yml), clean under ansible-lint's production profile) with ansible-runner in the source's EE (`GLODRIK_MANAGEMENT_EE` unless the spec names one), with network but without a broker. It runs `ansible-inventory -i <path> --list --export --output …` in the project's commit (extracted as for a playbook job, copied from the sync's worker first if needed) or a local project's copy. That runs code from the repository (inventory scripts, the project's own plugins), as playbook jobs of the project do. The source credentials' variables and files, the proxy, the CAs (added to the EE's bundle) and `ANSIBLE_INVENTORY_UNPARSED_FAILED`/`ANSIBLE_INVENTORY_ANY_UNPARSED_IS_FAILED` reach that one task only, from `secrets/environment.json` in the job's tmpfs directory, so a source that doesn't parse or can't reach its API fails instead of reporting an empty inventory. ansible-inventory writes variables untemplated: addresses and ports that are templates (`ansible_host: "{{ qemu_vm_ip }}"`) are rendered next, in the same EE and environment, by [`scripts/inventory_addresses.py`](src/glodrik_worker/scripts/inventory_addresses.py) with Ansible's own variable manager and templar and each host's own variables (no facts); only then is the source read a second time. One that can't be rendered stays a template, with its reason in the output, and the API leaves it out with a warning. Variable names Ansible, Python or the shell act on are refused in the spec. The worker reads the JSON (at most 64 MiB), masks the secrets in it and reports it with `finish`; a failed sync reports a short reason (`inventory.failure_reason`: fixed phrases such as "Plugin or Python library missing in the EE", never output text).

## Library

[`library.py`](src/glodrik_worker/library.py) handles the Library's jobs with Glodrik's own playbook ([`src/glodrik_worker/playbooks/library.yml`](src/glodrik_worker/playbooks/library.yml)) and ansible-runner in `GLODRIK_MANAGEMENT_EE`. Workers with the role for syncs take them.

- **`library_import`**: the worker fetches the collection's or role's tarball (`GET /api/internal/jobs/{id}/library-artifact`) and runs [`scripts/library_import.py`](src/glodrik_worker/scripts/library_import.py) in a container **without network**: it unpacks the tarball as plain data, checks MANIFEST.json against the version and FILES.json against every file, reads `meta/runtime.yml` and the README, and lists the modules and plugins with their documentation (one `ansible-doc --metadata-dump`, which runs the collection's code, hence no network), roles (with their README and `meta/argument_specs.yml`) and playbooks. Its output is the import log; the result goes to the API with `finish` (`library`). A failed import reports the first reason ("Manifest doesn't match the files: README.md was changed"). A role (`kind` `role` in the spec) has no manifest: the script finds its directory (the top or its one directory), reads meta/main.yml's `galaxy_info` and dependencies, the README and `meta/argument_specs.yml`, and runs none of its code.
- **`library_sync`**: [`scripts/library_sync.py`](src/glodrik_worker/scripts/library_sync.py) runs first **with network** (the source's proxy and CAs as for a project sync, its token never in the output): it talks to the server's Galaxy v3 API (v1 for the spec's `roles`: an exact version, or every version the version pattern and latest count allow, with the roles they depend on in their newest version unless the Library has one, `have_roles`), picks the versions the filters allow that the Library doesn't have (`have` in the spec) and their dependencies, and lists them with the server's download URL, SHA-256 and size, without downloading them. A git source (`kind` `git`) lists the repository's tags, or a branch's head (`git ls-remote`), picks the tags with the same filters, fetches each version it hasn't seen with all its roles in the Library (`git_seen`) shallowly, finds the spec's roles there (a role's directory, or each role in a namespace's), and packs each into a tarball (`git archive <commit>:<path>`; a branch's version is `0.0.0+<date>.<time>.<commit>`), with the project sync's askpass, SSH key, proxy and CA handling (`projects.git_access`); it reports what each version had (`seen`). The job's directory is a tmpfs (memory), so the rest goes in batches of at most 256 MB (by the server's sizes) and 100 versions: a container with network downloads a batch (`library_sync.py` with the batch, each tarball checked against the server's SHA-256; a git source's tarballs are there already), a container without network imports it as above (`glodrik_fail_on_error` false, so one bad version doesn't stop the rest), the worker sends each tarball (`PUT /api/internal/jobs/{id}/library-artifacts/{sha256}`) and then the version with its import (`POST /api/internal/jobs/{id}/library-versions`), which the API files right away, and removes the batch before the next; the sending is a task in the job's output. An import's result is megabytes (mostly the plugins' documentation), so the worker keeps none, and the end reports only the removals, icons, warnings and `seen`. When a batch fails, what came before stays in the Library and nothing is removed. A version that can't be downloaded or imported is a warning; when there were new versions and none came in, the sync fails. The token goes only to the server itself, also when it redirects a download elsewhere (Automation Hub to its storage). The timeout counts for the whole sync, and its runs are one play with one recap in the output ([`steps.py`](src/glodrik_worker/steps.py)). A container that stops without a result gives its exit status as the error.
- **At once:** the API puts each job's kind on the worker's queue. The worker runs jobs in threads: Library jobs up to `GLODRIK_WORKER_LIBRARY_JOBS` at a time, one update of a Glodrik machine, the others up to `GLODRIK_WORKER_PARALLEL_JOBS`. A further one waits for a free slot of its kind, in order, without holding up the other kinds. Each Library job imports `GLODRIK_WORKER_LIBRARY_THREADS` versions at once and prints each import's log in one piece.

## :arrow_forward: Job lifecycle

1. **EE directory:** project (copied, or a git project's commit), inventory, SSH config and settings. It contains no secrets.
2. **Scope:** `ansible-playbook --list-hosts` runs in the job's EE without network, with the installed `.glodrik/collections` and `.glodrik/roles` on Ansible's paths as for the job (the play's roles load while its hosts are listed), plus the `delegate_hosts` declared in the spec (resolved with `ansible --list-hosts` there if they are patterns). These hosts' connections open at once; with strict scope only they get one, otherwise every inventory host and hosts added at run time connect on demand.
2a. **Gateways reachable:** the gateways the hosts in scope connect to directly are checked from the worker (`gatecheck.py`: TCP and the sshd's greeting, 5 s). If one can't be reached, the job ends with an error naming it and nothing else starts.
3. **Become passwords** of hosts in scope go into the EE's inventory. That's accepted, as in AAP; passwordless sudo is recommended.
4. **Broker directory:** SSH config, keys and passwords of the hosts in scope, and a new key for the gateways. The worker gets that key's certificate signed. Its key ID lists exactly the addresses of the hosts in scope.
5. **Broker:** container `glodrik-job-<id>-broker`, rootless, as UID 65532. It opens the masters; the worker waits for `status.json` to report ready. For a test run, it also waits until the planned hosts are up or have failed, and names the failed ones with address, credential, gateway and reason at the top of the output ([`hostcheck.py`](src/glodrik_worker/hostcheck.py)). The playbook runs anyway.
6. **EE:** container `glodrik-job-<id>-ee`, as UID 1000, in the broker's network namespace, with the shared directory mounted read-only. An OpenSSH master only serves its own kernel UID, so each container gets its own user namespace (`--userns=keep-id`) mapping its user to the worker's user. A podman pod can't do that, because its containers share one user namespace. Broker and EE share an SELinux level (each job its own, where podman can set it: not in the worker's image), but no PID namespace or file systems. `ansible-runner` runs in the EE. `ssh` only reuses the broker's masters; for other hosts, `glodrik-no-master` reports why they can't be reached.
6a. **Images** ([`images.py`](src/glodrik_worker/images.py)): before a job (and an inventory sync with an EE of its own) the worker pulls the image as the spec's `ee_pull` says (`missing`, `always`, `never`; a spec without one: never), logging in with `ee_registry` through an auth file in the job directory (0600, removed after the pull). `GLODRIK_PULL_TIMEOUT` (default 1800 s). A worker that runs playbooks reports its images with the heartbeat and inspects the execution environments the API hands it (`Inspector` in `serve.py`, `scripts/ee_inspect.sh` in the image without network). The first container of an image with a user mapping makes podman copy all its files. The worker has that done before the job's containers start (`images.prepare`), once per image and mapping. `storage.conf` turns off overlayfs's sync of each copied file (`volatile` in `mountopt`), which made it take minutes on XFS; `prepare` syncs the storage once instead.
6b. **Glodrik's own images** (`GLODRIK_BROKER_IMAGE`, `GLODRIK_MANAGEMENT_EE`) run with `--pull=missing`: one removed from the machine (`podman image prune -a`) is pulled again when next needed, with the worker's own registry login if any. Execution environments run with `--pull=never` after step 6a. When podman itself fails to start a container (exit status 125 to 127: no image, no storage, no user namespace), the job's, sync's or Library job's error is podman's last `Error:` line, masked ([`containers.py`](src/glodrik_worker/containers.py)); podman's stderr goes to a file in the job directory, outside the containers' mounts. A container's own output never becomes the error.
7. **Masking:** before an event leaves the worker, every secret of the job's credentials is replaced by `$masked$` in its output and event data. That includes JSON- and repr-escaped, base64 and URL-encoded forms, and each line of a private key. Besides, built-in detectors mask what looks like a secret: private key blocks, AWS access key IDs, GitHub and GitLab tokens, JWTs, bearer and basic authorization, a password in a URL, and the value of anything named like a password, passphrase, secret, token or key (`key=value`, `"key": "value"`, a YAML line, a JSON value under such a key), except Ansible's own placeholders. The spec's `mask_patterns` (the settings page's, Python regular expressions) are masked as well, only their first group's text if they have one; one that doesn't compile fails the job. Event name, counter, uuids and timestamps stay as they are. Error messages and the stdout of `run` are masked too. See `mask.py`. Vault passwords (the spec's `vaults`) go into the EE directory as files with one `--vault-id` each (`env/cmdline`, and the scope's `--list-hosts`); if the project holds vaulted content, `vault.py` decrypts it first in the EE with Ansible's own code (`scripts/vault_scan.py`, with ansible-playbook's Python) and its values are masked too.
8. **Cleanup:** both containers and both directories are removed.

## Job spec v1

The JSON contract between the API and the worker.

```json
{
  "version": 1,
  "job_id": "job-123",
  "ee_image": "quay.io/ansible/awx-ee:latest",
  "project_dir": "/path/to/project",
  "playbook": "site.yml",
  "limit": "webservers",
  "options": {"job_tags": "web", "skip_tags": "", "check_mode": true, "diff_mode": true, "verbosity": 1, "forks": 0,
              "start_at_task": "", "force_handlers": false, "become": false},
  "delegate_hosts": ["mgmt01"],
  "extra_vars": {},
  "credentials": {
    "deploy": {"kind": "ssh", "username": "deploy", "ssh_private_key": "-----BEGIN OPENSSH PRIVATE KEY-----\n..."},
    "ops":    {"kind": "ssh", "username": "ops", "password": "...", "become_password": "..."},
    "win":    {"kind": "ssh", "platform": "windows", "username": "LAB\\deploy", "password": "...", "connection": {"auth": "credssp"}}
  },
  "gateways": {
    "dmz": {"address": "192.0.2.10", "port": 2222, "gateway": null, "label": "DMZ gateway"}
  },
  "inventory": {
    "hosts":  {"app01": {"address": "10.1.2.3", "credential": "ops", "gateway": "dmz", "vars": {}}},
    "groups": {"web": {"hosts": ["app01"], "children": [], "vars": {}, "priority": 10,
                       "credential": "deploy", "gateway": "dmz"}},
    "vars": {},
    "gateway": null
  }
}
```

- **Credentials and gateways** can be set on hosts and groups. They resolve like Ansible variables: groups sorted by depth, then `priority`, then name, with later ones winning, and the host's own setting wins over all groups. A host that gets no gateway that way gets the inventory's (`inventory.gateway`). Gateway groups never reach the worker: the API puts in the member it picked for the job.
- **`delegate_hosts`:** Ansible host patterns (names, groups, wildcards, `~regex`, `!`, `&`) for hosts the play delegates to that its plays don't match; the limit doesn't apply to them. With strict scope, delegated tasks to other hosts fail with "not in this job's scope".
- **`options`:** ansible-playbook's `--tags`, `--skip-tags`, `--check`, `--diff`, `-v` (`verbosity` 0 to 5), `--forks` (0: none given), `--start-at-task`, `--force-handlers` and `--become`, as the template sets them or the launch chose; empty, false or 0 gives none. They go into ansible-runner's `env/cmdline` after the `--vault-id`s, quoted as a shell would, so a task name stays one argument. Diff mode shows files' contents in the output, masked like the rest of it.
- **`secret_vars`:** secret survey answers. They go into the EE's extra variables with `extra_vars` and are masked in the output like credentials' secrets.
- **`vaults`:** `[{id, password}]`, Ansible Vault passwords with their vault IDs (`default` without one), each ID once. They and what the project's vaulted content decrypts to are masked. An inventory sync's spec has them too: one `--vault-id` each for `ansible-inventory`, and the values of whole encrypted vars files are encrypted again before the inventory goes to the API (`vault.seal`).
- **`mask_patterns`:** the settings page's own masking patterns, besides the built-in detectors.
- **Connection variables are reserved.** Host, group and extra vars can't set `ansible_host`, `ansible_user`, `ansible_ssh_common_args`, passwords and similar. The full list is `RESERVED_VARS` in `spec.py`. `ansible_connection: local` is allowed everywhere: such a host runs in the EE, which holds no credentials.
- **Connection settings** ([`connection.py`](src/glodrik_worker/connection.py)): a machine credential's `platform` (`unix`, `windows`) and `connection` (`connection` `ssh`, `psrp` or `winrm`, `port`, `protocol`, `auth`, `cert_validation`, `message_encryption`, `shell_type`, `domain_controllers`), and in inventory, group and host variables Ansible's own for them (`VARIABLES`, such as `ansible_connection`, `ansible_psrp_auth`, `ansible_winrm_transport`). The credential's come first, then the variables in Ansible's order, so the most specific wins. Windows without settings is `psrp` over HTTPS with Negotiate. With a gateway, its certificate also allows the domain controllers' port 88. They go to the broker; the EE's inventory points WinRM hosts at the broker's relay instead. A setting that can't be used, such as a template, fails only that host.
- **Host keys aren't checked,** as in AAP. The spec carries none.
- **Gateways can chain** through their own `gateway`.
- **Version:** the heartbeat's answer has the API's `version`. The API gives work (jobs, syncs, inspections) only to
  workers of its own version, since the job spec may change with any release; a worker of another logs a warning
  once and shows **other version** in **Topology → Workers** until it's updated.
- **Gateway checks:** a worker taking playbooks checks the gateways the API's heartbeat answer names (`gateways`: those connected to directly) with every heartbeat, and sends the results with the next one (`gateway_checks`: id, ok, error, seconds); the topology's gateway states and dispatch come from them.

## EE requirements

`ansible-runner` and `ssh`, which every AAP EE has. `sshpass` and `setsid` are no longer needed in the EE. The EE's user is UID 1000 in AAP EEs; set `GLODRIK_EE_UID` if an EE differs.

### Several workers

Every worker registers with the API and sends a heartbeat every 15 s; the API assigns it jobs on `<prefix>:worker:<name>` and refuses to let it start others. A worker taking only playbooks copies every project at start, reports each copy (`copying`, `ok`, `failed`); a copy failing all attempts takes it down in the API. It copies everything again when an admin requests a resync, and every few minutes while down if self-healing is on. 

A worker without a job's commit downloads it from the API: with several workers in the main zone, the one that synced a project sends its commit there right after the sync (`archives.py`). So workers taking all jobs (`GLODRIK_WORKER_JOBS=all`) need no way to each other. To copy the clones between the workers instead, one worker takes syncs (`GLODRIK_WORKER_JOBS=syncs` or `all`) and sets `GLODRIK_PROJECT_SOURCE`; the others take only playbooks (`GLODRIK_WORKER_JOBS=playbooks`) and copy its clones with `rsync -a --delete` (rsync on both machines): right after each sync (they follow `<prefix>:synced`), and at job start if the job's commit is missing (three attempts, `GLODRIK_PROJECT_PULL_TIMEOUT` each; the job waits). Over SSH, give the copying workers a key and restrict it on the sync worker to reading the clones:

```
command="rrsync -ro /home/glodrik/.local/share/glodrik/projects",restrict ssh-ed25519 AAAA... glodrik-copy
```

rrsync comes with rsync (`/usr/bin/rrsync` on Debian; on Fedora and RHEL `python3 /usr/share/doc/rsync/support/rrsync`). The source is then `ssh://glodrik@infra01/`. Host keys aren't checked.
