# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Mask secrets in job output before it leaves the worker.

The EE never holds SSH keys or SSH passwords, but it does hold become
passwords, and a playbook can print them (`debug: var=ansible_become_password`).
Every job event passes through a Masker before it reaches Valkey, the
database or a file, and so do error messages and the `run` command's stdout.

What is masked: each secret of the job's credentials, also in the forms it
commonly takes in output:

- as is, JSON-escaped and Python-repr-escaped (strings inside printed dicts)
- base64 (standard and URL-safe, with and without padding)
- URL-encoded (quote and quote_plus)
- each line of a multi-line secret (private keys), long enough to be unique

It's a safety net, not a boundary: a playbook that wants to leak a become
password can transform it beyond recognition (reverse it, split it, encode it
together with other text). The boundary is that SSH secrets never reach the
EE. Extra vars aren't secret: the API stores and shows them in plain text.

Event structure stays untouched (event name, counter, uuids, timestamps), so
the API can store every event; only output and event data are masked.
"""

from __future__ import annotations

import base64
import json
import re
from collections.abc import Iterable
from urllib.parse import quote, quote_plus

MASK = "$masked$"  # unambiguous: Ansible prints rows of asterisks in its banners
MIN_LINE = 16  # lines of a multi-line secret shorter than this aren't masked on their own
MASKED_EVENT_FIELDS = ("stdout", "event_data")


def variants(secret: str) -> set[str]:
    raw = secret.encode()
    forms = {
        secret,
        json.dumps(secret)[1:-1],
        repr(secret)[1:-1],
        quote(secret, safe=""),
        quote(secret),  # safe="/", as Ansible's and Jinja's urlencode
        quote_plus(secret),
    }
    for enc in (base64.b64encode(raw).decode(), base64.urlsafe_b64encode(raw).decode()):
        forms |= {enc, enc.rstrip("=")}
    if "\n" in secret:
        forms |= {line.strip() for line in secret.splitlines()
                  if len(line.strip()) >= MIN_LINE and not line.startswith("-----")}
    return {f for f in forms if f}


class Masker:
    def __init__(self, secrets: Iterable[str]) -> None:
        forms: set[str] = set()
        for s in secrets:
            if s:
                forms |= variants(s)
        # Longest first, so a secret isn't half-replaced by a shorter one inside it.
        alternatives = sorted(forms, key=lambda f: (-len(f), f))
        self._re = re.compile("|".join(map(re.escape, alternatives))) if alternatives else None

    def __bool__(self) -> bool:
        return self._re is not None

    def text(self, s: str) -> str:
        return self._re.sub(MASK, s) if self._re else s

    def value(self, v):
        """Mask strings anywhere in a JSON value, dict keys included."""
        if not self._re:
            return v
        if isinstance(v, str):
            return self.text(v)
        if isinstance(v, list):
            return [self.value(x) for x in v]
        if isinstance(v, dict):
            return {self.text(k) if isinstance(k, str) else k: self.value(x) for k, x in v.items()}
        return v

    def event(self, ev: dict) -> dict:
        if not self._re:
            return ev
        return {k: self.value(v) if k in MASKED_EVENT_FIELDS else v for k, v in ev.items()}
