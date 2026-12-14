# :bridge_at_night: Glodrik gateway

The gateway is an SSH server that connection brokers use to reach hosts in another network zone. It forwards
TCP only to destinations authorized by the job's certificate. Target credentials stay with the broker.

## :lock: How access works

- **Login:** only as `glodrik`, only with an SSH certificate signed by Glodrik's user CA. Plain keys, passwords, expired certificates and other CAs are refused.
- **Allowed destinations:** the certificate's key ID lists them: `glodrik-job=<job id>;open=<addr>:<port>,...`. `glodrik-gateway-principals` turns the list into `permitopen` rules for that login. Any other destination is refused with "administratively prohibited".
- **No shell,** no pty, no agent or X11 forwarding, no remote forwards.

The gateway keeps no per-job state. Each job gets a new key and a short-lived certificate.

## :wrench: Run a gateway

The gateway runs in rootless Podman. Its SSH server uses UID 65532 (`glodrik`), the only account it accepts.
Follow the [gateway setup guide](../install/ansible/README.md#gateways) for the Quadlet and installation steps.

`~/.config/glodrik-gateway` must contain `user_ca.pub`, the public key of Glodrik's user CA. The entrypoint creates `ssh_host_ed25519_key` there on first start unless one is provided. The gateway listens on port 2222.

- **`UserNS=keep-id`** maps the host user to 65532, so the mounted host key belongs to sshd's user.
- **`Network=host`,** or another network that reaches the zone's hosts. Port 2222 needs no privileges.
- **Not rootful:** under rootful podman, this OpenSSH build denies every login unless the container has `CAP_AUDIT_WRITE`. Rootful isn't supported anyway.
- **Firewall:** only Glodrik controllers should reach port 2222. Per-source penalties are off (`PerSourcePenalties no`), because every broker connects from the controller's address and a few failed jobs would otherwise lock out all of them. With certificate-only logins there's nothing to guess.

## :package: Container image

Based on `quay.io/hummingbird/core-runtime:latest-builder`, with `openssh-server` installed.
