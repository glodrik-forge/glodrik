# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Worker command line.

    python -m glodrik_worker run SPEC.json [--events FILE] [--keep-jobdir]
    python -m glodrik_worker render SPEC.json DIR
    python -m glodrik_worker serve

`run` is the worker without a queue: it works out the job's scope, starts
the job's broker and EE in one pod, writes the job events as JSON lines and
removes everything again. Its exit code is the playbook's. `render` only
writes the EE directory, for debugging.

Settings: GLODRIK_DEV_CA (CA key that signs gateway certificates),
GLODRIK_BROKER_IMAGE, GLODRIK_JOB_ROOT, GLODRIK_PODMAN, GLODRIK_EE_UID, GLODRIK_MANAGEMENT_EE and
GLODRIK_PROJECT_CACHE (git projects). A spec of kind "project_sync" syncs a project.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import jobdir, runner
from .spec import InventorySyncSpec, LibraryImportSpec, LibrarySyncSpec, SpecError, SyncSpec, parse_any


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="glodrik_worker")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run a job spec in its EE")
    r.add_argument("spec", type=Path)
    r.add_argument("--events", type=Path, help="write job events here as JSON lines")
    r.add_argument(
        "--keep-jobdir", action="store_true", help="keep the job directory for debugging (it contains secrets)"
    )
    sub.add_parser("serve", help="take jobs from the queue (needs the backend and Valkey)")
    d = sub.add_parser("render", help="only render the EE directory (no secrets, no scope)")
    d.add_argument("spec", type=Path)
    d.add_argument("dir", type=Path)
    args = p.parse_args(argv)

    if args.cmd == "serve":
        from .serve import main as serve

        serve()
        return 0

    try:
        spec = parse_any(json.loads(args.spec.read_text()))
    except (SpecError, json.JSONDecodeError) as e:
        print(f"glodrik_worker: invalid job spec: {e}", file=sys.stderr)
        return 2

    if isinstance(spec, SyncSpec):
        if args.cmd == "render":
            print("glodrik_worker: render is for playbook jobs", file=sys.stderr)
            return 2
        synced = runner.run_sync(spec, keep_jobdir=args.keep_jobdir, stream=sys.stdout)
        print(
            f"glodrik_worker: sync {spec.job_id} {synced.status} commit={synced.revision} playbooks={synced.playbooks}",
            file=sys.stderr,
        )
        return synced.rc

    if isinstance(spec, InventorySyncSpec | LibraryImportSpec | LibrarySyncSpec):
        print(
            "glodrik_worker: inventory syncs and the Library's jobs are run by the worker service only", file=sys.stderr
        )
        return 2

    if args.cmd == "render":
        if spec.project_dir is None:
            print("glodrik_worker: render only works with local projects", file=sys.stderr)
            return 2
        jobdir.render_ee(spec, args.dir)
        return 0

    result = runner.run(spec, keep_jobdir=args.keep_jobdir, stream=sys.stdout)
    if args.events:
        with args.events.open("w") as f:
            for ev in result.events:
                f.write(json.dumps(ev) + "\n")
    print(
        f"glodrik_worker: job {spec.job_id} {result.status} rc={result.rc} ee={result.ee_digest}\n"
        f"glodrik_worker: scope {result.scope}, connections {result.broker_status.get('hosts')}",
        file=sys.stderr,
    )
    return result.rc


if __name__ == "__main__":
    sys.exit(main())
