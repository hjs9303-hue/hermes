#!/usr/bin/env python3
"""
source_chunks의 source_path를 message_id + timestamp로 특정된 정상 경로로 표준화한다.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

import psycopg2

HERMES_HOME = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(HERMES_HOME))

from libs.core.db_config import get_knowledge_db_config  # noqa: E402

DB_CONFIG = {
    "host": get_knowledge_db_config()["host"],
    "port": int(get_knowledge_db_config()["port"]),
    "dbname": get_knowledge_db_config()["dbname"],
    "user": get_knowledge_db_config()["user"],
    "password": get_knowledge_db_config()["password"],
}
sys.path.insert(0, str(HERMES_HOME / 'scripts/knowledge_base'))
from save_to_5435 import save_concept, get_connection  # noqa: E402

try:
    from canonical_paths import get_nas_root  # noqa: E402
    NAS_ROOT = get_nas_root()
except Exception:
    NAS_ROOT = None


def resolve_source_path(message_id: str, timestamp: str | None = None) -> str | None:
    """message_id와 timestamp로 NAS 원본 파일 경로를 특정한다.

    동일 message_id가 여러 채널에서 중복 사용될 수 있으므로,
    timestamp의 날짜가 일치하는 채널을 우선한다.
    """
    if not NAS_ROOT:
        return None
    candidates: list[tuple[str, str, str | None]] = []
    for channel_dir in NAS_ROOT.iterdir():
        html = channel_dir / "messages.html"
        if not html.exists():
            continue
        try:
            content = html.read_text(errors="ignore")
        except Exception:
            continue
        if f'id="{message_id}"' not in content:
            continue
        date = None
        if timestamp:
            m = re.search(r"\d{4}-\d{2}-\d{2}", timestamp)
            if m:
                date = m.group(0)
        candidates.append((channel_dir.name, str(html), date))
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0][1]
    dated = [c for c in candidates if c[2]]
    if dated:
        return dated[0][1]
    return candidates[0][1]


def normalize_concept(concept_id: str) -> dict:
    conn = get_connection()
    conn.autocommit = False
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT source_chunks, evidence FROM concepts WHERE concept_id = %s",
                (concept_id,),
            )
            row = cur.fetchone()
            if not row:
                return {"status": "skip", "reason": "not found"}
            source_chunks, evidence = row
            updated = False
            new_chunks = []
            for chunk in source_chunks:
                if chunk.get("source_path"):
                    new_chunks.append(chunk)
                    continue
                msg_id = chunk.get("message_id")
                ts = None
                if evidence:
                    ts = (
                        evidence.get("created_at")
                        or evidence.get("chart_timestamp")
                        or chunk.get("datetime")
                    )
                path = resolve_source_path(msg_id, ts)
                if path:
                    chunk["source_path"] = path
                    updated = True
                new_chunks.append(chunk)
            if updated:
                concept = {
                    "concept_id": concept_id,
                    "source_chunks": new_chunks,
                }
                save_concept(concept)
                conn.commit()
                return {"status": "updated", "path": path}
            return {"status": "noop", "reason": "already have source_path"}
    except Exception as exc:
        conn.rollback()
        return {"status": "error", "error": str(exc)}
    finally:
        conn.close()


def main() -> None:
    target_ids = sys.argv[1:] or [
        "T-20260113-001",
        "T-20260108-001",
        "T-20260111-001",
        "CASE-10April2026-차분-비트코인-548",
        "CASE-10April2026-차분-비트코인-643",
    ]
    for cid in target_ids:
        res = normalize_concept(cid)
        print(f"{cid}: {res}")


if __name__ == '__main__':
    main()
