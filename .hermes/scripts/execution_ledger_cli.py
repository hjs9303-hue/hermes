#!/usr/bin/env python3
"""Small shell-friendly adapter for the execution ledger."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone, timedelta

from scripts.execution_ledger import create_job, source_hash, transition, latest_jobs


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)

    create = sub.add_parser("create")
    create.add_argument("--kind", required=True)
    create.add_argument("--key", required=True)
    create.add_argument("--owner", required=True)
    create.add_argument("--source", default="")

    move = sub.add_parser("transition")
    move.add_argument("--job-id", required=True)
    move.add_argument("--state", required=True)
    move.add_argument("--failure-class")
    move.add_argument("--detail")
    move.add_argument("--evidence-path")

    expire = sub.add_parser("expire-retryable")
    expire.add_argument("--max-age-days", type=int, default=3,
                         help="Cancel RETRYABLE jobs older than N days (default: 3)")
    expire.add_argument("--dry-run", action="store_true",
                         help="Print what would be expired without changing state")

    sub.add_parser("stats")

    args = parser.parse_args()
    if args.command == "create":
        job = create_job(
            args.kind,
            args.key,
            owner=args.owner,
            source_hash=source_hash(args.source or args.key),
        )
        print(job["job_id"])
        return 0

    if args.command == "stats":
        jobs = latest_jobs()
        by_state: dict[str, int] = {}
        for j in jobs.values():
            s = j.get("state", "UNKNOWN")
            by_state[s] = by_state.get(s, 0) + 1
        print(f"total={len(jobs)}", " ".join(f"{k}={v}" for k, v in sorted(by_state.items())))
        return 0

    if args.command == "expire-retryable":
        cutoff = datetime.now(timezone.utc) - timedelta(days=args.max_age_days)
        jobs = latest_jobs()
        expired_count = 0
        for j in jobs.values():
            if j.get("state") != "RETRYABLE":
                continue
            occurred = j.get("occurred_at", "")
            try:
                ts = datetime.fromisoformat(occurred.replace("Z", "+00:00"))
            except (ValueError, AttributeError):
                continue
            if ts < cutoff:
                if args.dry_run:
                    print(f"[DRY-RUN] would cancel {j['job_id']} (age={datetime.now(timezone.utc)-ts})")
                else:
                    transition(j["job_id"], "CANCELLED",
                               failure_class="retryable_expired",
                               detail=f"auto-expired after {args.max_age_days}d")
                expired_count += 1
        print(f"expired={expired_count} (dry_run={args.dry_run})" if hasattr(args, 'dry_run') else f"expired={expired_count}")
        return 0

    transition(args.job_id, args.state, evidence_path=args.evidence_path,
               failure_class=args.failure_class, detail=args.detail)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
