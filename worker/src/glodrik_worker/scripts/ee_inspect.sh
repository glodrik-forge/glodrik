# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
# shellcheck shell=sh
# Glodrik's inspection of an execution environment (docs: design/execution-environments.md), run as `sh -c` in
# the image without network: one line of JSON with the versions, collections and tools the image has.
ap=$(command -v ansible-playbook 2>/dev/null)
if [ -z "$ap" ]; then
  printf '{"error": "ansible-playbook is not in the image"}\n'
  exit 0
fi
py=$(sed -n '1s/^#!//p' "$ap")
case "$py" in
  */env\ *) py=${py#*env } ;;
esac
exec $py - <<'PY'
import json
import platform
import shutil
import subprocess

out = {"python": platform.python_version(), "ansible_core": None, "ansible_runner": None, "collections": [],
       "tools": {t: shutil.which(t) is not None for t in ("ansible-runner", "ssh", "setsid", "sshpass", "git")},
       "os": None}
try:
    import ansible.release
    out["ansible_core"] = ansible.release.__version__
except Exception:  # noqa: BLE001
    pass


def run(*cmd):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        return r.stdout if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


v = run("ansible-runner", "--version")
out["ansible_runner"] = v.strip().splitlines()[-1] if v and v.strip() else None
listed = run("ansible-galaxy", "collection", "list", "--format", "json")
seen = set()
try:
    for path, collections in json.loads(listed or "{}").items():
        for name, info in sorted(collections.items()):
            if name not in seen:  # the first path wins, as for Ansible
                seen.add(name)
                out["collections"].append({"name": name, "version": (info or {}).get("version"), "path": path})
except (ValueError, AttributeError):
    pass
out["collections"].sort(key=lambda c: c["name"])
try:
    with open("/etc/os-release") as f:
        for line in f:
            if line.startswith("PRETTY_NAME="):
                out["os"] = line.split("=", 1)[1].strip().strip('"')
except OSError:
    pass
print(json.dumps(out))
PY
