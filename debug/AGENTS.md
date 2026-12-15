# AGENTS.md: the troubleshooting image

Adds to the [repository's rules](../AGENTS.md). What it is for and how it's started are in [`README.md`](README.md).

## Rules

- An image (`Containerfile`) and its entrypoint in `rootfs/`. `glodrikctl debug`
  (`install/ansible/roles/glodrik_runtime/files/usr/bin/glodrikctl`) starts it with the target's namespaces and
  capabilities; keep both and the README in step.
- Hummingbird's packages first. Only what Hummingbird doesn't have comes from Fedora Rawhide, with Hummingbird first
  for the dependencies (`rawhide.priority`); Rawhide's repository definitions are removed again.
- Tools for looking at a running container, not for building or changing one: every package makes each pull bigger.

## Checks

```sh
podman build -t localhost/glodrik-debug:test debug    # from the repository's root
shellcheck debug/rootfs/usr/local/libexec/glodrik-debug
```

hadolint checks the Containerfile in CI.
