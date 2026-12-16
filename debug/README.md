# :mag: Glodrik troubleshooting image

Glodrik's images are minimal: no shell, `ps` or network tools. `glodrikctl debug` starts this image beside one of
Glodrik's or a gateway's containers, in its process and network namespaces, as described in the
[install guide](../install/ansible/README.md#gear-manage-the-services). Run it as root or as the user `glodrik`:

```sh
glodrikctl debug glodrik-api            # a shell
glodrikctl debug glodrik-api ss -tlnp   # one command
```

- **Processes:** `ps`, `top`, `strace`, `lsof`, `kill` see the container's processes. Its first process is PID 1.
- **Network:** `ss`, `ip`, `dig`, `curl`, `ping`, `nc`, `traceroute` and `tcpdump` use the container's network.
- **Files:** the container's files are in `/proc/1/root`, where the shell starts.
- **Services:** `psql` and `valkey-cli` reach Glodrik's database and job queue from the API's or the worker's network.

The container gets `SYS_PTRACE` and `NET_RAW` and no SELinux separation, and runs as root in the service account's
user namespace, so it may read the files of a container with a user mapping (`keep-id`). It shares no IPC namespace:
Docker doesn't share it by default. It is removed when the shell ends.

## :package: Container image

Based on `quay.io/hummingbird/core-runtime:latest-builder`, with Hummingbird's packages and, for what Hummingbird
doesn't have (`strace`, `lsof`, `tcpdump`, `iputils`, `nmap-ncat`, `traceroute`), Fedora Rawhide's, which Hummingbird
builds on. The entrypoint `glodrik-debug` changes to `/proc/1/root` and starts the shell or the given command.
