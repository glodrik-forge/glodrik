"""Worker command line.

    python -m sindri_worker run SPEC.json [--events FILE] [--keep-jobdir]
    python -m sindri_worker render SPEC.json DIR
    python -m sindri_worker serve

`run` is the worker without a queue: it works out the job's scope, starts
the job's broker and EE in one pod, writes the job events as JSON lines and
removes everything again. Its exit code is the playbook's. `render` only
writes the EE directory, for debugging.

Settings: SINDRI_DEV_CA (CA key that signs gateway certificates),
SINDRI_BROKER_IMAGE, SINDRI_JOB_ROOT, SINDRI_PODMAN, SINDRI_EE_UID.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import jobdir, runner
from .spec import SpecError, parse


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="sindri_worker")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run a job spec in its EE")
    r.add_argument("spec", type=Path)
    r.add_argument("--events", type=Path, help="write job events here as JSON lines")
    r.add_argument("--keep-jobdir", action="store_true",
                   help="keep the job directory for debugging (it contains secrets)")
    sub.add_parser("serve", help="take jobs from the queue (needs the API and Valkey)")
    d = sub.add_parser("render", help="only render the EE directory (no secrets, no scope)")
    d.add_argument("spec", type=Path)
    d.add_argument("dir", type=Path)
    args = p.parse_args(argv)

    if args.cmd == "serve":
        from .serve import main as serve
        serve()
        return 0

    try:
        spec = parse(json.loads(args.spec.read_text()))
    except (SpecError, json.JSONDecodeError) as e:
        print(f"sindri_worker: invalid job spec: {e}", file=sys.stderr)
        return 2

    if args.cmd == "render":
        jobdir.render_ee(spec, args.dir)
        return 0

    result = runner.run(spec, keep_jobdir=args.keep_jobdir, stream=sys.stdout)
    if args.events:
        with args.events.open("w") as f:
            for ev in result.events:
                f.write(json.dumps(ev) + "\n")
    print(f"sindri_worker: job {spec.job_id} {result.status} rc={result.rc} ee={result.ee_digest}\n"
          f"sindri_worker: scope {result.scope}, connections {result.broker_status.get('hosts')}",
          file=sys.stderr)
    return result.rc


if __name__ == "__main__":
    sys.exit(main())
