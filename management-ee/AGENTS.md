# AGENTS.md: the management EE

Adds to the [repository's rules](../AGENTS.md). What's in the image and why it's built this way is in
[`README.md`](README.md).

## Rules

- The image the worker runs its own work in: project syncs, extracting commits, cleanup, inventory syncs. It must
  keep working as an execution environment in Glodrik, AAP and AWX (entrypoint, `ansible-runner`, UID handling,
  `ANSIBLE_COLLECTIONS_PATH`, the label), as `README.md` describes.
- No package manager, compiler or shell tools beyond what's listed in `README.md`: few packages for scanners to
  report. Add a package only when a sync or plugin needs it, and add it to `README.md`'s table.
- Python packages are pinned in `requirements.txt` (with hashes), collections in `requirements.yml`.
- The worker's playbooks (`worker/src/glodrik_worker/playbooks/`) and scripts run in it: a removed tool may break
  them.

## Checks

```sh
podman build -t localhost/glodrik-management-ee:latest -f management-ee/Containerfile .    # from the repository's root
GLODRIK_MANAGEMENT_EE=localhost/glodrik-management-ee:latest ../worker/.venv/bin/pytest -q tests/   # in management-ee/
```

Changes that affect syncs also need `test_projects.py` and `test_sources.py` of the system tests
(`../tests/AGENTS.md`).
