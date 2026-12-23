#!/usr/bin/env python3
"""Fail closed when news queue status and logical lane drift apart."""
from __future__ import annotations

import sys
import time
from pathlib import Path

HERMES_HOME = Path('/home/fred9303/.hermes')
if str(HERMES_HOME) not in sys.path:
    sys.path.insert(0, str(HERMES_HOME))

import psycopg2

from libs.core.db_config import get_operational_db_config


ALLOWED = {
    "PENDING": {"LIVE"},
    "PROCESSING": {"LIVE", "RETRY"},
    "RETRY": {"RETRY"},
    "PARTIAL": {"REPAIR"},
    "COMPLETED": {"ARCHIVE"},
    "FAILED": {"RETRY", "ARCHIVE"},
    "FAILED_FINAL": {"ARCHIVE"},
}


rows = []
violations = []
for attempt in range(3):
    with psycopg2.connect(**get_operational_db_config()) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT status, queue_lane, count(*) FROM news_queue GROUP BY status, queue_lane")
            rows = cur.fetchall()
    violations = [row for row in rows if row[1] not in ALLOWED.get(row[0], set())]
    if not violations:
        break
    if attempt < 2:
        time.sleep(0.25)
if violations:
    print({"status": "FAIL", "violations": violations})
    sys.exit(1)
print({"status": "PASS", "groups": len(rows)})
