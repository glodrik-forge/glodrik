# AGENTS.md: the gateway

Adds to the [repository's rules](../AGENTS.md). How access works and how to run it are in [`README.md`](README.md).

## Rules

- The gateway is an SSH server in another network zone: an image (`Containerfile`), `sshd_config` and two shell
  scripts in `rootfs/`. It keeps no state per job.
- **Its security rules are the point of it.** Logins only as `glodrik` with a certificate from Glodrik's user CA; TCP
  forwarding only to what the certificate's key ID lists (`glodrik-gateway-principals`); no shell, pty, agent, X11 or
  remote forwarding. A change never loosens one of them without the user asking for it.
- The certificate's key ID format (`glodrik-job=<id>;open=<addr>:<port>,...`) is shared with the API
  (`api/src/glodrik_api/certs.py`) and the worker (`worker/src/glodrik_worker/issuer.py`). Change all sides together.
- Its Quadlet and setup steps are in `install/ansible/`; keep them in step.

## Checks

```sh
podman build -t localhost/glodrik-gateway:test gateway    # from the repository's root
shellcheck gateway/rootfs/usr/local/libexec/*
```

hadolint checks the Containerfile in CI. Jobs through a gateway are tested on lab machines, outside this repository.
