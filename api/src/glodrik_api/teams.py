# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Microsoft Teams notifications (docs: design/notifications.md): an Adaptive Card, made from the same report
as the mails (mail.report), posted to a Teams Workflows webhook ("When a Teams webhook request is received").

The webhook's URL carries its signature, so it's a secret (stored encrypted on the notifier). A trigger limited
to the tenant ("Any user in my tenant") also needs an Entra ID token: the notifier then names a credential of
kind entra (tenant, client id, client secret) and Glodrik gets the token with client credentials.

Only Power Automate's hosts are allowed as webhook hosts: the API makes the request, so an arbitrary URL would
let notifier owners reach internal services from it.
"""

from __future__ import annotations

import base64
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Set
from importlib import resources

from .mail import Report, _list, _plural

TIMEOUT = 30
FLOW_SCOPE = "https://service.flow.microsoft.com//.default"  # the double slash is Power Automate's
# Power Automate's webhook hosts: prod-00.westeurope.logic.azure.com, default<env>.<n>.environment.api.powerplatform.com
WEBHOOK_HOST_SUFFIXES = (".logic.azure.com", ".powerplatform.com", ".logic.azure.us", ".powerautomate.us")
ALLOW_HTTP_HOSTS: set[str] = set()  # tests only: a local fake of Teams
ENTRA_AUTHORITY_RE = re.compile(
    r"^https://login\.(microsoftonline\.com|microsoftonline\.us|partner\.microsoftonline\.cn)/[A-Za-z0-9.-]{1,100}$"
)
GUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
MAX_TEAMS_FAILURES = 3
MAX_TEAMS_OUTPUT = 12
MAX_TEAMS_CHANGES = 5
COLORS = {"success": "Good", "danger": "Attention", "warning": "Warning", "info": "Accent"}
ICONS = {"success": "✔", "danger": "✖", "warning": "!", "info": "ℹ"}
SHORT = {"View full job output": "Full job output", "View host results": "Host results"}  # the card's buttons


class TeamsError(Exception):
    pass


def check_webhook_url(url: str) -> str | None:
    """Why the URL isn't a Teams Workflows webhook Glodrik posts to; None if it is."""
    u = urllib.parse.urlparse(url)
    host = (u.hostname or "").lower()
    if u.scheme == "http" and host in ALLOW_HTTP_HOSTS:
        return None
    if u.scheme != "https" or not host:
        return "an https:// URL"
    if not host.endswith(WEBHOOK_HOST_SUFFIXES):
        return "a Power Automate URL (…logic.azure.com or …powerplatform.com), as Teams' Workflows show it"
    if u.username or u.password:
        return "without a login in it"
    return None


def webhook_host(url: str) -> str:
    return urllib.parse.urlparse(url).hostname or ""


# --- the card -----------------------------------------------------------------------------------------


def _logo() -> str:
    data = resources.files(__package__).joinpath("assets/logo-40.png").read_bytes()
    return "data:image/png;base64," + base64.b64encode(data).decode()


def _run(text: str, **style) -> dict:
    """A text run: never read as Markdown, so names with _ or * stay as they are."""
    return {"type": "TextRun", "text": text, **style}


def _rich(*runs: dict, **props) -> dict:
    return {"type": "RichTextBlock", "inlines": list(runs), **props}


def _facts(pairs: list[tuple[str, str]], mono: Set[str] = frozenset()) -> dict:
    """Label and value rows, in up to two columns, as in the mockup."""
    half = (len(pairs) + 1) // 2
    columns = []
    for i, part in enumerate((pairs[:half], pairs[half:])):
        if not part:
            continue
        rows = [
            {
                "type": "ColumnSet",
                "spacing": "None",
                "columns": [
                    {"type": "Column", "width": "90px", "items": [_rich(_run(label, weight="Bolder", isSubtle=True))]},
                    {
                        "type": "Column",
                        "width": "stretch",
                        "items": [_rich(_run(value, **({"fontType": "Monospace"} if label in mono else {})))],
                    },
                ],
            }
            for label, value in part
        ]
        columns.append(
            {
                "type": "Column",
                "width": "stretch",
                "items": rows,
                **({"separator": True, "spacing": "Medium"} if i else {}),
            }
        )
    return {"type": "ColumnSet", "spacing": "Small", "columns": columns}


def _output(lines: list[str]) -> dict:
    return {
        "type": "Container",
        "style": "emphasis",
        "spacing": "Small",
        "bleed": False,
        "items": [_rich(_run(x or " ", fontType="Monospace", size="Small"), spacing="None") for x in lines],
    }


def card(r: Report, logo: str | None = None) -> dict:
    """The Adaptive Card (1.4, as Teams shows them) for a report."""
    tone = COLORS[r.tone]
    body: list[dict] = [
        {
            "type": "ColumnSet",
            "columns": [
                {
                    "type": "Column",
                    "width": "auto",
                    "verticalContentAlignment": "Center",
                    "items": [{"type": "Image", "url": logo or _logo(), "width": "28px", "altText": "Glodrik"}],
                },
                {
                    "type": "Column",
                    "width": "stretch",
                    "verticalContentAlignment": "Center",
                    "items": [
                        _rich(_run("GLODRIK", weight="Bolder", size="Medium"), _run("  |  Automation", isSubtle=True))
                    ],
                },
            ],
        },
        _rich(
            _run(f"{ICONS[r.tone]} {r.headline}", color=tone, weight="Bolder", size="Medium"),
            separator=True,
            spacing="Medium",
        ),
        _rich(_run(r.title, weight="Bolder", size="Large"), spacing="None"),
    ]
    if r.subtitle:
        body.append(_rich(_run(r.subtitle, isSubtle=True), spacing="None"))
    sentence = " ".join(x for x in (f"{r.banner}." if r.banner else None, r.summary) if x)
    if sentence:
        body.append(_rich(_run(sentence)))
    if r.reason:
        body.append(_rich(_run("Why", weight="Bolder"), spacing="Medium"))
        body.append(_output(r.reason.splitlines()[:MAX_TEAMS_OUTPUT]))

    shown = r.failures[:MAX_TEAMS_FAILURES]
    for f in shown:
        body.append(_rich(_run("Unreachable" if f.unreachable else "Failed task", weight="Bolder"), spacing="Medium"))
        body.append(_rich(_run(f.task), spacing="None"))
        facts = [("Hosts" if len(f.hosts) != 1 else "Host", _list(f.hosts, 5) or "–")]
        if f.path:
            facts.append(("Location", f.path))
        body.append(_facts(facts, mono={"Location"}))
        if f.output:
            lines = (
                f.output
                if len(f.output) <= MAX_TEAMS_OUTPUT
                else [
                    f"… {_plural(len(f.output) - MAX_TEAMS_OUTPUT + 1, 'line')} above",
                    *f.output[-(MAX_TEAMS_OUTPUT - 1) :],
                ]
            )
            body.append(_output(lines))
    more = len(r.failures) - len(shown) + r.more_failures
    if more:
        body.append(_rich(_run(f"… and {_plural(more, 'more failure')}: see the job.", isSubtle=True, italic=True)))
    if r.output_hidden and r.failures:
        body.append(_rich(_run("Task output is left out of this notifier's messages.", isSubtle=True, italic=True)))

    details = {label: value for label, value, _ in r.details}
    duration = next((v for v, label in r.tiles if label == "Duration"), None)
    if "Template" in details:  # a playbook job: the mockup's few facts; the job page has the rest
        facts = [
            (k, v)
            for k, v in (
                ("Duration", duration),
                ("Project", details.get("Project")),
                ("Playbook", details.get("Playbook")),
                ("Revision", details.get("Revision")),
                ("Started by", details.get("Triggered by")),
                ("Limit", details.get("Limit")),
            )
            if v
        ]
    else:  # syncs, schedules, tests
        facts = [(k, v) for k, v, _ in r.details] + ([("Duration", duration)] if duration else [])
    if facts:
        body.append(_facts(facts, mono={"Playbook", "Revision", "Limit"}))

    if r.hosts:
        c = r.hosts
        runs: list[dict] = []
        for key, label, color in (
            ("unchanged", "unchanged", None),
            ("changed", "changed", "Accent"),
            ("failed", "failed", "Attention"),
            ("unreachable", "unreachable", "Warning"),
        ):
            if runs:
                runs.append(_run(" · ", isSubtle=True))
            runs.append(_run(f"{c[key]} {label}", weight="Bolder", **({"color": color} if color and c[key] else {})))
        body.append(_rich(*runs, spacing="Medium"))
    if r.changes:
        changes = r.changes[:MAX_TEAMS_CHANGES]
        rest = len(r.changes) - len(changes) + r.more_changes
        text = "; ".join(f"{task} ({_plural(k, 'host')})" for task, k in changes) + (
            f"; and {_plural(rest, 'more task')}" if rest else ""
        )
        body.append(_rich(_run("Changed: ", weight="Bolder"), _run(text), spacing="Small"))
    if r.why:
        body.append(_rich(_run(r.why, isSubtle=True, size="Small"), separator=True, spacing="Medium"))

    content = {
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "type": "AdaptiveCard",
        "version": "1.4",
        "msteams": {"width": "Full"},
        "body": body,
    }
    if r.buttons:
        content["actions"] = [
            {"type": "Action.OpenUrl", "title": SHORT.get(label, label), "url": url} for label, url in r.buttons[:3]
        ]
    return content


def message(r: Report, logo: str | None = None) -> dict:
    """What the Workflows webhook takes: a message with the card as its attachment."""
    return {
        "type": "message",
        "summary": r.subject.removeprefix("[Glodrik] "),
        "attachments": [
            {"contentType": "application/vnd.microsoft.card.adaptive", "contentUrl": None, "content": card(r, logo)}
        ],
    }


# --- sending ------------------------------------------------------------------------------------------

_tokens: dict[tuple, tuple[str, float]] = {}
_tokens_lock = threading.Lock()


def request_token(authority: str, client_id: str, secret: str) -> tuple[str, float]:
    """(access token, seconds valid) for Power Automate, with client credentials."""
    body = urllib.parse.urlencode(
        {"grant_type": "client_credentials", "client_id": client_id, "client_secret": secret, "scope": FLOW_SCOPE}
    ).encode()
    req = urllib.request.Request(  # noqa: S310
        f"{authority.rstrip('/')}/oauth2/v2.0/token",
        data=body,
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:  # noqa: S310
            out = json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read()).get("error_description", "").splitlines()[0]
        except ValueError, AttributeError, IndexError:
            detail = ""
        raise TeamsError(f"Entra ID refused the token ({e.code}){f': {detail}' if detail else ''}") from None
    except (OSError, ValueError) as e:
        raise TeamsError(f"Entra ID: {type(e).__name__}: {e}") from None
    if not isinstance(out, dict) or not out.get("access_token"):
        raise TeamsError("Entra ID answered without a token")
    return out["access_token"], float(out.get("expires_in", 3600))


def token(authority: str, client_id: str, secret: str) -> str:
    """A cached token, renewed five minutes before it expires."""
    key = (authority, client_id, secret)
    with _tokens_lock:
        cached = _tokens.get(key)
        if cached and cached[1] > time.monotonic():
            return cached[0]
    value, valid = request_token(authority, client_id, secret)
    with _tokens_lock:
        _tokens[key] = (value, time.monotonic() + max(60.0, valid - 300))
    return value


def post(url: str, payload: dict, bearer: str | None = None) -> None:
    if (why := check_webhook_url(url)) is not None:
        raise TeamsError(f"the webhook URL isn't {why}")
    req = urllib.request.Request(  # noqa: S310
        url,
        data=json.dumps(payload).encode(),
        method="POST",
        headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {bearer}"} if bearer else {})},
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:  # noqa: S310
            r.read()
    except urllib.error.HTTPError as e:
        hint = {
            401: " (the trigger wants an Entra token, or doesn't accept this app's)",
            403: " (the trigger doesn't accept this app, or the flow is off)",
            404: " (the flow was deleted, or the URL is incomplete)",
        }.get(e.code, "")
        raise TeamsError(f"Teams answered {e.code} {e.reason}{hint}") from None
    except OSError as e:
        raise TeamsError(f"{type(e).__name__}: {e}") from None


_real_request_token = request_token  # tests point it at a fake Entra ID
