# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Library's import of collection and role tarballs (docs: design/library.md#getting-content-in), run in the
management EE without network by playbooks/library.yml:

    python3 library_import.py <jobs.json> <out dir> [threads]

jobs.json lists the tarballs: [{"file", "namespace", "name", "version", "kind"}]. For each collection, it unpacks
the tarball as plain data, checks MANIFEST.json against what the version claims to be and FILES.json against the
files, reads meta/runtime.yml (requires_ansible), the README, and lists the contents with their documentation (one
ansible-doc --metadata-dump, which reads the collection's own code, hence the container without network). For a
role (kind "role"), it finds meta/main.yml (at the top or in the one top directory) and reads its galaxy_info
(manifest, min_ansible_version), dependencies, the README and meta/argument_specs.yml.
threads tarballs (default 1) are imported at once; each one's log is printed in one piece when it's done. It
writes <out dir>/<n>.json per tarball: {ok, error, requires_ansible, readme, contents, docs, warnings};
<out dir>/status.json says whether all were imported, and the first reason if not.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

PLUGIN_TYPES = (
    "module",
    "become",
    "cache",
    "callback",
    "cliconf",
    "connection",
    "filter",
    "httpapi",
    "inventory",
    "lookup",
    "netconf",
    "shell",
    "strategy",
    "test",
    "vars",
)
MAX_README = 512 * 1024
MAX_ROLE_README = 128 * 1024  # a collection's role's README, in its documentation
MAX_ROLE_READMES = 4 * 1024 * 1024  # all of them together: the API drops docs past 8 MiB of JSON
MAX_FILES = 50_000
MAX_UNPACKED = 2 * 1024 * 1024 * 1024
DOC_TIMEOUT = 300


class ImportError_(Exception):
    """A reason the import fails, in a few words."""


PRINTING = threading.Lock()
LOCAL = threading.local()


def log(msg: str) -> None:
    """Into the current import's log (LOCAL.lines), printed in one piece when the import is done."""
    lines = getattr(LOCAL, "lines", None)
    if lines is None:
        print(msg, flush=True)
    else:
        lines.append(msg)


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def unsafe(e: tarfile.FilterError) -> str:
    """Why a file of the tarball isn't unpacked (tarfile's data filter), in words about the tarball."""
    name = e.tarinfo.name
    if isinstance(e, (tarfile.AbsoluteLinkError, tarfile.LinkOutsideDestinationError)):
        return f"Links must stay inside the tarball: {name} points to {e.tarinfo.linkname}"
    if isinstance(e, (tarfile.AbsolutePathError, tarfile.OutsideDestinationError)):
        return f"Files must stay inside the tarball: {name} is outside"
    if isinstance(e, tarfile.SpecialFileError):
        return f"Only files, directories and links are allowed: {name} is a device or pipe"
    return f"{name} can't be unpacked: {e}"


def unpack(tarball: Path, dest: Path) -> None:
    try:
        with tarfile.open(tarball, mode="r:gz") as tar:
            members = tar.getmembers()
            if len(members) > MAX_FILES:
                raise ImportError_(f"More than {MAX_FILES} files")
            if sum(m.size for m in members) > MAX_UNPACKED:
                raise ImportError_("Unpacks to more than 2 GB")
            tar.extractall(dest, filter="data")
    except tarfile.FilterError as e:
        raise ImportError_(unsafe(e)) from None
    except (tarfile.TarError, OSError, EOFError) as e:
        raise ImportError_(f"Not a valid tar.gz file: {e}") from None


def check_manifest(root: Path, want: dict) -> dict:
    try:
        manifest = json.loads((root / "MANIFEST.json").read_text())
        info = manifest["collection_info"]
    except (OSError, ValueError, KeyError, TypeError):
        raise ImportError_("MANIFEST.json is missing or broken") from None
    if info.get("namespace") != want["namespace"]:
        raise ImportError_(f"Namespace doesn't match: {info.get('namespace')!r}, not {want['namespace']!r}")
    if info.get("name") != want["name"]:
        raise ImportError_(f"Name doesn't match: {info.get('name')!r}, not {want['name']!r}")
    if info.get("version") != want["version"]:
        raise ImportError_(f"Version doesn't match: {info.get('version')!r}, not {want['version']!r}")
    files = manifest.get("file_manifest_file") or {}
    if files.get("name") != "FILES.json" or not (root / "FILES.json").is_file():
        raise ImportError_("Manifest doesn't match the files: FILES.json is missing")
    if sha256_of(root / "FILES.json") != files.get("chksum_sha256"):
        raise ImportError_("Manifest doesn't match the files: FILES.json was changed")
    return manifest


def check_files(root: Path) -> None:
    try:
        listed = json.loads((root / "FILES.json").read_text())["files"]
    except (OSError, ValueError, KeyError, TypeError):
        raise ImportError_("FILES.json is broken") from None
    known = {"MANIFEST.json", "FILES.json"}
    for f in listed:
        name = f.get("name")
        if not isinstance(name, str) or name in (".", ""):
            continue
        path = root / name
        if ".." in Path(name).parts or name.startswith("/"):
            raise ImportError_(f"Manifest doesn't match the files: {name!r}")
        known.add(name)
        if f.get("ftype") == "dir":
            if not path.is_dir():
                raise ImportError_(f"Manifest doesn't match the files: {name} is missing")
            continue
        if not path.is_file() and not path.is_symlink():
            raise ImportError_(f"Manifest doesn't match the files: {name} is missing")
        if path.is_file() and not path.is_symlink() and sha256_of(path) != f.get("chksum_sha256"):
            raise ImportError_(f"Manifest doesn't match the files: {name} was changed")
    for path in root.rglob("*"):
        rel = path.relative_to(root).as_posix()
        if rel not in known and not path.is_dir():
            raise ImportError_(f"Manifest doesn't match the files: {rel} isn't listed")


def requires_ansible(root: Path) -> str | None:
    path = root / "meta" / "runtime.yml"
    if not path.is_file():
        return None
    try:
        data = yaml.safe_load(path.read_text()) or {}
    except (OSError, yaml.YAMLError) as e:
        raise ImportError_(f"meta/runtime.yml doesn't parse: {str(e)[:200]}") from None
    value = data.get("requires_ansible") if isinstance(data, dict) else None
    return str(value) if value else None


def readme(root: Path, info: dict) -> str:
    names = [info["readme"]] if info.get("readme") else ["README.md", "README.rst", "README.txt", "README"]
    for name in names:
        path = root / str(name)
        if path.is_file() and not path.is_symlink() and ".." not in Path(str(name)).parts:
            return path.read_text(errors="replace")[:MAX_README]
    return ""


def ansible_doc(args: list[str], env: dict) -> tuple[dict, str | None]:
    try:
        r = subprocess.run(
            ["ansible-doc", *args], capture_output=True, text=True, env=env, timeout=DOC_TIMEOUT, check=False
        )
    except subprocess.TimeoutExpired:
        return {}, "ansible-doc took too long"
    if r.returncode != 0:
        return {}, (r.stderr or r.stdout).strip()[-500:]
    try:
        data = json.loads(r.stdout or "{}")
    except ValueError:
        return {}, "ansible-doc didn't answer JSON"
    return (data if isinstance(data, dict) else {}), None


def _dict(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def contents(root: Path, fqcn: str, collections_dir: Path) -> tuple[list[dict], dict, list[str]]:
    env = {
        **os.environ,
        "ANSIBLE_COLLECTIONS_PATH": str(collections_dir),
        "ANSIBLE_NOCOLOR": "1",
        "ANSIBLE_DEPRECATION_WARNINGS": "0",
        "ANSIBLE_LOCAL_TEMP": tempfile.mkdtemp(),
    }
    found: list[dict] = []
    docs: dict[str, dict] = {}
    warnings: list[str] = []
    dump, error = ansible_doc(["--metadata-dump", "--no-fail-on-errors", fqcn], env)
    if error:
        warnings.append(f"ansible-doc couldn't read the plugins' documentation: {error}")
    every = _dict(dump.get("all"))
    for kind in PLUGIN_TYPES:
        plugins = _dict(every.get(kind))
        names = sorted(n for n in plugins if isinstance(n, str) and n.startswith(f"{fqcn}."))
        for full in names:
            short = full.removeprefix(f"{fqcn}.")
            entry = _dict(plugins.get(full))
            doc = _dict(entry.get("doc"))
            if entry.get("error"):
                warnings.append(f"{kind} {short}: {str(entry['error'])[:300]}")
            found.append(
                {"content_type": kind, "name": short, "description": str(doc.get("short_description") or "")[:500]}
            )
            if entry:
                docs.setdefault(kind, {})[short] = {
                    k: entry.get(k) for k in ("doc", "examples", "return", "metadata") if entry.get(k) is not None
                }
        if names:
            log(f"  {kind}: {len(names)}")
    roles = root / "roles"
    budget = MAX_ROLE_READMES
    for d in sorted(roles.iterdir()) if roles.is_dir() else []:
        if d.is_dir():
            meta, _ = role_meta(d, f"roles/{d.name}/", warnings)
            info = meta.get("galaxy_info")
            description = str(info.get("description") or "") if isinstance(info, dict) else ""
            budget -= role_entry(d, d.name, description, found, docs, f"roles/{d.name}/", warnings, budget)
    playbooks = root / "playbooks"
    for p in sorted(playbooks.glob("*.y*ml")) if playbooks.is_dir() else []:
        found.append({"content_type": "playbook", "name": p.stem, "description": ""})
    counted = {k: sum(1 for x in found if x["content_type"] == k) for k in ("role", "playbook")}
    for k, n in counted.items():
        if n:
            log(f"  {k}: {n}")
    return found, docs, warnings


def role_meta(d: Path, at: str, warnings: list[str]) -> tuple[dict, bool]:
    """A role's meta/main.yml (or .yaml): (its content, whether it's there)."""
    for name in ("main.yml", "main.yaml"):
        meta = d / "meta" / name
        if meta.is_file() and not meta.is_symlink():
            try:
                data = yaml.safe_load(meta.read_text())
            except (OSError, yaml.YAMLError) as e:
                warnings.append(f"{at}meta/{name} doesn't parse: {str(e)[:200]}")
                return {}, True
            return (data if isinstance(data, dict) else {}), True
    return {}, False


def role_entry(
    d: Path, name: str, description: str, found: list, docs: dict, at: str, warnings: list, readme_budget: int = 0
) -> int:
    """The role in a list of contents, with its meta/argument_specs.yml as its documentation, and its README while
    readme_budget lasts (a collection's roles; a standalone role's README is the version's). Returns the README's
    length."""
    found.append({"content_type": "role", "name": name, "description": description[:500]})
    doc: dict = {}
    for spec_name in ("argument_specs.yml", "argument_specs.yaml"):
        spec = d / "meta" / spec_name
        if not spec.is_file():
            continue
        try:
            specs = yaml.safe_load(spec.read_text())
            if isinstance(specs, dict):
                doc["argument_specs"] = specs.get("argument_specs") or {}
        except (OSError, yaml.YAMLError):
            warnings.append(f"{at}meta/{spec_name} doesn't parse")
        break
    text = readme(d, {})[:MAX_ROLE_README] if readme_budget > 0 else ""
    if text and len(text) <= readme_budget:
        doc["readme"] = text
    if doc:
        docs.setdefault("role", {})[name] = doc
    return len(doc.get("readme", ""))


def role_dependencies(meta: dict) -> dict[str, str]:
    """meta/main.yml's dependencies as {name: version}: "ns.role", {role: …} or {src: …, version: …}."""
    out: dict[str, str] = {}
    deps = meta.get("dependencies") or []
    for d in deps if isinstance(deps, list) else []:
        name: object
        version: object = "*"
        if isinstance(d, str):
            name = d
        elif isinstance(d, dict):
            name = d.get("role") or d.get("name") or d.get("src")
            version = d.get("version") or "*"
        else:
            continue
        if isinstance(name, str) and name.strip():
            out[name.strip()[:300]] = str(version)[:100]
    return out


def role_root(work: Path) -> Path:
    """The role's directory in the unpacked tarball: the top, or its one directory (as GitHub's tarballs)."""
    if (work / "meta").is_dir():
        return work
    tops = [p for p in work.iterdir() if not p.name.startswith(".")]
    if len(tops) == 1 and tops[0].is_dir() and not tops[0].is_symlink() and (tops[0] / "meta").is_dir():
        return tops[0]
    raise ImportError_("Not a role: meta/main.yml is missing")


def import_role(job: dict, work: Path) -> dict:
    fqrn = f"{job['namespace']}.{job['name']}"
    log(f"Importing the role {fqrn} {job['version']}")
    unpacked = work / "role"
    unpacked.mkdir()
    unpack(Path(job["file"]), unpacked)
    root = role_root(unpacked)
    warnings: list[str] = []
    meta, there = role_meta(root, "", warnings)
    if not there:
        raise ImportError_("Not a role: meta/main.yml is missing")
    info = meta.get("galaxy_info")
    if not isinstance(info, dict):
        info = {}
        warnings.append("meta/main.yml has no galaxy_info")
    log("  meta/main.yml read")
    manifest = json.loads(json.dumps(info, default=str))  # dates and the like as text
    requires = info.get("min_ansible_version")
    dependencies = role_dependencies(meta)
    found: list[dict] = []
    docs: dict = {}
    role_entry(root, job["name"], str(info.get("description") or ""), found, docs, "", warnings)
    result = {
        "ok": True,
        "manifest": manifest,
        "dependencies": dependencies,
        "requires_ansible": f">={requires}" if requires else None,
        "readme": readme(root, {}),
        "contents": found,
        "docs": docs,
    }
    if requires:
        log(f"  min_ansible_version: {requires}")
    if dependencies:
        log(f"  dependencies: {', '.join(dependencies)}")
    if not result["readme"]:
        log("  no README")
    if "role" in docs:
        log("  meta/argument_specs.yml read")
    for w in warnings:
        log(f"  warning: {w}")
    result["warnings"] = warnings[:20]
    log(f"Imported the role {fqrn} {job['version']}")
    return result


def import_one(job: dict, work: Path) -> dict:
    if job.get("kind") == "role":
        return import_role(job, work)
    fqcn = f"{job['namespace']}.{job['name']}"
    log(f"Importing {fqcn} {job['version']}")
    collections_dir = work / "collections"
    root = collections_dir / "ansible_collections" / job["namespace"] / job["name"]
    root.mkdir(parents=True)
    unpack(Path(job["file"]), root)
    manifest = check_manifest(root, job)
    log("  MANIFEST.json matches")
    check_files(root)
    log("  every file matches FILES.json")
    info = manifest["collection_info"]
    result: dict = {
        "ok": True,
        "requires_ansible": requires_ansible(root),
        "readme": readme(root, info),
    }
    if result["requires_ansible"]:
        log(f"  requires_ansible: {result['requires_ansible']}")
    if not result["readme"]:
        log("  no README")
    found, docs, warnings = contents(root, fqcn, collections_dir)
    for w in warnings:
        log(f"  warning: {w}")
    result.update(contents=found, docs=docs, warnings=warnings[:20])
    log(f"Imported {fqcn} {job['version']}: {len(found)} modules, plugins, roles and playbooks")
    return result


def import_logged(job: dict) -> dict:
    """import_one with its log collected and printed in one piece; a failure becomes the result."""
    LOCAL.lines = []
    work = Path(tempfile.mkdtemp(prefix="import-"))
    try:
        result = import_one(job, work)
    except ImportError_ as e:
        log(f"Failed: {e}")
        result = {"ok": False, "error": str(e)[:2000]}
    except Exception as e:  # noqa: BLE001 - one broken tarball mustn't stop the others
        log(f"Failed: {type(e).__name__}: {e}")
        result = {"ok": False, "error": f"The import broke: {type(e).__name__}: {e}"[:2000]}
    finally:
        shutil.rmtree(work, ignore_errors=True)
        lines, LOCAL.lines = LOCAL.lines, None
        with PRINTING:
            print("\n".join(lines), flush=True)
    return result


def main() -> int:
    jobs = json.loads(Path(sys.argv[1]).read_text())
    out = Path(sys.argv[2])
    threads = max(1, int(sys.argv[3])) if len(sys.argv) > 3 else 1
    failed: str | None = None
    with ThreadPoolExecutor(max_workers=threads) as pool:
        for i, result in enumerate(pool.map(import_logged, jobs)):
            if not result["ok"]:
                failed = failed or result["error"]
            (out / f"{i}.json").write_text(json.dumps(result))
    (out / "status.json").write_text(json.dumps({"ok": failed is None, "error": failed, "count": len(jobs)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
