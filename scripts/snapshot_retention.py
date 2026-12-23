#!/usr/bin/env python3
"""Snapshot retention cleaner — evolution snapshot files."""

from __future__ import annotations

import shutil
import re
from datetime import datetime, timezone
from pathlib import Path

SNAPSHOT_ROOTS = [
    Path("/home/fred9303/.hermes/runtime/runtime"),
    Path("/home/fred9303/.hermes/runtime/jiwoo_hermes_bot"),
    Path("/home/fred9303/.hermes/runtime/jiwoo_investing_bot"),
    Path("/home/fred9303/.hermes/runtime/supervisor_bot"),
    Path("/home/fred9303/.hermes/runtime/hermes_gpt12_bot"),
]
RUN_ROOTS = [
    Path("/home/fred9303/.hermes/runtime/evolution_runs"),
    Path("/home/fred9303/.hermes/runtime/runtime/evolution_runs"),
]
KEEP_RECENT = 10
KEEP_DAYS = 30
PATTERN = "evolution_snapshot_*.json"


def _ts_from_name(name: str) -> datetime | None:
    try:
        match = re.search(r"(\d{8}_\d{6})", name)
        if match:
            return datetime.strptime(match.group(1), "%Y%m%d_%H%M%S").replace(tzinfo=timezone.utc)
        match = re.search(r"evolution-(\d{8}-\d{6})", name)
        if match:
            return datetime.strptime(match.group(1), "%Y%m%d-%H%M%S").replace(tzinfo=timezone.utc)
        return None
    except Exception:
        return None


def _collect() -> list[Path]:
    snaps: list[Path] = []
    for root in SNAPSHOT_ROOTS:
        if not root.exists():
            continue
        snaps.extend(root.glob(PATTERN))
        snaps.extend(root.glob(f"*/{PATTERN}"))
    # quarantine dirs
    q = Path("/home/fred9303/.hermes/runtime/quarantine")
    if q.exists():
        for d in q.glob("*/evolution_snapshot_*.json"):
            snaps.append(d)
    return sorted(set(snaps), key=lambda p: p.name)


def _collect_runs() -> list[Path]:
    runs: list[Path] = []
    for root in RUN_ROOTS:
        if root.exists():
            runs.extend(p for p in root.iterdir() if p.is_dir() and _ts_from_name(p.name))
    return sorted(set(runs), key=lambda p: p.name)


def clean(dry_run: bool = False) -> None:
    snaps = _collect()
    cutoff = datetime.now(timezone.utc)
    kept = snaps[-KEEP_RECENT:] if snaps else []
    to_delete = [s for s in snaps if s not in kept and _ts_from_name(s.name) is not None and (cutoff - _ts_from_name(s.name)).days > KEEP_DAYS]
    for s in to_delete:
        if dry_run:
            print(f"[dry-run] 삭제 대상: {s}")
            continue
        try:
            s.unlink()
            print(f"[retention] 삭제: {s}")
        except OSError:
            pass
    if dry_run:
        print(f"[dry-run] snapshot 보존: {len(kept)} / 후보 삭제: {len(to_delete)}")

    cutoff = datetime.now(timezone.utc)
    for run in _collect_runs():
        ts = _ts_from_name(run.name)
        if ts is None or (cutoff - ts).days <= KEEP_DAYS:
            continue
        if dry_run:
            print(f"[dry-run] run 삭제 대상: {run}")
            continue
        try:
            shutil.rmtree(run)
            print(f"[retention] run 삭제: {run}")
        except OSError:
            pass


def main() -> int:
    import sys
    _args = sys.argv[1:]
    _usage = "사용법: snapshot_retention.py [--dry-run]  (무인자=실제 정리, --dry-run 단독=미리보기)"
    if _args in (["-h"], ["--help"]):
        print(_usage); return 0
    if _args not in ([], ["--dry-run"]):
        print(_usage, file=sys.stderr); return 2
    dry_run = _args == ["--dry-run"]
    clean(dry_run=dry_run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
