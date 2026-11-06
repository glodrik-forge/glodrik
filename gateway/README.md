# sindri-gateway

An sshd container that Sindri runs in each network zone. Connection brokers reach the hosts in a zone through it. It only forwards TCP: it runs no commands, holds no target credentials, and forwards only to the destinations a job's certificate allows.

See Credentials and gateways (docs: design/credentials-and-jump-hosts.md) for the design.

## How access works

- **Login:** only as `sindri`, only with an SSH certificate signed by Sindri's user CA. Plain keys, passwords, expired certificates and other CAs are refused.
- **Allowed destinations:** the certificate's key ID lists them: `sindri-job=<job id>;open=<addr>:<port>,...`. `sindri-gateway-principals` turns the list into `permitopen` rules for that login. Any other destination is refused with "administratively prohibited".
- **No shell,** no pty, no agent or X11 forwarding, no remote forwards.

The gateway keeps no per-job state. Each job gets a new key and a short-lived certificate.

## Running

Rootless, as an unprivileged user, like everything in Sindri. sshd runs as UID 65532 (`sindri`), Hummingbird's container user, and can only log in itself, which is the only login there is. For example as a quadlet in `~/.config/containers/systemd/sindri-gateway.container`, with lingering enabled for the user:

```
[Container]
Image=localhost/sindri-gateway:latest
ContainerName=sindri-gateway
Network=host
UserNS=keep-id:uid=65532,gid=65532
Volume=%h/.config/sindri-gateway:/etc/sindri-gateway:Z

[Service]
Restart=always

[Install]
WantedBy=default.target
```

`~/.config/sindri-gateway` must contain `user_ca.pub`, the public key of Sindri's user CA. The entrypoint creates `ssh_host_ed25519_key` there on first start unless one is provided. The gateway listens on port 2222.

- **`UserNS=keep-id`** maps the host user to 65532, so the mounted host key belongs to sshd's user.
- **`Network=host`,** or another network that reaches the zone's hosts. Port 2222 needs no privileges.
- **Not rootful:** under rootful podman, this OpenSSH build denies every login unless the container has `CAP_AUDIT_WRITE`. Rootful isn't supported anyway.
- **Firewall:** only Sindri controllers should reach port 2222. Per-source penalties are off (`PerSourcePenalties no`), because every broker connects from the controller's address and a few failed jobs would otherwise lock out all of them. With certificate-only logins there's nothing to guess.

`lab/lab.py gateway` in `sindri-deploy` builds the image and deploys it to the lab.

## Image

Based on `quay.io/hummingbird/core-runtime:latest-builder`, with `openssh-server` installed. Hummingbird has no OpenSSH image. A slimmer image built from the non-builder variant is possible later.
