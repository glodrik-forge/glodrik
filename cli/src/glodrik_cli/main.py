# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""glodrik: Glodrik's command line client.

    glodrik login [--url URL]          store a personal API token (made in Glodrik: account menu → API tokens)
    glodrik logout                     forget it
    glodrik whoami                     who the token belongs to
    glodrik inventories                the inventories you may run against
    glodrik environments               the execution environments you may run in
    glodrik run PLAYBOOK -i INVENTORY  a test run of this directory's working copy on a Glodrik worker, with the
                                       inventory's hosts, credentials and gateways; its output follows here

Settings come from flags, then the environment (GLODRIK_URL, GLODRIK_TOKEN, GLODRIK_CA_FILE), then the
nearest .glodrik.toml ([run]: inventory, team, ee, credential, vault_credentials, limit, exclude, timeout,
strict, requirements, roles_path, collections_path) for run, then ~/.config/glodrik/config.json (login).
"""

from __future__ import annotations

import argparse
import contextlib
import getpass
import json
import os
import re
import socket
import sys
import time
import tomllib
from pathlib import Path

from . import __version__
from .client import ApiError, Client
from .pack import pack

CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "glodrik" / "config.json"
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
EXIT = {"successful": 0, "error": 1, "canceled": 130}


class Fail(Exception):
    """A message for the user, and exit code 1."""


def say(msg: str) -> None:
    print(f"glodrik: {msg}", file=sys.stderr, flush=True)


# --- settings -------------------------------------------------------------------------------------------------


def load_config() -> dict:
    try:
        return json.loads(CONFIG.read_text())
    except (OSError, ValueError):
        return {}


def client(args) -> Client:
    cfg = load_config()
    url = getattr(args, "url", None) or os.environ.get("GLODRIK_URL") or cfg.get("url")
    token = os.environ.get("GLODRIK_TOKEN") or cfg.get("token")
    if not url or not token:
        raise Fail("not signed in: glodrik login --url https://glodrik.example.com")
    return Client(url, token, ca_file=os.environ.get("GLODRIK_CA_FILE") or cfg.get("ca_file"))


def project_settings(start: Path) -> tuple[dict, Path | None]:
    """[run] of the nearest .glodrik.toml from start upwards, and where it is."""
    for d in (start, *start.parents):
        f = d / ".glodrik.toml"
        if f.is_file():
            try:
                return tomllib.loads(f.read_text()).get("run", {}), f
            except tomllib.TOMLDecodeError as e:
                raise Fail(f"{f}: {e}") from None
    return {}, None


# --- commands -------------------------------------------------------------------------------------------------


def cmd_login(args) -> int:
    url = (args.url or os.environ.get("GLODRIK_URL") or input("Glodrik's address (https://…): ")).strip().rstrip("/")
    if not re.match(r"^https?://", url):
        raise Fail("the address starts with https:// (or http:// for a local Glodrik)")
    token = (
        sys.stdin.readline().strip()
        if args.token_stdin
        else getpass.getpass("Personal API token (Glodrik: account menu → API tokens): ").strip()
    )
    if not token:
        raise Fail("no token")
    me = Client(url, token, ca_file=args.ca_file).call("GET", "/me")
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    CONFIG.parent.chmod(0o700)
    data = {"url": url, "token": token, **({"ca_file": args.ca_file} if args.ca_file else {})}
    fd = os.open(CONFIG, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=2)
    say(f"signed in to {url} as {me['username']} (stored in {CONFIG})")
    return 0


def cmd_logout(_args) -> int:
    CONFIG.unlink(missing_ok=True)
    say("signed out (the token still works until it's revoked in Glodrik)")
    return 0


def cmd_whoami(args) -> int:
    c = client(args)
    me = c.call("GET", "/me")
    print(f"{me['username']}{' (' + me['name'] + ')' if me.get('name') else ''} at {c.url}")
    return 0


def _teams(c: Client) -> dict[str, dict]:
    return {t["id"]: t for t in c.get("/teams")}


def cmd_inventories(args) -> int:
    c = client(args)
    teams = _teams(c)
    for inv in sorted(c.get("/inventories"), key=lambda i: i["name"]):
        team = teams.get(inv.get("team_id") or "", {}).get("name", "(organization)")
        print(f"{inv['name']:30} {team:20} {inv['id']}")
    return 0


def cmd_environments(args) -> int:
    c = client(args)
    teams = _teams(c)
    for ee in sorted(c.get("/execution-environments"), key=lambda e: e["name"]):
        if "use" not in (ee.get("access") or []):
            continue
        team = teams.get(ee.get("team_id") or "", {}).get("name", "(organization)")
        core = (ee.get("inspection") or {}).get("ansible_core") or "?"
        print(f"{ee['name']:30} {team:20} ansible-core {core:10} {ee['image']}")
    return 0


def _pick(kind: str, items: list[dict], wanted: str, teams: dict, team_id: str | None = None) -> dict:
    """An object by id or name; a name in several teams needs the team."""
    if UUID_RE.match(wanted):
        found = [x for x in items if x["id"] == wanted]
    else:
        found = [x for x in items if x["name"] == wanted]
        if len(found) > 1 and team_id:
            found = [x for x in found if x.get("team_id") == team_id] or found
    if not found:
        raise Fail(f"no {kind} {wanted!r} that you may use")
    if len(found) > 1:
        where = ", ".join(teams.get(x.get("team_id") or "", {}).get("name", "organization") for x in found)
        raise Fail(f"{kind} {wanted!r} is in several places ({where}): name the team with --team, or use its id")
    return found[0]


def _environment(items: list[dict], wanted: str, teams: dict, team_id: str | None) -> dict:
    """An execution environment you may use, by name or id, or by its image (a settings file from before
    execution environments were objects names the image)."""
    usable = [x for x in items if "use" in (x.get("access") or [])]
    if not UUID_RE.match(wanted) and not any(x["name"] == wanted for x in usable):
        by_image = [x for x in usable if x["image"] == wanted]
        # Several with the image: the run's team's, else the organization's own.
        for narrowed in (
            by_image,
            [x for x in by_image if team_id and x.get("team_id") == team_id],
            [x for x in by_image if not x.get("team_id")],
        ):
            if len(narrowed) == 1:
                return narrowed[0]
    return _pick("execution environment", usable, wanted, teams, team_id)


def _names(value) -> list[str]:
    """A settings file's name or list of names."""
    return [value] if isinstance(value, str) else [str(v) for v in value]


def _extra_vars(values: list[str]) -> dict:
    out: dict = {}
    for v in values:
        if v.startswith("@"):
            text = Path(v[1:]).read_text()
            try:
                out.update(json.loads(text))
            except ValueError:
                try:
                    import yaml  # noqa: PLC0415 - optional: YAML files only if PyYAML is there
                except ImportError:
                    raise Fail(f"{v[1:]}: JSON, or YAML with PyYAML installed") from None
                out.update(yaml.safe_load(text) or {})
        elif v.lstrip().startswith("{"):
            out.update(json.loads(v))
        else:
            for pair in v.split():
                key, sep, value = pair.partition("=")
                if not sep:
                    raise Fail(f"-e {v!r}: key=value, JSON or @file")
                out[key] = value
    return out


def _content_dirs(root: Path, given: list[str] | None, saved: list[str], what: str) -> list[str]:
    """Directories in the working copy, relative to it: a flag's as given (from here) or in --dir, the settings
    file's in the working copy."""
    out = []
    for value in given or saved:
        for base in (Path.cwd(), root) if given else (root,):
            p = Path(os.path.normpath(base / value))
            if p.is_dir() and p.is_relative_to(root) and p.resolve().is_relative_to(root):
                out.append(p.relative_to(root).as_posix())
                break
        else:
            raise Fail(f"{what}: {value} isn't a directory in {root}")
    return out


def _uploaded(root: Path, directory: str, files: list[str]) -> bool:
    """Whether something of the directory goes up."""
    real = (root / directory).resolve().relative_to(root).as_posix()
    return bool(files) if real == "." else any(f.startswith(real + "/") for f in files)


def cmd_run(args) -> int:
    root = Path(args.dir).resolve()
    settings, where = project_settings(root)
    inventory = args.inventory or settings.get("inventory")
    ee = args.ee or settings.get("ee")
    if not inventory:
        raise Fail("which inventory? -i NAME, or inventory in .glodrik.toml")
    if not ee:
        raise Fail("which execution environment? --ee NAME, or ee in .glodrik.toml (glodrik environments lists them)")
    rel = None
    for candidate in (Path(args.playbook), root / args.playbook):  # as given (from here), or in --dir
        p = candidate.resolve()
        if p.is_file() and p.is_relative_to(root):
            rel = p.relative_to(root)
            break
    if rel is None:
        raise Fail(f"{args.playbook} isn't a file in {root}")
    paths = {
        key: _content_dirs(root, getattr(args, key), _names(settings.get(key, [])), key)
        for key in ("roles_path", "collections_path")
    }
    c = client(args)
    teams = _teams(c)
    team_name = args.team or settings.get("team")
    team = _pick("team", list(teams.values()), team_name, teams) if team_name else None
    inv = _pick("inventory", c.get("/inventories"), inventory, teams, team["id"] if team else None)
    team_id = team["id"] if team else None
    environment = _environment(c.get("/execution-environments"), ee, teams, team_id)
    creds = c.get("/credentials")
    cred_name = args.credential or settings.get("credential")
    cred = (
        _pick("machine credential", [x for x in creds if x["kind"] == "ssh"], cred_name, teams, team_id)
        if cred_name
        else None
    )
    vaults = [
        _pick("vault credential", [x for x in creds if x["kind"] == "vault"], name, teams, team_id)
        for name in (args.vault_credential or _names(settings.get("vault_credentials", [])))
    ]

    limit_mb = float(os.environ.get("GLODRIK_TEST_RUN_MAX_MB", "50"))
    try:
        packed = pack(root, list(settings.get("exclude", [])), max_bytes=int(limit_mb * 1024 * 1024))
    except ValueError as e:
        raise Fail(str(e)) from None
    for s in packed.skipped:
        say(f"left out {s}")
    for key, dirs in paths.items():
        for d in dirs:
            if not _uploaded(root, d, packed.files):
                raise Fail(f"{key}: nothing in {d} is uploaded (ignored by git, or excluded)")
    if args.list_files:
        print("\n".join(packed.files))
        return 0
    body = {
        "inventory_id": inv["id"],
        "team_id": team["id"] if team else None,
        "playbook": rel.as_posix(),
        "execution_environment_id": environment["id"],
        "limit": args.limit or settings.get("limit"),
        "extra_vars": _extra_vars(args.extra_vars or []),
        "credential_id": cred["id"] if cred else None,
        "vault_credential_ids": [v["id"] for v in vaults],
        "delegate_hosts": args.delegate or settings.get("delegate_hosts", []),
        "strict_scope": bool(args.strict or settings.get("strict", False)),
        "install_requirements": not args.no_requirements and bool(settings.get("requirements", True)),
        "timeout_seconds": int(args.timeout if args.timeout is not None else settings.get("timeout", 0)),
        **{key: dirs for key, dirs in paths.items() if dirs},
        "upload": {"sha256": packed.sha256, "size": len(packed.data), "files": len(packed.files)},
        "external": {
            "controller": socket.gethostname(),
            "user": getpass.getuser(),
            "cwd": str(root),
            "cli_version": __version__,
            **({"git": packed.git} if packed.git else {}),
        },
    }
    job = c.call("POST", "/test-runs", body)
    url = f"{c.url}/jobs/{job['id']}"
    size = (
        f"{len(packed.data) / 1024:.0f} kB"
        if len(packed.data) < 1024 * 1024
        else f"{len(packed.data) / 1048576:.1f} MB"
    )
    say(
        f"test run #{job['number']} of {rel} on {inv['name']}: {len(packed.files)} files, {size}"
        + (f" (settings from {where})" if where else "")
    )
    try:
        c.upload(f"/test-runs/{job['id']}/upload", packed.data)
    except (ApiError, OSError, KeyboardInterrupt):
        with contextlib.suppress(ApiError):  # ended already if Glodrik refused the copy
            c.call("POST", f"/jobs/{job['id']}/cancel")
        raise
    say(url)
    if args.no_follow:
        return 0
    return follow(c, job["id"], url)


def follow(c: Client, job_id: str, url: str) -> int:
    """Prints the output as it comes; Ctrl-C cancels the run (twice: leave it running)."""
    last, end, canceling = 0, None, False
    while end is None:
        try:
            for kind, data in c.events(job_id, after=last):
                if kind == "job_event":
                    last = max(last, data.get("counter", last))
                    if data.get("stdout"):
                        print(data["stdout"].replace("\r\n", "\n"), flush=True)
                elif kind == "end":
                    end = data
                    break
        except KeyboardInterrupt:
            if canceling:
                say(f"left running: {url}")
                return 130
            canceling = True
            say("canceling the run (Ctrl-C again to leave it running)…")
            try:
                c.call("POST", f"/jobs/{job_id}/cancel")
            except ApiError as e:
                say(f"couldn't cancel: {e}")
        except ApiError as e:
            if e.status in (401, 403, 404):
                raise Fail(str(e)) from None
            time.sleep(2)  # the connection dropped: carry on after the last event
    job = c.call("GET", f"/jobs/{job_id}")
    status = job["status"]
    if job.get("error") and status != "successful":
        say(job["error"])
    say(f"{status}: {url}")
    if status == "failed":
        return job.get("rc") or 2
    return EXIT.get(status, 1)


# --- main -------------------------------------------------------------------------------------------------------


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="glodrik", description="Glodrik's command line client.")
    p.add_argument("--version", action="version", version=f"glodrik {__version__}")
    sub = p.add_subparsers(dest="command", required=True)
    login = sub.add_parser("login", help="store a personal API token")
    login.add_argument("--url", help="Glodrik's address")
    login.add_argument("--token-stdin", action="store_true", help="read the token from standard input")
    login.add_argument("--ca-file", help="a CA certificate (PEM) Glodrik's certificate is signed by")
    login.set_defaults(func=cmd_login)
    sub.add_parser("logout", help="forget the token").set_defaults(func=cmd_logout)
    sub.add_parser("whoami", help="who the token belongs to").set_defaults(func=cmd_whoami)
    sub.add_parser("inventories", help="the inventories you may see").set_defaults(func=cmd_inventories)
    sub.add_parser("environments", help="the execution environments you may use").set_defaults(func=cmd_environments)
    run = sub.add_parser(
        "run",
        help="a test run of this working copy on a Glodrik worker",
        description="Uploads the working copy (what git would commit, uncommitted changes included; "
        "without git: every file but caches) and runs PLAYBOOK from it on a Glodrik "
        "worker, with the inventory's hosts, credentials and gateways. Needs the "
        "Tester role on the team. The output follows here; Ctrl-C cancels the run.",
    )
    run.add_argument("playbook")
    run.add_argument("-i", "--inventory", help="inventory name or id")
    run.add_argument("--team", help="the team the run belongs to (default: the inventory's)")
    run.add_argument("--ee", help="execution environment: its name (glodrik environments), or its image")
    run.add_argument("-l", "--limit")
    run.add_argument("-e", "--extra-vars", action="append", help="key=value, JSON or @file (repeatable)")
    run.add_argument("--credential", help="machine credential for hosts that get none from the inventory")
    run.add_argument(
        "--vault-credential",
        action="append",
        help="vault credential: Ansible Vault password in Glodrik, its values masked (repeatable)",
    )
    run.add_argument("--delegate", action="append", help="a delegate_to host pattern outside the plays (repeatable)")
    run.add_argument("--strict", action="store_true", help="only the hosts the plays match (strict scope)")
    run.add_argument("--timeout", type=int, help="seconds; 0: none")
    run.add_argument(
        "--no-requirements",
        action="store_true",
        help="don't install collections/requirements.yml and roles/requirements.yml before the run",
    )
    run.add_argument(
        "--roles-path",
        action="append",
        metavar="DIR",
        help="a directory of the working copy with roles, first on Ansible's roles path (repeatable)",
    )
    run.add_argument(
        "--collections-path",
        action="append",
        metavar="DIR",
        help="a directory of the working copy with ansible_collections, first on its collections path (repeatable)",
    )
    run.add_argument("-C", "--dir", default=".", help="the working copy (default: here)")
    run.add_argument("--list-files", action="store_true", help="only list what would be uploaded")
    run.add_argument("--no-follow", action="store_true", help="start it and print its address")
    run.set_defaults(func=cmd_run)
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        return args.func(args)
    except Fail as e:
        say(str(e))
        return 1
    except ApiError as e:
        say(e.detail if e.status else str(e))
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
