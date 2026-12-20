"""Explicit, bounded, ordered replay of canonical JSONL into operational DB.

No scheduler and no automatic historical backfill. A changed/truncated source
fails closed. Use an archived immutable source before compacting a live ledger.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
from pathlib import Path

from scripts.execution_ledger_postgres import mirror_snapshot


def protect_source(path):
    """Persist a compaction veto before consuming this source, even on failure.

    Shared source lock serializes against compact_ledger's exclusive lock.
    The marker deliberately survives DB outages and process exits.
    """
    path = Path(path).resolve(strict=True)
    marker = path.with_name(path.name + ".replay-protected")
    with path.open("rb") as stream:
        fcntl.flock(stream, fcntl.LOCK_SH)
        with marker.open("a") as guard:
            guard.flush()
            os.fsync(guard.fileno())
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)


def read_batch(path, checkpoint, kind, limit):
    """Verify consumed bytes, derive per-job sequence, then read complete lines."""
    if limit <= 0 or limit > 1000:
        raise ValueError("limit must be between 1 and 1000")
    counts, rows = {}, []
    digest = hashlib.sha256()
    offset = checkpoint[2] if checkpoint else 0
    with Path(path).open("rb") as stream:
        fcntl.flock(stream, fcntl.LOCK_SH)
        stat = os.fstat(stream.fileno())
        identity = (stat.st_dev, stat.st_ino)
        if checkpoint and (identity != tuple(checkpoint[:2]) or stat.st_size < offset):
            raise ValueError("source_replaced_or_truncated")
        while stream.tell() < offset:
            line = stream.readline()
            if not line.endswith(b"\n") or stream.tell() > offset:
                raise ValueError("invalid_checkpoint_boundary")
            digest.update(line)
            row = json.loads(line)
            if row.get("kind") == kind:
                jid = row["job_id"]
                counts[jid] = counts.get(jid, 0) + 1
        if checkpoint and digest.hexdigest() != checkpoint[3]:
            raise ValueError("source_prefix_changed")
        consumed = 0
        end = offset
        for _ in range(limit):
            line = stream.readline()
            if not line or not line.endswith(b"\n"):
                break
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError("ledger row must be an object")
            digest.update(line)
            consumed += 1
            end = stream.tell()
            if row.get("kind") == kind:
                jid = row["job_id"]
                counts[jid] = counts.get(jid, 0) + 1
                rows.append((row, counts[jid]))
    return rows, (*identity, end, digest.hexdigest()), consumed


def replay_batch(path, *, kind="chart_multitimeframe", limit=1000, connection=None):
    import psycopg2
    from libs.core.db_config import get_operational_db_config
    path = Path(path).resolve(strict=True)
    protect_source(path)
    owns = connection is None
    connection = connection or psycopg2.connect(
        **get_operational_db_config(), connect_timeout=3,
        options="-c statement_timeout=3000 -c lock_timeout=2000",
    )
    try:
        with connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 1))", (str(path),))
                cursor.execute(
                    "SELECT device,inode,byte_offset,prefix_sha256,kind "
                    "FROM execution_replay_cursors WHERE source_path=%s FOR UPDATE", (str(path),),
                )
                checkpoint = cursor.fetchone()
                if checkpoint and checkpoint[4] != kind:
                    raise ValueError("source_kind_changed")
                rows, position, consumed = read_batch(path, checkpoint, kind, limit)
                for row, sequence in rows:
                    mirror_snapshot(row, connection=connection, source_sequence=sequence)
                cursor.execute(
                    "INSERT INTO execution_replay_cursors "
                    "(source_path,device,inode,byte_offset,prefix_sha256,kind) VALUES (%s,%s,%s,%s,%s,%s) "
                    "ON CONFLICT(source_path) DO UPDATE SET byte_offset=EXCLUDED.byte_offset, "
                    "prefix_sha256=EXCLUDED.prefix_sha256, updated_at=now()",
                    (str(path), *position, kind),
                )
        return {"consumed_lines": consumed, "selected_events": len(rows), "byte_offset": position[2]}
    finally:
        if owns:
            connection.close()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=1000)
    parser.add_argument("--apply", action="store_true", help="required to write DB")
    args = parser.parse_args()
    if not args.apply:
        parser.error("explicit --apply is required; historical backfill needs approval")
    print(json.dumps(replay_batch(args.path, limit=args.limit)))
