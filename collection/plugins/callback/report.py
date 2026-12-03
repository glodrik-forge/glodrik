# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: GPL-3.0-or-later
# Reports playbook runs to Glodrik as external runs (docs: design/external-runs.md).
# GNU General Public License v3.0+ (see https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import annotations

DOCUMENTATION = r"""
name: report
type: notification
short_description: Reports playbook runs to Glodrik
description:
  - Sends the run, every task result and the play recap to Glodrik, where it shows as an external run of the
    reporting token's team, with its full output, host results and notifications.
  - Results go as Ansible shows them to callbacks, so C(no_log) results stay censored. Module arguments
    (C(invocation)) and gathered facts aren't sent, nor any variables.
  - Inside a job Glodrik runs itself (C(GLODRIK_JOB) set by its worker) it does nothing, so a project's
    ansible.cfg can enable it for runs elsewhere.
  - It never fails the playbook. Events are buffered and sent in the background; if Glodrik can't be reached,
    the playbook goes on and a warning says so at its end.
requirements:
  - Enable it in C(callbacks_enabled) (ansible.cfg) or C(ANSIBLE_CALLBACKS_ENABLED).
  - A reporting token of a Glodrik team.
options:
  url:
    description: Glodrik's address, as users open it (e.g. C(https://glodrik.example.com)).
    env:
      - name: GLODRIK_REPORT_URL
    ini:
      - section: callback_glodrik_report
        key: url
    type: str
  token:
    description: The team's reporting token (C(glodrik_rt_...)). Keep it out of ansible.cfg and version control.
    env:
      - name: GLODRIK_REPORT_TOKEN
    type: str
  ca_file:
    description: A CA certificate (PEM) Glodrik's certificate is signed by, besides the system's.
    env:
      - name: GLODRIK_REPORT_CA_FILE
    ini:
      - section: callback_glodrik_report
        key: ca_file
    type: path
  validate_certs:
    description: Check Glodrik's certificate.
    env:
      - name: GLODRIK_REPORT_VALIDATE_CERTS
    ini:
      - section: callback_glodrik_report
        key: validate_certs
    type: bool
    default: true
  timeout:
    description: Seconds per request to Glodrik.
    env:
      - name: GLODRIK_REPORT_TIMEOUT
    ini:
      - section: callback_glodrik_report
        key: timeout
    type: int
    default: 10
  flush_timeout:
    description: Seconds the playbook's end waits for the last events to reach Glodrik.
    env:
      - name: GLODRIK_REPORT_FLUSH_TIMEOUT
    ini:
      - section: callback_glodrik_report
        key: flush_timeout
    type: int
    default: 60
"""

import atexit
import datetime
import getpass
import json
import os
import queue
import socket
import ssl
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from ansible import context
from ansible.plugins.callback import CallbackBase
from ansible.release import __version__ as ANSIBLE_VERSION

PLUGIN_VERSION = "1.0.1"
CENSORED = "the output has been hidden due to the fact that 'no_log: true' was specified for this result"
LEFT_OUT = ("invocation", "ansible_facts")  # module arguments and facts: variables, not results
BATCH = 500
SEND_EVERY = 1.0  # seconds: events are sent at least this often while there are any
ALIVE_EVERY = 60.0  # seconds: an empty batch says the run is alive (Glodrik ends runs quiet for 10 minutes)
MAX_QUEUED = 100_000
PERMANENT = (400, 401, 403, 404, 409, 413, 422)  # retrying won't help
WIDTH = 80


def _now():
    return datetime.datetime.now(datetime.timezone.utc)


def _json_safe(value):
    """value as JSON would bring it back: odd types (bytes, sets, Ansible's own) as strings or lists."""

    def default(o):
        if isinstance(o, (set, frozenset, tuple)):
            return list(o)
        if isinstance(o, bytes):
            return o.decode("utf-8", "replace")
        return str(o)

    return json.loads(json.dumps(value, default=default))


def _banner(text):
    text = text + " "
    return text + "*" * max(3, WIDTH - len(text))


def _git(directory):
    """The git commit, branch, remote (without a login) and uncommitted changes of directory, if it's in a
    repository."""

    def run(*args):
        try:
            out = subprocess.run(["git", "-C", directory, *args], capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.SubprocessError):
            return None
        return out.stdout.strip() if out.returncode == 0 else None

    commit = run("rev-parse", "HEAD")
    if not commit:
        return None
    info = {"commit": commit[:64], "dirty": bool(run("status", "--porcelain", "--untracked-files=no"))}
    branch = run("rev-parse", "--abbrev-ref", "HEAD")
    if branch and branch != "HEAD":
        info["branch"] = branch[:255]
    remote = run("config", "--get", "remote.origin.url")
    if remote:
        u = urllib.parse.urlsplit(remote)
        if u.scheme and (u.username or u.password):  # https://user:token@host/... -> https://host/...
            remote = urllib.parse.urlunsplit(u._replace(netloc=u.hostname + (f":{u.port}" if u.port else "")))
        info["remote"] = remote[:1024]
    return info


class _Stop(Exception):
    """Glodrik refused something for good (a wrong token, say): reporting stops."""


class Sender(threading.Thread):
    """Creates the run, sends the events in batches and finishes it, retrying while Glodrik is unreachable.
    The playbook never waits for it, except at its end (flush_timeout)."""

    def __init__(self, url, token, ssl_context, timeout, start):
        super().__init__(name="glodrik-report", daemon=True)
        self.url, self.token, self.ssl, self.timeout, self.start_body = url, token, ssl_context, timeout, start
        self.events = queue.Queue(maxsize=MAX_QUEUED)
        self.finish_body = None
        self.finishing = threading.Event()
        self.done = threading.Event()
        self.run_info = None  # {"id", "number", "url"} once created
        self.problem = None  # why reporting failed or stopped, for the warning at the end
        self.dropped = 0
        self.sent = 0

    def put(self, event):
        try:
            self.events.put_nowait(event)
        except queue.Full:
            self.dropped += 1

    def finish(self, body):
        self.finish_body = body
        self.finishing.set()

    def _post(self, path, body, deadline=None):
        """POSTs body, retrying network errors and 5xx/429 with backoff until it works or the deadline passes."""
        data = json.dumps(body).encode()
        wait = 1.0
        while True:
            req = urllib.request.Request(  # noqa: S310
                self.url + path,
                data=data,
                method="POST",
                headers={
                    "Authorization": f"Bearer {self.token}",
                    "Content-Type": "application/json",
                    "User-Agent": f"glodrik.report/{PLUGIN_VERSION} ansible-core/{ANSIBLE_VERSION}",
                },
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout, context=self.ssl) as r:  # noqa: S310
                    raw = r.read()
                    return json.loads(raw) if raw else {}
            except urllib.error.HTTPError as e:
                try:
                    why = json.loads(e.read()).get("detail")
                except Exception:  # noqa: BLE001 - only for the message
                    why = None
                if e.code in PERMANENT:
                    raise _Stop(f"Glodrik answered {e.code}{f': {why}' if why else ''}") from None
                self.problem = f"Glodrik answered {e.code}"
            except (OSError, ValueError) as e:
                self.problem = f"Glodrik can't be reached ({e})"
            if deadline is not None and time.monotonic() + wait > deadline:
                raise _Stop(self.problem)
            if self.finishing.is_set() and deadline is None:
                deadline = time.monotonic() + 30
            time.sleep(wait)
            wait = min(wait * 2, 30.0)

    def _batch(self, block):
        out = []
        try:
            out.append(self.events.get(timeout=SEND_EVERY) if block else self.events.get_nowait())
            while len(out) < BATCH:
                out.append(self.events.get_nowait())
        except queue.Empty:
            pass
        return out

    def run(self):
        try:
            self.run_info = self._post("/api/external/runs", self.start_body)
            self.problem = None
            path = f"/api/external/runs/{self.run_info['id']}"
            last = time.monotonic()
            while True:
                finishing = self.finishing.is_set()
                batch = self._batch(block=not finishing)
                if batch or time.monotonic() - last > ALIVE_EVERY:
                    self._post(f"{path}/events", {"events": batch}, deadline=self.deadline if finishing else None)
                    self.sent += len(batch)
                    last = time.monotonic()
                    self.problem = None
                    continue
                if finishing:
                    self._post(f"{path}/finish", self.finish_body, deadline=self.deadline)
                    return
        except _Stop as e:
            self.problem = str(e)
        except Exception as e:  # noqa: BLE001 - reporting must never break the playbook
            self.problem = f"{type(e).__name__}: {e}"
        finally:
            self.done.set()

    deadline = None


class CallbackModule(CallbackBase):
    CALLBACK_VERSION = 2.0
    CALLBACK_TYPE = "notification"
    CALLBACK_NAME = "glodrik.report.report"
    CALLBACK_NEEDS_ENABLED = True

    def __init__(self, display=None):
        super().__init__(display=display)
        self.disabled = False
        self.sender = None
        self.counter = 0
        self.line = 0
        self.playbook = ""
        self.playbook_uuid = str(uuid.uuid4())
        self.play = {}
        self.task = {}
        self.started = {}  # (host, task uuid) -> start time
        self.finished = False
        self.failed = None

    # --- setup ------------------------------------------------------------------------------------------------

    def set_options(self, task_keys=None, var_options=None, direct=None):
        super().set_options(task_keys=task_keys, var_options=var_options, direct=direct)
        if os.environ.get("GLODRIK_JOB"):
            # A job Glodrik runs itself (its worker sets this), with a project's ansible.cfg that enables this
            # plugin for runs elsewhere: Glodrik has the job's output already.
            self.disabled = True
            return
        self.url = (self.get_option("url") or "").rstrip("/")
        self.token = self.get_option("token") or ""
        if not self.url or not self.token:
            self._display.warning(
                "glodrik.report: GLODRIK_REPORT_URL and GLODRIK_REPORT_TOKEN are needed; "
                "this run isn't reported to Glodrik"
            )
            self.disabled = True
            return
        if not self.get_option("validate_certs"):
            self.ssl = ssl._create_unverified_context()  # noqa: S323 - asked for
        else:
            self.ssl = ssl.create_default_context(cafile=self.get_option("ca_file") or None)
        self.timeout = self.get_option("timeout")
        self.flush_timeout = self.get_option("flush_timeout")

    def _safe(name):  # noqa: N805 - a decorator in the class body
        """Wraps a callback method: any error turns reporting off with a warning, the playbook goes on."""

        def wrap(method):
            def inner(self, *args, **kwargs):
                if self.disabled:
                    return None
                try:
                    return method(self, *args, **kwargs)
                except Exception as e:  # noqa: BLE001 - reporting must never break the playbook
                    self.disabled = True
                    self._display.warning(f"glodrik.report: stopped reporting ({name}: {type(e).__name__}: {e})")
                    return None

            inner.__name__ = method.__name__
            return inner

        return wrap

    # --- events ------------------------------------------------------------------------------------------------

    def _emit(self, name, data, stdout="", parent=None):
        self.counter += 1
        lines = stdout.count("\n") + 1 if stdout else 0
        ev = {
            "uuid": data.get("uuid") or str(uuid.uuid4()),
            "counter": self.counter,
            "event": name,
            "stdout": stdout,
            "start_line": self.line,
            "end_line": self.line + lines,
            "pid": os.getpid(),
            "created": _now().isoformat(),
            "event_data": data,
        }
        if parent:
            ev["parent_uuid"] = parent
        self.line += lines
        if self.sender is not None:
            self.sender.put(ev)

    def _base(self):
        return {"playbook": self.playbook, "playbook_uuid": self.playbook_uuid}

    def _task_data(self, task):
        data = {
            **self._base(),
            **self.play,
            "task": task.get_name().strip(),
            "name": task.get_name().strip(),
            "task_uuid": task._uuid,
            "task_path": task.get_path() or "",
            "task_action": task.action,
            "task_args": "",
        }
        resolved = getattr(task, "resolved_action", None)
        if resolved:
            data["resolved_action"] = resolved
        return data

    @staticmethod
    def _parts(result):
        """(host, task, result dict) of a callback's task result, for ansible-core before and after 2.19."""
        host = getattr(result, "host", None) or result._host
        task = getattr(result, "task", None) or result._task
        res = result.result if hasattr(type(result), "result") else result._result
        return host, task, res

    def _clean(self, res, no_log):
        """What's sent of a result: censored for no_log, without Ansible's internal keys, module arguments and
        facts, loop results likewise."""
        if no_log or res.get("_ansible_no_log"):
            return {"censored": CENSORED, "changed": bool(res.get("changed"))}
        out = {k: v for k, v in res.items() if not str(k).startswith("_ansible") and k not in LEFT_OUT}
        if isinstance(out.get("results"), list):
            out["results"] = [self._clean(x, False) if isinstance(x, dict) else x for x in out["results"]]
        return _json_safe(out)

    def _result(self, name, result, word, ignore_errors=None, item=False):
        host, task, raw = self._parts(result)
        no_log = bool(getattr(task, "no_log", False))
        res = self._clean(raw, no_log)
        hostname = host.get_name()
        delegated = (raw.get("_ansible_delegated_vars") or {}).get("ansible_host")
        shown = f"[{hostname} -> {delegated}]" if delegated and delegated != hostname else f"[{hostname}]"
        label = raw.get("_ansible_item_label", raw.get("item"))
        data = {**self._task_data(task), "host": hostname, "remote_addr": hostname, "res": res}
        if not item:
            start = self.started.pop((hostname, task._uuid), None)
            end = _now()
            data["end"] = end.isoformat()
            if start is not None:
                data["start"] = start.isoformat()
                data["duration"] = (end - start).total_seconds()
        if ignore_errors is not None:
            data["ignore_errors"] = ignore_errors
        # As Ansible's default output: "changed: [web1]", "fatal: [web1]: FAILED! => {...}",
        # "ok: [web1] => (item=a)", "failed: [web1] (item=a) => {...}", "skipping: [web1]".
        failed = name.endswith(("_failed", "_unreachable"))
        if item:
            shown_item = "(censored)" if no_log else label if isinstance(label, str) else json.dumps(_json_safe(label))
            text = f"{word}: {shown} (item={shown_item})" if failed else f"{word}: {shown} => (item={shown_item})"
        else:
            text = f"{word}: {shown}" + (
                (": UNREACHABLE!" if name.endswith("unreachable") else ": FAILED!") if failed else ""
            )
        verbose = (
            self._display.verbosity > 0
            or raw.get("_ansible_verbose_always")
            or str(task.action).rsplit(".", 1)[-1] == "debug"
        )
        # Shown as Ansible shows it: warnings and deprecations are Ansible's own lines, a debug's "changed" noise.
        shown_res = {
            k: v
            for k, v in res.items()
            if k not in ("warnings", "deprecations") and not (k == "exception" and self._display.verbosity < 3)
        }
        if str(task.action).rsplit(".", 1)[-1] == "debug" and not shown_res.get("changed"):
            shown_res.pop("changed", None)
        if failed:
            text += " => " + json.dumps(shown_res, sort_keys=True)
        elif word in ("ok", "changed") and verbose:
            text += " => " + json.dumps(shown_res, sort_keys=True, indent=4)
        if ignore_errors:
            text += "\n...ignoring"
        self._emit(name, data, text.replace("\r\n", "\n").replace("\n", "\r\n"), parent=task._uuid)

    # --- Ansible's callbacks ---------------------------------------------------------------------------------

    @_safe("start")
    def v2_playbook_on_start(self, playbook):
        path = os.path.abspath(playbook._file_name)
        cwd = os.getcwd()
        self.playbook = os.path.relpath(path, cwd) if path.startswith(cwd + os.sep) else path
        args = context.CLIARGS
        tags = [t for t in (args.get("tags") or []) if t != "all"]
        start = {
            "playbook": self.playbook,
            "controller": socket.gethostname(),
            "cwd": cwd,
            "ansible_version": ANSIBLE_VERSION,
            "plugin_version": PLUGIN_VERSION,
            "check_mode": bool(args.get("check")),
            "diff": bool(args.get("diff")),
            "limit": args.get("subset") or None,
            "tags": tags,
            "skip_tags": list(args.get("skip_tags") or []),
            "inventories": [str(i) for i in (args.get("inventory") or [])][:20],
        }
        try:
            start["user"] = getpass.getuser()
        except Exception:  # noqa: BLE001, S110 - only for the message
            pass
        git = _git(os.path.dirname(path))
        if git:
            start["git"] = git
        self.sender = Sender(self.url, self.token, self.ssl, self.timeout, start)
        self.sender.start()
        atexit.register(self._at_exit)
        self._emit("playbook_on_start", {**self._base(), "uuid": self.playbook_uuid})

    @_safe("play")
    def v2_playbook_on_play_start(self, play):
        name = play.get_name().strip()
        hosts = play.hosts if isinstance(play.hosts, str) else ",".join(play.hosts or [])
        self.play = {"play": name, "play_uuid": play._uuid, "play_pattern": hosts}
        self._emit(
            "playbook_on_play_start",
            {**self._base(), **self.play, "name": name, "pattern": hosts, "uuid": play._uuid},
            "\r\n" + _banner(f"PLAY [{name}]"),
            parent=self.playbook_uuid,
        )

    @_safe("task")
    def v2_playbook_on_task_start(self, task, is_conditional):
        self._emit(
            "playbook_on_task_start",
            {**self._task_data(task), "uuid": task._uuid, "is_conditional": bool(is_conditional)},
            "\r\n" + _banner(f"TASK [{task.get_name().strip()}]"),
            parent=self.play.get("play_uuid"),
        )

    @_safe("handler")
    def v2_playbook_on_handler_task_start(self, task):
        self._emit(
            "playbook_on_handler_task_start",
            {**self._task_data(task), "uuid": task._uuid},
            "\r\n" + _banner(f"RUNNING HANDLER [{task.get_name().strip()}]"),
            parent=self.play.get("play_uuid"),
        )

    @_safe("runner start")
    def v2_runner_on_start(self, host, task):
        self.started[(host.get_name(), task._uuid)] = _now()
        self._emit("runner_on_start", {**self._task_data(task), "host": host.get_name()}, parent=task._uuid)

    @_safe("ok")
    def v2_runner_on_ok(self, result):
        _, _, raw = self._parts(result)
        self._result("runner_on_ok", result, "changed" if raw.get("changed") else "ok")

    @_safe("failed")
    def v2_runner_on_failed(self, result, ignore_errors=False):
        self._result("runner_on_failed", result, "fatal", ignore_errors=bool(ignore_errors))

    @_safe("unreachable")
    def v2_runner_on_unreachable(self, result):
        self._result("runner_on_unreachable", result, "fatal")

    @_safe("skipped")
    def v2_runner_on_skipped(self, result):
        self._result("runner_on_skipped", result, "skipping")

    @_safe("item ok")
    def v2_runner_item_on_ok(self, result):
        _, _, raw = self._parts(result)
        self._result("runner_item_on_ok", result, "changed" if raw.get("changed") else "ok", item=True)

    @_safe("item failed")
    def v2_runner_item_on_failed(self, result):
        self._result("runner_item_on_failed", result, "failed", item=True)

    @_safe("item skipped")
    def v2_runner_item_on_skipped(self, result):
        self._result("runner_item_on_skipped", result, "skipping", item=True)

    @_safe("retry")
    def v2_runner_retry(self, result):
        host, task, raw = self._parts(result)
        left = (raw.get("retries") or 0) - (raw.get("attempts") or 0)
        self._emit(
            "runner_retry",
            {**self._task_data(task), "host": host.get_name(), "res": self._clean(raw, task.no_log)},
            f"FAILED - RETRYING: [{host.get_name()}]: {task.get_name().strip()} ({left} retries left).",
            parent=task._uuid,
        )

    @_safe("stats")
    def v2_playbook_on_stats(self, stats):
        hosts = sorted(stats.processed.keys())
        lines = ["", _banner("PLAY RECAP")]
        for h in hosts:
            t = stats.summarize(h)
            lines.append(
                f"{h:<26} : ok={t['ok']:<4} changed={t['changed']:<4} unreachable={t['unreachable']:<4} "
                f"failed={t['failures']:<4} skipped={t['skipped']:<4} rescued={t['rescued']:<4} "
                f"ignored={t['ignored']:<4}"
            )
        data = {**self._base(), "uuid": str(uuid.uuid4()), "artifact_data": {}}
        for k in ("changed", "dark", "failures", "ignored", "ok", "processed", "rescued", "skipped"):
            data[k] = dict(getattr(stats, k, {}) or {})
        self._emit("playbook_on_stats", data, "\r\n".join(lines), parent=self.playbook_uuid)
        failures, dark = any(data["failures"].values()), any(data["dark"].values())
        status = "failed" if failures or dark else "successful"
        self._finish({"status": status, "rc": 2 if failures else 4 if dark else 0, "event_count": self.counter})

    # --- the end -----------------------------------------------------------------------------------------------

    def _finish(self, body):
        if self.finished or self.sender is None:
            return
        self.finished = True
        self.sender.deadline = time.monotonic() + self.flush_timeout
        self.sender.finish(body)
        self.sender.done.wait(self.flush_timeout)
        s = self.sender
        if s.run_info and s.done.is_set() and not s.problem:
            where = s.run_info.get("url") or f"#{s.run_info.get('number')}"
            self._display.display(f"Glodrik: reported as external run #{s.run_info.get('number')}: {where}")
        else:
            self._display.warning(
                "glodrik.report: the run wasn't fully reported to Glodrik: "
                f"{s.problem or 'Glodrik took longer than flush_timeout'}"
            )
        if s.dropped:
            self._display.warning(f"glodrik.report: {s.dropped} events were left out (more than {MAX_QUEUED} waited)")

    def _at_exit(self):
        """ansible-playbook ended without a play recap: interrupted, or stopped by an error."""
        try:
            if not self.finished and not self.disabled:
                self.flush_timeout = min(self.flush_timeout, 15)
                self._finish(
                    {
                        "status": "error",
                        "event_count": self.counter,
                        "error": "ansible-playbook ended without its play recap (interrupted, or an error stopped it)",
                    }
                )
        except Exception:  # noqa: BLE001, S110 - only for the message
            pass
