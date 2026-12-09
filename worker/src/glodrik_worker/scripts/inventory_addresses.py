# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Glodrik's inventory sync, after ansible-inventory (docs: design/inventory-sources.md, "Applying a sync"), run
in the source's EE with Ansible's Python.

ansible-inventory writes variables as they're written, untemplated: an address such as
ansible_host: "{{ qemu_vm_ip }}" isn't one yet. This renders the addresses and ports that are templates as
ansible-playbook would before a play's first task: with the host's own variables (the inventory's, group_vars and
host_vars; no facts), and writes them into the inventory ansible-inventory wrote. The source is loaded again for
that, only when there's such an address; everything else stays as ansible-inventory wrote it.

stdin: {"inventory": the inventory ansible-inventory wrote, "source": the source's path (relative to the project,
the working directory), "ids": ["vault id@password file"]}.
stdout (last line): {"resolved": how many values, "unresolved": {host: why}}.
"""

import json
import sys

# As the backend reads them (glodrik_api/inventories.py): the first address and port variable a host has.
VARS = ("ansible_host", "ansible_ssh_host", "ansible_port", "ansible_ssh_port")


def templated(value):
    return isinstance(value, str) and ("{{" in value or "{%" in value)


def render(request, hostvars, todo):
    """{host: {variable: value}} and {host: why} for the variables in todo ({host: [variable]})."""
    from ansible.cli import CLI
    from ansible.inventory.manager import InventoryManager
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar
    from ansible.vars.manager import VariableManager

    try:  # as ansible-playbook does first: plugins from the configured collection paths
        from ansible.plugins.loader import init_plugin_loader

        init_plugin_loader()
    except ImportError:  # before ansible-core 2.15: loaded on demand
        pass

    loader = DataLoader()
    CLI.setup_vault_secrets(loader, request.get("ids") or [], auto_prompt=False)
    inventory = InventoryManager(loader=loader, sources=[request["source"]])
    vm = VariableManager(loader=loader, inventory=inventory)
    resolved, unresolved = {}, {}
    for name, names in todo.items():
        host = inventory.get_host(name)
        if host is None:
            unresolved[name] = "the host wasn't there when the source was read again"
            continue
        variables = vm.get_vars(host=host)
        templar = Templar(loader=loader, variables=variables)
        for var in names:
            try:
                # The loaded value: ansible-core 2.19 and later render only what it loaded itself, not plain strings.
                value = templar.template(variables.get(var, hostvars[name][var]))
            except Exception as e:  # Ansible's errors for undefined variables, filters, lookups
                unresolved[name] = f"{var}: {str(e).splitlines()[0] if str(e) else type(e).__name__}"
                continue
            if isinstance(value, bool) or not isinstance(value, (str, int)) or templated(value):
                unresolved[name] = f"{var}: {value!r} isn't an address or port"
                continue
            resolved.setdefault(name, {})[var] = value
    return resolved, unresolved


def main():
    request = json.load(sys.stdin)
    with open(request["inventory"]) as f:
        data = json.load(f)
    hostvars = (data.get("_meta") or {}).get("hostvars") or {}
    todo = {name: [var for var in VARS if templated(v.get(var))] for name, v in hostvars.items() if isinstance(v, dict)}
    todo = {name: names for name, names in todo.items() if names}
    if not todo:
        return {"resolved": 0, "unresolved": {}}
    try:
        resolved, unresolved = render(request, hostvars, todo)
    except Exception as e:  # the source read again failed: the addresses stay out, as without this
        why = f"the source couldn't be read again: {str(e).splitlines()[0] if str(e) else type(e).__name__}"
        resolved, unresolved = {}, {name: why for name in todo}
    for name, values in resolved.items():
        hostvars[name].update(values)
    if resolved:
        with open(request["inventory"], "w") as f:
            json.dump(data, f)
    return {"resolved": sum(len(v) for v in resolved.values()), "unresolved": unresolved}


if __name__ == "__main__":
    print(json.dumps(main()))
