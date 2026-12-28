# Glodrik on Kubernetes and OpenShift

This Helm chart installs Glodrik into two namespaces:

- **Glodrik's namespace** (the release's): the proxy, the frontends, the APIs, PostgreSQL and Valkey.
- **The jobs' namespace** (`<release namespace>-jobs`, or `jobsNamespace`): the workers, and the pods they start for
  each job, sync and inspection. The workers' service account may handle pods there and nothing else, so a job
  can't reach Glodrik's own pods through the Kubernetes API.

Users reach Glodrik through a Route (OpenShift) or an Ingress, which ends TLS, then the proxy. Network policies let
each part reach only the parts it needs.

## Install

Create both namespaces, then install the release's chart (Helm 3.8 or later):

```sh
kubectl create namespace glodrik
kubectl create namespace glodrik-jobs
helm install glodrik oci://ghcr.io/glodrik-forge/charts/glodrik -n glodrik --set url=https://glodrik.example.com
```

That's the newest release; `--version` picks another. Pre-releases have SemVer versions, such as `0.3.0-rc.1` for
Glodrik 0.3.0rc1, and `--devel` takes the newest of them.

Without internet access, take the chart's package (`glodrik-<version>.tgz`) and the list of its images
(`glodrik-helm-images-<version>.txt`) from the GitHub release. Mirror the images, install from the package
(`helm install glodrik ./glodrik-<version>.tgz …`) and set `images.registry`, `images.postgresql` and `images.valkey`
to your registry.

On OpenShift, `oc new-project glodrik` and `oc new-project glodrik-jobs` create them. The chart detects OpenShift and
lets it choose the pods' users (`restricted-v2`); elsewhere they run as user 65532 (`uid`).

The notes at the end show how to get the first admin's generated password, unless you set `admin.password`.

## Settings

| Value | Meaning |
|---|---|
| `url` | Glodrik's address for users. The Route or Ingress serves its host |
| `jobsNamespace` | The jobs' namespace, default `<release namespace>-jobs`. It must exist |
| `images.registry`, `images.tag` | Glodrik's images, default `ghcr.io/glodrik-forge` and the chart's version |
| `images.postgresql`, `images.valkey` | The database's and queue's images |
| `api.replicas`, `frontend.replicas`, `proxy.replicas`, `worker.replicas` | How many of each run |
| `proxy.trustedProxies` | Addresses (CIDR) of the routers or load balancers in front: their `X-Forwarded-For` names the user's address for the audit log. Without them, the log shows the router's address |
| `worker.jobs` | Which queues the workers take jobs from: `all`, `syncs` or `playbooks` |
| `worker.projects.size`, `.storageClass` | Each worker's volume (ReadWriteOnce) for the project clones, which the jobs' pods mount on the worker's node |
| `worker.trustedCA` | PEM: the certificate behind `url` or its CA, if it's not publicly trusted, for syncs and test runs that install from the Library |
| `library.size`, `.accessMode`, `.storageClass` | The Library's collections. With more than one API, `ReadWriteMany` |
| `library.s3.bucket`, `.endpoint`, `.region`, `.prefix` | The Library's collections in an S3-compatible bucket instead of a volume (no `ReadWriteMany` needed); without an endpoint, AWS S3 |
| `library.s3.existingSecret`, `.ca` | A Secret with `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`, such as an ObjectBucketClaim's (without one, the pod's own identity), and the endpoint's CA (PEM) if it's not publicly trusted |
| `postgresql.enabled`, `.existingSecret` | Glodrik's own PostgreSQL (one instance), or an external one: `enabled: false` and a Secret with the key `database-url` (`postgresql+psycopg://user:password@host:5432/glodrik?sslmode=verify-full`) |
| `postgresql.ca` | The external PostgreSQL's CA (PEM), for `sslmode=verify-full` in its URL |
| `valkey.enabled`, `.existingSecret` | Glodrik's own Valkey, or an external one: a Secret with the key `valkey-url` (`rediss://...`, or `valkeys+sentinel://...` with Sentinel), in both namespaces |
| `admin.username`, `admin.password` | The first admin, created once at installation |
| `expose.type` | `route` (default on OpenShift), `ingress` (default elsewhere) or `none` |
| `expose.ingress.className`, `.annotations`, `.tlsSecret` | The Ingress. Its controller must keep connections open for 10 minutes (the jobs' live output) |
| `expose.route.annotations` | The Route; by default with a timeout of 10 minutes |
| `hostRequests.enabled`, `.url`, `.tlsSecret` | Host requests: hosts of the inventories ask for runs of templates on a port of their own (the proxy's 8443), at `url`, with the certificate and key in the Secret `tlsSecret`. The proxy ends TLS itself, for the hosts' client certificates |
| `hostRequests.expose`, `.sourceRanges` | How hosts reach that port: `route` (default on OpenShift: a passthrough Route for `url`'s host), `loadbalancer` (default elsewhere: the Service `glodrik-host-requests` as a LoadBalancer, which keeps the hosts' addresses, limited to `sourceRanges`) or `none` (your own, to that Service's port `https`). Through a Route, the hosts' addresses are the router's: let templates use the address the host reports |
| `networkPolicies` | The network policies, default on |

For high availability, run more than one of each and use an external PostgreSQL with failover (such as
CloudNativePG); the chart's own is a single instance. So is the chart's own Valkey, which Kubernetes starts again if
it fails; for failover, an external Valkey with Sentinel.

## What it creates once

At installation, the chart generates the passwords of PostgreSQL and Valkey, the workers' token, the key that
encrypts the credentials and the SSH CA that signs the gateways' certificates. They are in the Secret `glodrik`.
Upgrades keep them. The Secret and the Library's volume (without a bucket) also stay when the release is removed:
keep a copy of the Secret with your backups, since the database's credentials can't be read without it.

## Gateways

Gateways run outside the cluster and trust Glodrik's SSH CA. Its public key, for their `user_ca.pub`:

```sh
kubectl -n glodrik exec deploy/glodrik-api -- python3.15 -m glodrik_api ca-public-key
```

## Upgrades

`helm upgrade` with the new release's chart (`--version`). Each API pod brings the database up to date before it
starts; the first one migrates, the others wait for it. Workers get jobs only from an API of their own version: while
the old ones finish their running jobs, new jobs wait for an updated worker.

## Maintenance page

The proxy shows the maintenance page while the ConfigMap `glodrik-maintenance` has the key `maintenance`:

```sh
kubectl -n glodrik create configmap glodrik-maintenance --from-literal=maintenance=on
kubectl -n glodrik delete configmap glodrik-maintenance
```

It takes up to a minute to show or go away.
