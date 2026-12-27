#!/usr/bin/env python3
"""Write a small, live, machine-readable snapshot for the next Hermes session.

This complements the human-maintained SESSION_RESUME.md.  It contains only
current operational facts and never secrets or conversation contents.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import psycopg2

import sys as _sys_lb  # LIBS_SYSPATH_V1
_HERMES_ROOT = str(Path(__file__).resolve().parents[1])
if os.getenv('LIBS_SYSPATH_V1', '1') != '0' and _HERMES_ROOT not in _sys_lb.path:
    _sys_lb.path.insert(0, _HERMES_ROOT)
from libs.core.db_config import get_knowledge_db_config, get_operational_db_config

try:
    from scripts.gateway_topology import CANONICAL_GATEWAY_UNIT
except ModuleNotFoundError:
    from gateway_topology import CANONICAL_GATEWAY_UNIT

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "runtime" / "continuity" / "runtime_snapshot.json"

UNITS = [
    "hermes-llm-proxy.service",
    "bot-worker.service",
    "hermes-news-collector.service",
    "hermes-pipeline-meta-loop.service",
    CANONICAL_GATEWAY_UNIT,
]


def _unit_status(unit: str) -> dict[str, str]:
    try:
        p = subprocess.run(
            ["systemctl", "--user", "show", unit, "-p", "ActiveState", "-p", "SubState", "-p", "Result"],
            capture_output=True, text=True, timeout=5,
        )
        result = {}
        for line in p.stdout.splitlines():
            if "=" in line:
                key, value = line.split("=", 1)
                result[key] = value
        if p.returncode != 0:
            result["error"] = p.stderr.strip()[-200:]
        return result
    except Exception as exc:
        return {"error": str(exc)}


def _query_db(config: dict, queries: dict[str, str]) -> dict[str, object]:
    try:
        with psycopg2.connect(connect_timeout=4, **config) as conn:
            with conn.cursor() as cur:
                output = {}
                for name, query in queries.items():
                    cur.execute(query)
                    row = cur.fetchone()
                    output[name] = row[0] if row else None
                return output
    except Exception as exc:
        return {"error": str(exc)[:240]}


def build_snapshot() -> dict:
    op = get_operational_db_config()
    knowledge = get_knowledge_db_config()
    operational = _query_db(op, {
        "raw_news_total": "SELECT COUNT(*) FROM raw_news",
        "latest_ingested_news": "SELECT COALESCE((SELECT MAX(ingested_at) FROM raw_messages), (SELECT MAX(collected_at) FROM raw_news))",
        "queue_pending": "SELECT COUNT(*) FROM news_queue WHERE status IN ('PENDING','RETRY','PROCESSING')",
        "queue_pending_only": "SELECT COUNT(*) FROM news_queue WHERE status='PENDING'",
        "queue_retry": "SELECT COUNT(*) FROM news_queue WHERE status='RETRY'",
        "queue_processing": "SELECT COUNT(*) FROM news_queue WHERE status='PROCESSING'",
        "queue_failed": "SELECT COUNT(*) FROM news_queue WHERE status IN ('FAILED','FAILED_FINAL')",
        "queue_failed_retryable": "SELECT COUNT(*) FROM news_queue WHERE status='FAILED'",
        "queue_failed_final": "SELECT COUNT(*) FROM news_queue WHERE status='FAILED_FINAL'",
        "queue_oldest_pending": "SELECT MIN(created_at) FROM news_queue WHERE status IN ('PENDING','RETRY','PROCESSING')",
        "queue_latest_processed": "SELECT MAX(processed_at) FROM news_queue WHERE processed_at IS NOT NULL",
        "events_total": "SELECT COUNT(*) FROM events",
        "entity_links_total": "SELECT COUNT(*) FROM news_event_entity_links",
        "noise_links_remaining": """SELECT COUNT(*) FROM news_event_entity_links l
            JOIN news_entity_noise_candidates n ON n.alias_key=l.alias_key
            WHERE n.status='removed'""",
    })
    graph = _query_db(knowledge, {
        "concepts_total": "SELECT COUNT(*) FROM concepts",
        "objects_total": "SELECT COUNT(*) FROM knowledge_objects",
        "relations_total": "SELECT COUNT(*) FROM relations",
    })
    return {
        "schema": "hermes.runtime-snapshot.v1",
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "root": str(ROOT),
        "services": {unit: _unit_status(unit) for unit in UNITS},
        "news_pipeline": operational,
        "knowledge_graph": graph,
        "resume_instruction": "이 파일은 현재 운영 사실이다. 오래된 SESSION_RESUME 서술보다 우선 확인한다.",
    }


def write_snapshot(snapshot: dict) -> Path:
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=".runtime-snapshot.", suffix=".tmp", dir=TARGET.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(snapshot, handle, ensure_ascii=False, indent=2, default=str)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, TARGET)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)
    return TARGET


if __name__ == "__main__":
    print(write_snapshot(build_snapshot()))
