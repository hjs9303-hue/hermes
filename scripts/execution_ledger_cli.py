#!/usr/bin/env python3
"""execution_ledger_cli.py — CLI wrapper for execution_ledger (create/transition).

Referenced by nas_backup_3day.sh. Restored 2026-12-27 (factory check #134)
after the l4 cleanup removed scripts the backup script needs.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import execution_ledger as _el


def main(argv):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("create")
    c.add_argument("--kind", required=True)
    c.add_argument("--key", required=True)
    c.add_argument("--owner", required=True)
    c.add_argument("--source", default=None)

    t = sub.add_parser("transition")
    t.add_argument("--job-id", required=True)
    t.add_argument("--state", required=True)
    t.add_argument("--evidence-path", default=None)
    t.add_argument("--failure-class", default=None)
    t.add_argument("--detail", default=None)

    a = ap.parse_args(argv)
    if a.cmd == "create":
        job = _el.create_job(a.kind, a.key, owner=a.owner,
                             source_hash=_el.source_hash(a.source) if a.source else None)
        print(job.get("job_id", ""))
        return 0
    if a.cmd == "transition":
        job = _el.transition(a.job_id, a.state, evidence_path=a.evidence_path,
                             failure_class=a.failure_class, detail=a.detail)
        print(json.dumps(job, ensure_ascii=False))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
