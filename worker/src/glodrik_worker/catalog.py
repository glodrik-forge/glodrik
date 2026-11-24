"""What a synced commit offers (docs: design/projects.md, "What a sync shows: automation content").

After a successful sync the worker lists the checkout's playbooks (with the first play's name), its roles
and vendored collections, and the roles and collections the sync installed from the requirements files
(read from the install directory before it's removed, so they're exactly what the content commit holds).

Everything here comes from the repository or from Galaxy: it's only ever data. Texts are shortened, lists
capped, links not followed, and YAML is read with safe_load.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import yaml

MAX_ENTRIES = 1000
MAX_TEXT = 300
MAX_FILE = 512 * 1024
PLAY_KEYS = {"hosts", "import_playbook", "ansible.builtin.import_playbook"}
# Directories that hold no playbooks of their own (as projects.SKIP_DIRS).
SKIP_DIRS = {"roles", "collections", "group_vars", "host_vars", "tasks", "handlers", "vars", "defaults",
             "templates", "files", "meta", "library", "module_utils", "filter_plugins", "plugins",
             "node_modules", "venv"}
ROLE_PARTS = {"tasks", "handlers", "meta", "defaults", "vars", "templates", "files", "library"}
WALK_SKIP = {"node_modules", "venv", ".venv", "collections"}


def _text(value) -> str | None:
    if not isinstance(value, (str, int, float)):
        return None
    text = " ".join(str(value).split())
    return text[:MAX_TEXT] or None


def _yaml(path: Path):
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_FILE:
            return None
        return yaml.safe_load(path.read_text(errors="replace"))
    except (OSError, yaml.YAMLError, RecursionError, ValueError):
        return None


def _json(path: Path):
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_FILE:
            return None
        return json.loads(path.read_text(errors="replace"))
    except (OSError, ValueError, RecursionError):
        return None


def playbook_plays(path: Path) -> list | None:
    """The plays of a playbook, or None if the file isn't one (a list of plays or playbook imports)."""
    data = _yaml(path)
    if isinstance(data, list) and data and all(isinstance(p, dict) and PLAY_KEYS & p.keys() for p in data):
        return data
    return None


def playbook_name(plays: list) -> str | None:
    """The first play's name; for a playbook of imports without names, what it imports."""
    first = plays[0]
    if name := _text(first.get("name")):
        return name
    imports = [str(p.get("import_playbook") or p.get("ansible.builtin.import_playbook")) for p in plays
               if p.get("import_playbook") or p.get("ansible.builtin.import_playbook")]
    if imports and len(imports) == len(plays):
        return _text("imports " + ", ".join(imports))
    return None


def playbooks(repo: Path) -> list[dict]:
    """[{"path", "name"}] for every playbook in the checkout. Links aren't followed."""
    found: list[dict] = []
    for dirpath, dirnames, filenames in os.walk(repo, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d not in SKIP_DIRS)
        for name in sorted(filenames):
            p = Path(dirpath) / name
            if p.suffix in (".yml", ".yaml") and not p.is_symlink() and (plays := playbook_plays(p)) is not None:
                found.append({"path": p.relative_to(repo).as_posix(), "name": playbook_name(plays)})
                if len(found) >= MAX_ENTRIES:
                    return found
    return found


def _role(path: Path, base: Path, source: str) -> dict | None:
    if path.is_symlink() or not path.is_dir() or not any((path / part).is_dir() for part in ROLE_PARTS):
        return None
    meta = _yaml(path / "meta" / "main.yml") or _yaml(path / "meta" / "main.yaml")
    info = meta.get("galaxy_info") if isinstance(meta, dict) else None
    installed = _yaml(path / "meta" / ".galaxy_install_info")
    return {"name": path.name, "path": path.relative_to(base).as_posix(), "source": source,
            "version": _text(installed.get("version")) if isinstance(installed, dict) else None,
            "description": _text(info.get("description")) if isinstance(info, dict) else None}


def repo_roles(repo: Path) -> list[dict]:
    """Roles in roles/ directories anywhere in the checkout (also next to playbooks and in submodules),
    not inside collections."""
    found: list[dict] = []
    for dirpath, dirnames, _files in os.walk(repo, followlinks=False):
        here = Path(dirpath)
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d not in WALK_SKIP)
        if here.name != "roles":
            continue
        for d in list(dirnames):
            if (role := _role(here / d, repo, "repository")) is not None:
                found.append(role)
                if len(found) >= MAX_ENTRIES:
                    return found
        dirnames[:] = []  # a role's own directories hold no further roles
    return found


def _collections_in(root: Path, base: Path, source: str) -> list[dict]:
    """Collections under root (an ansible_collections directory): <namespace>/<name>."""
    found: list[dict] = []
    if not root.is_dir() or root.is_symlink():
        return found
    for ns in sorted(root.iterdir()):
        if ns.is_symlink() or not ns.is_dir() or ns.name.startswith("."):
            continue
        for coll in sorted(ns.iterdir()):
            if coll.is_symlink() or not coll.is_dir() or coll.name.startswith("."):
                continue
            manifest = _json(coll / "MANIFEST.json")
            info = manifest.get("collection_info") if isinstance(manifest, dict) else None
            if not isinstance(info, dict):
                info = _yaml(coll / "galaxy.yml")
            if not isinstance(info, dict):
                continue
            found.append({"name": f"{ns.name}.{coll.name}", "path": coll.relative_to(base).as_posix(),
                          "source": source, "version": _text(info.get("version")),
                          "description": _text(info.get("description"))})
            if len(found) >= MAX_ENTRIES:
                return found
    return found


def scan(repo: Path, installed: Path | None = None) -> dict:
    """The automation content of a checkout and, if given, of the requirements installed for it (the
    install directory, holding .glodrik/collections and .glodrik/roles)."""
    roles = repo_roles(repo)
    collections = _collections_in(repo / "collections" / "ansible_collections", repo, "repository")
    if installed is not None:
        content = installed / ".glodrik"
        roles_dir = content / "roles"
        if roles_dir.is_dir() and not roles_dir.is_symlink():
            for d in sorted(roles_dir.iterdir()):
                if (role := _role(d, installed, "requirements")) is not None:
                    roles.append(role)
        collections += _collections_in(content / "collections" / "ansible_collections", installed, "requirements")
    return {"playbooks": playbooks(repo), "roles": roles[:MAX_ENTRIES], "collections": collections[:MAX_ENTRIES]}
