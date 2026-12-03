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

Besides, whatever looks like a secret (docs: design/jobs-and-insights.md, "Output masking"), with
built-in detectors that are always on (DETECTORS) and the admins' own patterns from the settings
page, which come in the job spec:

- private key blocks, AWS access key IDs, GitHub and GitLab tokens, JWTs, bearer and basic
  authorization, a password in a URL
- the value of anything named like a secret (password, passphrase, secret, token, api_key,
  access_key, private_key): as key=value, "key": "value", a YAML line key: value, and a JSON
  value under such a key in event data

A pattern with a group masks only the first group's text, otherwise the whole match.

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
        forms |= {
            line.strip()
            for line in secret.splitlines()
            if len(line.strip()) >= MIN_LINE and not line.startswith("-----")
        }
    return {f for f in forms if f}


# Values under a secret's name that aren't secrets: Ansible's own placeholders (no_log, debug's undefined), the user
# module's update_password choices, and what's already masked.
NOT_SECRET = frozenset(
    {
        MASK.lower(),
        "value_specified_in_no_log_parameter",
        "variable is not defined!",
        "null",
        "none",
        "true",
        "false",
        "always",
        "on_create",
        "omit",
        "",
        "********",
    }
)
_WORD = r"(?:password|passwd|passphrase|secret|token|api[_-]?key|access[_-]?key|private[_-]?key)"
_NAME = rf"[\w.-]{{0,64}}?{_WORD}"
SECRET_NAME = re.compile(rf"(?i)^{_NAME}$")
_GITLAB = "glpat|gldt|glrt|glptt|glft|glsoat|glcbt|glimt|glagent"

# The built-in detectors: (name, pattern). Bounded repetitions keep them linear on long base64 output.
DETECTORS: tuple[tuple[str, re.Pattern], ...] = tuple(
    (n, re.compile(p))
    for n, p in (
        ("private key", r"(?s)-----BEGIN [A-Z0-9 ]{0,40}PRIVATE KEY-----(.+?)-----END [A-Z0-9 ]{0,40}PRIVATE KEY-----"),
        ("AWS access key", r"\b((?:AKIA|ASIA)[A-Z0-9]{16})\b"),
        ("GitHub token", r"\b(gh[pousr]_[A-Za-z0-9]{36,255}|github_pat_[A-Za-z0-9_]{50,255})\b"),
        ("GitLab token", rf"\b((?:{_GITLAB})-[A-Za-z0-9_-]{{20,255}})"),
        ("JWT", r"\b(eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,})"),
        ("bearer", r"\bBearer\s+([A-Za-z0-9._~+/-]{8,}=*)"),
        ("basic authorization", r"(?i)\bauthorization\\?[\"']?\s*[:=]\s*\\?[\"']?basic\s+([A-Za-z0-9+/]{8,}=*)"),
        (
            "password in a URL",
            r"(?<![A-Za-z0-9+.-])[A-Za-z][A-Za-z0-9+.-]{0,31}://[^\s/@:\"'\\]{0,255}:([^\s/@\"'\\]+)@",
        ),
        ("quoted secret", rf"(?i)\\?[\"']{_NAME}\\?[\"']\s*:\s*\\?[\"']([^\"'\\\s][^\"'\\]*)\\?[\"']"),
        ("secret assignment", rf"(?i){_WORD}=([^\s\"'&;,]+)"),
        ("secret YAML line", rf"(?im)^[ \t-]*{_NAME}:[ \t]+([^\s\"'#][^\n]*?)[ \t]*$"),
    )
)


def check_pattern(pattern: str) -> re.Pattern:
    """An admin's pattern compiled (ValueError says why not): one that matches empty text would mask everywhere."""
    try:
        compiled = re.compile(pattern)
    except re.error as e:
        raise ValueError(f"{pattern}: {e}") from None
    if compiled.search(""):
        raise ValueError(f"{pattern}: matches empty text")
    return compiled


def _masked(m: re.Match) -> str:
    """The match with its first group (or itself, without a group) masked, unless that isn't a secret."""
    if not m.re.groups:
        return MASK
    value = m.group(1)
    if value is None or value.strip().lower() in NOT_SECRET or set(value) == {"*"}:
        return m.group(0)
    start, end = m.span(1)
    base = m.start(0)
    whole = m.group(0)
    return whole[: start - base] + MASK + whole[end - base :]


class Masker:
    def __init__(self, secrets: Iterable[str], patterns: Iterable[str] = ()) -> None:
        forms: set[str] = set()
        for s in secrets:
            if s:
                forms |= variants(s)
        # Longest first, so a secret isn't half-replaced by a shorter one inside it.
        alternatives = sorted(forms, key=lambda f: (-len(f), f))
        self._re = re.compile("|".join(map(re.escape, alternatives))) if alternatives else None
        self._patterns = [p for _, p in DETECTORS] + [check_pattern(p) for p in patterns]

    def text(self, s: str) -> str:
        if self._re:
            s = self._re.sub(MASK, s)
        for p in self._patterns:
            s = p.sub(_masked, s)
        return s

    def value(self, v, key: str | None = None):
        """Mask strings anywhere in a JSON value, dict keys included; a string under a secret's name entirely."""
        if isinstance(v, str):
            if key is not None and SECRET_NAME.match(key) and v.strip().lower() not in NOT_SECRET and set(v) != {"*"}:
                return MASK
            return self.text(v)
        if isinstance(v, list):
            return [self.value(x) for x in v]
        if isinstance(v, dict):
            return {
                self.text(k) if isinstance(k, str) else k: self.value(x, k if isinstance(k, str) else None)
                for k, x in v.items()
            }
        return v

    def event(self, ev: dict) -> dict:
        return {k: self.value(v) if k in MASKED_EVENT_FIELDS else v for k, v in ev.items()}
