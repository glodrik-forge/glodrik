# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Glodrik's vault scan, run in the job's EE with Ansible's Python before the playbook (docs: design/vault.md).

stdin: {"ids": [[vault id, password file]], "files": [paths relative to the project, the working directory]},
and for an inventory sync "seal": the inventory ansible-inventory wrote.
stdout: {"values": [what the vaulted content decrypts to], "failed": blobs no password opened, "unopened":
{file: how many of them it holds}, "sealed": n}.

It decrypts with Ansible's own vault code, so every format Ansible reads is read the same. Besides the job's
vault passwords, it uses those the project's ansible.cfg names, as ansible-playbook would: what they decrypt
is masked too. A whole encrypted file that is YAML (or JSON) gives its values (not its keys: variable names),
anything else its whole text; an inline value (!vault, or JSON's __ansible_vault) gives itself. The worker
masks them in the job's output (mask.py), and leaves out values too short to mask without hiding other text.

Sealing: ansible-inventory writes a whole encrypted vars file's values in plain text. Each host's and group's
variable whose value is one of those (by name and value) is encrypted again, as an inline value with the vault ID
that opened the file, so Glodrik stores only ciphertext; playbook jobs decrypt it with their vault credentials.
Strings at any depth are encrypted, numbers and booleans stay (a vaulted value is always text). The salt comes from
the password and the value: the same value gives the same ciphertext at every sync, so a sync changes nothing that
didn't change, and two values never share a key stream.
"""

import hashlib
import hmac
import json
import re
import sys

import yaml
from ansible import constants as C
from ansible.parsing.vault import VaultLib, VaultSecret

# An encrypted value: its header, then lines of hex (indented in YAML; JSON escapes the newlines). A line is hex to
# its end (or a comment, or the end of a JSON string), so the next YAML key isn't taken for one ("db_user:").
BLOB = re.compile(
    r"\$ANSIBLE_VAULT;[^\s;]+;[^\s;]+(?:;[^\s]+)?"
    r"(?:[ \t]*\n[ \t]*[0-9a-fA-F]+(?=[ \t]*(?:\r?\n|$|#)|[\"'\\,}\]]))+"
)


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

            out += CLI.setup_vault_secrets(DataLoader(), list(C.DEFAULT_VAULT_IDENTITY_LIST), files, auto_prompt=False)
    except Exception as e:  # noqa: BLE001 - a missing password file of the project: Ansible's error, later
        print(f"the project's own vault passwords: {e}", file=sys.stderr)
    return out


class _Loader(yaml.SafeLoader):
    """YAML with Ansible's tags (!unsafe, !vault) read as plain values."""


_Loader.add_multi_constructor(
    "!", lambda loader, suffix, node: loader.construct_scalar(node) if isinstance(node, yaml.ScalarNode) else None
)


def leaves(text):
    try:
        data = yaml.load(text, Loader=_Loader)  # noqa: S506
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


def pairs(data, out, opened):
    """Every name and value at any depth of a decrypted file, with the vault ID and secret that opened it."""
    stack = [data]
    while stack:
        v = stack.pop()
        if isinstance(v, dict):
            for k, x in v.items():
                if isinstance(k, str):
                    out.setdefault(k, []).append((x, *opened))
                stack.append(x)
        elif isinstance(v, list):
            stack += v


def sealed(vault, v, vault_id, secret):
    if isinstance(v, str):
        salt = hmac.new(secret.bytes, b"glodrik-seal\0" + v.encode(), hashlib.sha256).hexdigest()
        return {"__ansible_vault": vault.encrypt(v, secret, vault_id=vault_id, salt=salt).decode()}
    if isinstance(v, dict):
        return {k: sealed(vault, x, vault_id, secret) for k, x in v.items()}
    if isinstance(v, list):
        return [sealed(vault, x, vault_id, secret) for x in v]
    return v


def seal(path, found, vault):
    """Encrypts the inventory's variables that came from whole encrypted files again (see above)."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    count = 0

    def fix(variables):
        nonlocal count
        if not isinstance(variables, dict):
            return
        for k, v in variables.items():
            for value, vault_id, secret in found.get(k, ()):
                if value == v and (new := sealed(vault, v, vault_id, secret)) != v:
                    variables[k] = new
                    count += 1
                    break

    for host in ((data.get("_meta") or {}).get("hostvars") or {}).values():
        fix(host)
    for name, group in data.items():
        if name != "_meta" and isinstance(group, dict):
            fix(group.get("vars"))
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)
    return count


def main():
    req = json.load(sys.stdin)
    vault = VaultLib(vault_secrets(req["ids"]))
    values, tried, unopened, found = set(), set(), {}, {}

    def decrypt(blob, name):
        """The plaintext, the vault ID and the secret that opened it; None if none did."""
        try:
            plain, vault_id, secret = vault.decrypt_and_get_vault_id(blob.encode())
            return plain.decode("utf-8", "replace"), vault_id, secret
        except Exception:  # noqa: BLE001 - no password opens it: Ansible can't either
            unopened[name] = unopened.get(name, 0) + 1
            return None

    for name in req["files"]:
        try:
            with open(name, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        if text.lstrip().startswith("$ANSIBLE_VAULT;"):
            opened = decrypt(text.strip(), name)
            if opened is None:
                continue
            text = opened[0]
            values.update(leaves(text))
            try:
                pairs(yaml.load(text, Loader=_Loader), found, opened[1:])  # noqa: S506
            except yaml.YAMLError:
                pass
        for source in (text, text.replace("\\n", "\n")):
            for m in BLOB.finditer(source):
                blob = "\n".join(line.strip() for line in m.group(0).splitlines())
                if blob in tried:
                    continue
                tried.add(blob)
                opened = decrypt(blob, name)
                if opened is not None:
                    values.add(opened[0])
    sealed_count = seal(req["seal"], found, vault) if req.get("seal") else 0
    print(
        json.dumps(
            {
                "values": sorted({v.strip() for v in values} - {""}),
                "failed": sum(unopened.values()),
                "unopened": unopened,
                "sealed": sealed_count,
            }
        )
    )


main()
