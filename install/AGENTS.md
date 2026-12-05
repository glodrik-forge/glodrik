# AGENTS.md: installing

Adds to the [repository's rules](../AGENTS.md). The guide is [`podman/README.md`](podman/README.md).

## Rules

- `podman/` installs Glodrik on one machine with rootless podman and Quadlets: the guide, the Quadlet units, the
  nginx proxy and `setup.sh`. `setup.sh` is for trying Glodrik quickly, not a supported way to run it.
- The guide is for people installing Glodrik: steps they run, in order, with what each one needs. Keep it in step
  with the Quadlets, the images' settings (`api/README.md`, `worker/README.md`) and the gateway's setup.
- A new setting or service gets its place in the Quadlets and the guide in the same change.
- Commands in the guide are run as written: test them on a clean machine (or VM) before changing them.

## Checks

```sh
shellcheck install/podman/setup.sh
```

There are no automated tests of the installation; say which steps were tried and where.
