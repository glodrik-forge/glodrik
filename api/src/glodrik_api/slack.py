# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Slack notifications (docs: design/notifications.md): a Block Kit message, made from the same report as the
mails (mail.report), posted to a Slack app's incoming webhook. The message shows the app's name and icon, so a
Slack app named Glodrik with its logo posts as Glodrik (guides/slack-notifications.md).

The webhook's URL is the secret (stored encrypted on the notifier, like a Teams workflow's). Only Slack's hooks
host is allowed: the API makes the request.

Names and output go in as plain text or rich text, never as mrkdwn, so `*`, `_` and `<` in task names or
output show as they are. Only the links use mrkdwn (escaped).
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Set

from .mail import Report, _list, _plural

TIMEOUT = 30
WEBHOOK_HOSTS = ("hooks.slack.com", "hooks.slack-gov.com")
ALLOW_HTTP_HOSTS: set[str] = set()  # tests only: a local fake of Slack
MAX_FAILURES = 3
MAX_OUTPUT = 12
MAX_OUTPUT_CHARS = 2500  # a preformatted block stays well inside Slack's limits
MAX_CHANGES = 5
EMOJI = {"success": ":white_check_mark:", "danger": ":x:", "warning": ":warning:", "info": ":information_source:"}
SHORT = {"View full job output": "Full job output", "View host results": "Host results"}
# What Slack's errors mean, for the notifier's history.
HINTS = {
    "invalid_token": "the app was removed, or the webhook revoked: add a new webhook",
    "no_service": "the webhook was removed: add a new one",
    "channel_not_found": "the channel is gone",
    "channel_is_archived": "the channel is archived",
    "action_prohibited": "a workspace admin blocks the app",
    "posting_to_general_channel_denied": "only admins may post in this channel",
    "invalid_blocks": "Slack refused the message's layout",
}


class SlackError(Exception):
    pass


def check_webhook_url(url: str) -> str | None:
    """Why the URL isn't a Slack incoming webhook; None if it is."""
    u = urllib.parse.urlparse(url)
    host = (u.hostname or "").lower()
    if u.scheme == "http" and host in ALLOW_HTTP_HOSTS:
        return None
    if u.scheme != "https" or host not in WEBHOOK_HOSTS or not u.path.startswith("/services/"):
        return "a Slack incoming webhook (https://hooks.slack.com/services/…)"
    if u.username or u.password or u.port not in (None, 443):
        return "a Slack incoming webhook, without a login or port"
    return None


def webhook_host(url: str) -> str:
    """What the list shows: the host and the workspace's id (the first part of the path), not the secret."""
    u = urllib.parse.urlparse(url)
    parts = u.path.split("/")
    return f"{u.hostname}/{parts[2]}" if len(parts) > 2 and parts[2] else u.hostname or ""


# --- the message --------------------------------------------------------------------------------------


def _t(text: str, **style) -> dict:
    return {"type": "text", "text": text, **({"style": style} if style else {})}


def _rich(*parts: dict) -> dict:
    return {
        "type": "rich_text",
        "elements": [{"type": "rich_text_section", "elements": [p for p in parts if p["text"]]}],
    }


def _pre(lines: list[str]) -> dict:
    text = "\n".join(x for x in lines)
    if len(text) > MAX_OUTPUT_CHARS:
        text = "…" + text[-(MAX_OUTPUT_CHARS - 1) :]
    return {"type": "rich_text", "elements": [{"type": "rich_text_preformatted", "elements": [_t(text or " ")]}]}


def _facts(pairs: list[tuple[str, str]], code: Set[str] = frozenset()) -> dict:
    parts: list[dict] = []
    for i, (label, value) in enumerate(pairs):
        parts += [
            _t(("\n" if i else "") + f"{label}: ", bold=True),
            _t(value, **({"code": True} if label in code else {})),
        ]
    return _rich(*parts)


def _link(label: str, url: str) -> str:
    esc = lambda s: s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")  # noqa: E731
    return f"<{esc(url)}|{esc(label)}>"


def blocks(r: Report) -> list[dict]:
    out: list[dict] = [
        {
            "type": "header",
            "text": {"type": "plain_text", "emoji": True, "text": f"{EMOJI[r.tone]} {r.headline}: {r.title}"[:150]},
        },
    ]
    if r.subtitle:
        out.append({"type": "context", "elements": [{"type": "plain_text", "text": r.subtitle, "emoji": False}]})
    sentence = " ".join(x for x in (f"{r.banner}." if r.banner else None, r.summary) if x)
    if sentence:
        out.append({"type": "section", "text": {"type": "plain_text", "text": sentence[:3000], "emoji": False}})
    if r.reason:
        out += [_rich(_t("Why", bold=True)), _pre(r.reason.splitlines()[:MAX_OUTPUT])]

    shown = r.failures[:MAX_FAILURES]
    for f in shown:
        out.append(_rich(_t("Unreachable: " if f.unreachable else "Failed task: ", bold=True), _t(f.task)))
        facts = [("Hosts" if len(f.hosts) != 1 else "Host", _list(f.hosts, 5) or "–")]
        if f.path:
            facts.append(("Location", f.path))
        out.append(_facts(facts, code={"Location"}))
        if f.output:
            lines = (
                f.output
                if len(f.output) <= MAX_OUTPUT
                else [f"… {_plural(len(f.output) - MAX_OUTPUT + 1, 'line')} above", *f.output[-(MAX_OUTPUT - 1) :]]
            )
            out.append(_pre(lines))
    more = len(r.failures) - len(shown) + r.more_failures
    notes = []
    if more:
        notes.append(f"… and {_plural(more, 'more failure')}: see the job.")
    if r.output_hidden and r.failures:
        notes.append("Task output is left out of this notifier's messages.")
    if notes:
        out.append({"type": "context", "elements": [{"type": "plain_text", "text": " ".join(notes), "emoji": False}]})

    details = {label: value for label, value, _ in r.details}
    duration = next((v for v, label in r.tiles if label == "Duration"), None)
    if "Template" in details:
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
    else:
        facts = [(k, v) for k, v, _ in r.details] + ([("Duration", duration)] if duration else [])
    if facts:
        out.append(_facts(facts, code={"Playbook", "Revision", "Limit"}))

    if r.hosts:
        c = r.hosts
        parts = []
        for key, mark in (
            ("unchanged", ""),
            ("changed", ":large_blue_circle: "),
            ("failed", ":red_circle: "),
            ("unreachable", ":large_orange_circle: "),
        ):
            parts.append(f"{mark if c[key] else ''}{c[key]} {key}")
        out.append({"type": "section", "text": {"type": "mrkdwn", "text": "*Hosts:* " + "  ·  ".join(parts)}})
    if r.changes:
        changes = r.changes[:MAX_CHANGES]
        rest = len(r.changes) - len(changes) + r.more_changes
        text = "; ".join(f"{task} ({_plural(k, 'host')})" for task, k in changes) + (
            f"; and {_plural(rest, 'more task')}" if rest else ""
        )
        out.append(_rich(_t("Changed: ", bold=True), _t(text)))
    if r.buttons:
        out.append(
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": "  ·  ".join(f"*{_link(SHORT.get(label, label), url)}*" for label, url in r.buttons[:3]),
                },
            }
        )
    if r.why:
        out += [
            {"type": "divider"},
            {"type": "context", "elements": [{"type": "plain_text", "text": r.why, "emoji": False}]},
        ]
    return out


def message(r: Report) -> dict:
    """The webhook's payload; text is what notifications and screen readers show."""
    return {"text": r.subject.removeprefix("[Glodrik] "), "blocks": blocks(r)}


# --- sending ------------------------------------------------------------------------------------------


def post(url: str, payload: dict) -> None:
    if (why := check_webhook_url(url)) is not None:
        raise SlackError(f"the webhook URL isn't {why}")
    req = urllib.request.Request(  # noqa: S310
        url, data=json.dumps(payload).encode(), method="POST", headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:  # noqa: S310
            r.read()
    except urllib.error.HTTPError as e:
        code = e.read().decode(errors="replace").strip()[:100]  # Slack answers with an error code: invalid_token
        hint = HINTS.get(code)
        raise SlackError(f"Slack answered {e.code} {code or e.reason}{f' ({hint})' if hint else ''}") from None
    except OSError as e:
        raise SlackError(f"{type(e).__name__}: {e}") from None
