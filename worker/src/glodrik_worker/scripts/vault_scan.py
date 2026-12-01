# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Glodrik's vault scan, run in the job's EE with Ansible's Python before the playbook (docs: design/vault.md).

stdin: {"ids": [[vault id, password file]], "files": [paths relative to the project, the working directory]}.
stdout: {"values": [what the vaulted content decrypts to], "failed": blobs no password opened}.

It decrypts with Ansible's own vault code, so every format Ansible reads is read the same. Besides the job's
vault passwords, it uses those the project's ansible.cfg names, as ansible-playbook would: what they decrypt
is masked too. A whole encrypted file that is YAML (or JSON) gives its values (not its keys: variable names),
anything else its whole text; an inline value (!vault, or JSON's __ansible_vault) gives itself. The worker
masks them in the job's output (mask.py), and leaves out values too short to mask without hiding other text.
"""

import json
import re
import sys

import yaml
from ansible import constants as C
from ansible.parsing.vault import VaultLib, VaultSecret

# An encrypted value: its header, then lines of hex (indented in YAML; JSON escapes the newlines).
BLOB = re.compile(r"\$ANSIBLE_VAULT;[^\s;]+;[^\s;]+(?:;[^\s]+)?(?:[ \t]*\n[ \t]*[0-9a-fA-F]+)+")


def vault_secrets(ids):
    out = []
    for label, path in ids:
        with open(path, "rb") as f:
            out.append((label, VaultSecret(f.read().strip())))
    try:  # the project's own, from its ansible.cfg (the working directory)
        files = [C.DEFAULT_VAULT_PASSWORD_FILE] if C.DEFAULT_VAULT_PASSWORD_FILE else []
        if C.DEFAULT_VAULT_IDENTITY_LIST or files:
            from ansible.cli import CLI
            from ansible.parsing.dataloader import DataLoader
            out += CLI.setup_vault_secrets(DataLoader(), list(C.DEFAULT_VAULT_IDENTITY_LIST), files,
                                           auto_prompt=False)
    except Exception as e:  # noqa: BLE001 - a missing password file of the project: Ansible's error, later
        print(f"the project's own vault passwords: {e}", file=sys.stderr)
    return out


class _Loader(yaml.SafeLoader):
    """YAML with Ansible's tags (!unsafe, !vault) read as plain values."""


_Loader.add_multi_constructor("!", lambda loader, suffix, node: (
    loader.construct_scalar(node) if isinstance(node, yaml.ScalarNode) else None))


def leaves(text):
    try:
        data = yaml.load(text, Loader=_Loader)
    except yaml.YAMLError:
        return [text]
    if not isinstance(data, (dict, list)):
        return [text]
    out, stack = [], [data]
    while stack:
        v = stack.pop()
        if isinstance(v, dict):
            stack += v.values()
        elif isinstance(v, list):
            stack += v
        elif isinstance(v, str):
            out.append(v)
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            out.append(str(v))
    return out


def main():
    req = json.load(sys.stdin)
    vault = VaultLib(vault_secrets(req["ids"]))
    values, tried, failed = set(), set(), 0

    def decrypt(blob):
        nonlocal failed
        try:
            return vault.decrypt(blob.encode()).decode("utf-8", "replace")
        except Exception:  # noqa: BLE001 - no password opens it: Ansible can't either
            failed += 1
            return None

    for name in req["files"]:
        try:
            with open(name, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        if text.lstrip().startswith("$ANSIBLE_VAULT;"):
            text = decrypt(text.strip())
            if text is None:
                continue
            values.update(leaves(text))
        for source in (text, text.replace("\\n", "\n")):
            for m in BLOB.finditer(source):
                blob = "\n".join(line.strip() for line in m.group(0).splitlines())
                if blob in tried:
                    continue
                tried.add(blob)
                plain = decrypt(blob)
                if plain is not None:
                    values.add(plain)
    print(json.dumps({"values": sorted({v.strip() for v in values} - {""}), "failed": failed}))


main()
