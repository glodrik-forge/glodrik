# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Glodrik's variable preview, run in a template's EE with Ansible's Python, without network and without running
a task (docs: design/variables-and-inventory.md, "Variable view").

stdin: {"root": the EE directory, "playbook": relative to the project (the working directory), "host": a host of
the inventory, "limit": the template's limit or null, "ids": [[vault id, password file]]}.
stdout (last line): {"ansible": version, "plays": [{"name", "hosts", "applies", "vars": {name: {"value", "from",
"replaced": [{"value", "from"}], "templated"}}, "error"}], "error": null or why nothing could be worked out}.
"from": {"layer": a label, "path": relative to the project or null, "line": n or null}.

Ansible works it out: each play's variables for the host are VariableManager.get_vars, what ansible-playbook
gives the play's tasks before the first one runs (no facts: none are gathered). The values a variable replaced
come from loading each layer on its own through Ansible's API, lowest first in Ansible's precedence; the layer
whose value equals the result is the winner's. Values are never shown decrypted: inline !vault values stay
ciphertext, values of whole encrypted files are replaced. Templated values aren't rendered (a lookup could run).
"""

import json
import os
import sys

request = json.load(sys.stdin)
ROOT = request["root"]
PROJECT = os.path.join(ROOT, "project")
# The job's environment (the content paths of the project's requirements, roles and collections), as the
# playbook gets it from ansible-runner; then Ansible reads its configuration (with the project's ansible.cfg).
try:
    with open(os.path.join(ROOT, "env", "envvars")) as f:
        os.environ.update({k: str(v) for k, v in json.load(f).items()})
except OSError:
    pass

from argparse import Namespace  # noqa: E402

from ansible import constants as C  # noqa: E402
from ansible import context  # noqa: E402
from ansible import release  # noqa: E402

# Glodrik's own connection settings in the EE's inventory: not the project's, shown as references by the API.
GLODRIK_VARS = {"ansible_ssh_common_args", "ansible_ssh_executable", "ansible_ssh_extra_args"}
# Variables Ansible sets itself for every play (magic variables), left out.
MAGIC = {
    "hostvars",
    "vars",
    "environment",
    "omit",
    "playbook_dir",
    "play_hosts",
    "groups",
    "group_names",
    "inventory_hostname",
    "inventory_hostname_short",
    "inventory_dir",
    "inventory_file",
    "ansible_play_hosts",
    "ansible_play_hosts_all",
    "ansible_play_batch",
    "ansible_play_role_names",
    "ansible_role_names",
    "role_names",
    "ansible_play_name",
    "ansible_version",
    "ansible_check_mode",
    "ansible_diff_mode",
    "ansible_forks",
    "ansible_inventory_sources",
    "ansible_skip_tags",
    "ansible_run_tags",
    "ansible_verbosity",
    "ansible_config_file",
    "ansible_playbook_python",
    "ansible_search_path",
    "ansible_collection_name",
    "ansible_dependent_role_names",
    "ansible_parent_role_names",
    "ansible_parent_role_paths",
    "ansible_role_name",
    "ansible_loop_var",
    "ansible_index_var",
    "ansible_facts",
    "ansible_local",
    "ansible_config_version",
    "ansible_limit",
}
MAX_TEXT = 64 * 1024

context._init_global_context(
    Namespace(
        extra_vars=[f"@{os.path.join(ROOT, 'env', 'extravars')}"],
        tags=["all"],
        skip_tags=[],
        check=False,
        diff=False,
        forks=5,
        inventory=[os.path.join(ROOT, "inventory", "hosts.json")],
        subset=request.get("limit"),
        verbosity=0,
        become=False,
        flush_cache=False,
        start_at_task=None,
        listhosts=False,
        listtasks=False,
        listtags=False,
        syntax=False,
    )
)

# As ansible-playbook does first: the plugin loader with the configured collection paths (resolves FQCN modules).
try:
    from ansible.plugins.loader import init_plugin_loader  # noqa: E402

    init_plugin_loader()
except ImportError:  # before ansible-core 2.15: loaded on demand
    pass

from ansible.cli import CLI  # noqa: E402
from ansible.inventory.manager import InventoryManager  # noqa: E402
from ansible.parsing.dataloader import DataLoader  # noqa: E402
from ansible.playbook import Playbook  # noqa: E402
from ansible.template import Templar  # noqa: E402
from ansible.vars.manager import VariableManager  # noqa: E402
from ansible.vars.plugins import get_vars_from_path  # noqa: E402

# ansible-core 2.19 and later tag loaded values with their origin and keep inline vault values as EncryptedString;
# before, YAML values carry ansible_pos (file, line, column) and inline vault values are AnsibleVaultEncryptedUnicode.
try:
    from ansible._internal._datatag._tags import Origin
except ImportError:
    Origin = None
try:
    from ansible.parsing.vault import EncryptedString
except ImportError:
    EncryptedString = None
try:
    from ansible.parsing.yaml.objects import AnsibleVaultEncryptedUnicode
except ImportError:
    AnsibleVaultEncryptedUnicode = None


def origin_of(value):
    """(path, line) a value was loaded from, as the Ansible in the EE records it, or (None, None)."""
    if Origin is not None:
        o = Origin.get_tag(value)
        return (o.path, o.line_num) if o is not None and o.path else (None, None)
    pos = getattr(value, "ansible_pos", None)
    return (pos[0], pos[1]) if pos and pos[0] else (None, None)


def ciphertext(value):
    """An inline vault value's ciphertext, or None for anything else."""
    if EncryptedString is not None and isinstance(value, EncryptedString):
        return value._ciphertext
    if AnsibleVaultEncryptedUnicode is not None and isinstance(value, AnsibleVaultEncryptedUnicode):
        raw = value._ciphertext
        return raw.decode() if isinstance(raw, bytes) else str(raw)
    return None


_encrypted_files = {}


def encrypted_file(path):
    """A whole encrypted file (its values were decrypted to load it)."""
    if path not in _encrypted_files:
        try:
            with open(path, "rb") as f:
                _encrypted_files[path] = f.read(15) == b"$ANSIBLE_VAULT;"
        except OSError:
            _encrypted_files[path] = False
    return _encrypted_files[path]


def where(value):
    """The file and line a value was loaded from, relative to the project (None for the inventory Glodrik wrote
    and what has no file)."""
    path, line = origin_of(value)
    if not path:
        return None, None
    path = os.path.normpath(path)
    if path.startswith(PROJECT + os.sep):
        return os.path.relpath(path, PROJECT), line
    return None, None


def plain(value, state):
    """JSON for a value: inline vault values as their ciphertext ({"__ansible_vault"}, as Ansible writes them),
    a whole encrypted file's values replaced, long texts cut. state["templated"]: a string holds a template."""
    if (encrypted := ciphertext(value)) is not None:
        return {"__ansible_vault": encrypted}
    if isinstance(value, str):
        path, _line = origin_of(value)
        if path and encrypted_file(path):
            return {"__ansible_vault": "(an encrypted file)"}
        text = str(value)
        if "{{" in text or "{%" in text:
            state["templated"] = True
        return text if len(text) <= MAX_TEXT else text[:MAX_TEXT] + "…"
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, dict):
        return {str(k): plain(v, state) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [plain(v, state) for v in value]
    return str(value)


def relative(path):
    """A path in the project, relative to it; None outside it."""
    path = os.path.normpath(path) if path else None
    return os.path.relpath(path, PROJECT) if path and path.startswith(PROJECT + os.sep) else None


def first_origin(value, default=None):
    """The origin of a value, or of its first entry that has one (a mapping's keys carry none of their own);
    else the layer's file (booleans and null carry no origin)."""
    path, line = where(value)
    if path is None and isinstance(value, dict):
        for v in value.values():
            path, line = where(v)
            if path is not None:
                break
    return (path, line) if path is not None else (default, None)


def role_path(role):
    return getattr(role, "_role_path", None) or role.get_role_path()


def layers(vm, loader, play, host, templar):
    """Each layer of the play's variables for the host, lowest first in Ansible's precedence: (label, vars, its
    file relative to the project if it's one file)."""
    basedir = loader.get_basedir()
    out = []
    for role in play.roles:
        out.append(
            (
                f"role {role.get_name()}: defaults",
                role.get_default_vars(),
                relative(os.path.join(role_path(role), "defaults", "main.yml")),
            )
        )
    groups = sorted(host.get_groups(), key=lambda g: (g.depth, g.priority, g.name))
    for g in groups:
        out.append(("inventory: all" if g.name == "all" else f"inventory: group {g.name}", g.get_vars(), None))
    for g in groups:
        out.append((f"playbook group_vars/{g.name}", get_vars_from_path(loader, basedir, [g], "task"), None))
    out.append((f"inventory: host {host.name}", host.get_vars(), None))
    out.append((f"playbook host_vars/{host.name}", get_vars_from_path(loader, basedir, [host], "task"), None))
    out.append(("play vars", play.get_vars(), None))
    for vars_file in play.get_vars_files():
        names = vars_file if isinstance(vars_file, list) else [vars_file]
        for name in names:  # a list: the first that exists, as Ansible does
            try:
                path = loader.path_dwim(templar.template(name))
                data = loader.load_from_file(path, unsafe=True)
            except Exception:  # noqa: BLE001 - missing or templated from run-time values
                continue
            if isinstance(data, dict):
                out.append((f"play vars_files: {templar.template(name)}", data, relative(path)))
                break
    for role in play.roles:
        out.append(
            (
                f"role {role.get_name()}: vars",
                role.get_vars(include_params=False, only_exports=True),
                relative(os.path.join(role_path(role), "vars", "main.yml")),
            )
        )
    out.append(("extra vars", vm.extra_vars, None))
    return out


def same(a, b):
    return json.dumps(plain(a, {}), sort_keys=True, default=str) == json.dumps(
        plain(b, {}), sort_keys=True, default=str
    )


def explain(final, stack):
    """A variable: the result, the layer it matches (the last with the same value), the values it replaced."""
    state = {"templated": False}
    value = plain(final, state)
    winner = None
    for i in range(len(stack) - 1, -1, -1):
        if same(stack[i][1], final):
            winner = i
            break

    def origin(label, v, default):
        path, line = first_origin(v, default)
        return {"layer": label, "path": path, "line": line}

    frm = origin(*stack[winner]) if winner is not None else {"layer": "Ansible", "path": None, "line": None}
    below = stack[:winner] if winner is not None else stack
    replaced = [{"value": plain(v, {}), "from": origin(label, v, default)} for label, v, default in reversed(below)]
    return {"value": value, "from": frm, "replaced": replaced, "templated": state["templated"]}


def main():
    out = {"ansible": release.__version__, "plays": [], "error": None}
    loader = DataLoader()
    ids = [f"{label}@{path}" for label, path in request.get("ids") or []]
    CLI.setup_vault_secrets(loader, ids, auto_prompt=False)
    inventory = InventoryManager(loader=loader, sources=[os.path.join(ROOT, "inventory", "hosts.json")])
    if request.get("limit"):
        inventory.subset(request["limit"])
    vm = VariableManager(loader=loader, inventory=inventory)
    host = inventory.get_host(request["host"])
    if host is None:
        out["error"] = f"{request['host']} isn't in the inventory"
        return out
    try:
        playbook = Playbook.load(os.path.join(PROJECT, request["playbook"]), variable_manager=vm, loader=loader)
    except Exception as e:  # noqa: BLE001 - Ansible's own message, as ansible-playbook would print it
        out["error"] = f"Ansible couldn't load the playbook: {e}"
        return out
    in_limit = {h.name for h in inventory.get_hosts("all")}
    for play in playbook.get_plays():
        entry = {"name": play.get_name(), "hosts": None, "applies": False, "vars": {}, "error": None}
        out["plays"].append(entry)
        try:
            templar = Templar(loader=loader, variables=vm.get_vars(play=play))
            pattern = templar.template(play.hosts)
            entry["hosts"] = pattern if isinstance(pattern, str) else ",".join(pattern)
            entry["applies"] = host.name in in_limit and any(h.name == host.name for h in inventory.get_hosts(pattern))
            if not entry["applies"]:
                continue
            final = vm.get_vars(play=play, host=host, include_hostvars=False)
            stack = layers(vm, loader, play, host, Templar(loader=loader, variables=final))
            for name in sorted(final):
                if name in MAGIC or name in GLODRIK_VARS or name.startswith("ansible_facts"):
                    continue
                entry["vars"][name] = explain(
                    final[name], [(label, v[name], path) for label, v, path in stack if name in v]
                )
        except Exception as e:  # noqa: BLE001 - this play only
            entry["error"] = str(e)
    return out


if __name__ == "__main__":
    try:
        result = main()
    except Exception as e:  # noqa: BLE001 - reported to Glodrik
        result = {"ansible": release.__version__, "plays": [], "error": f"{type(e).__name__}: {e}"}
    print(json.dumps(result, default=str))
