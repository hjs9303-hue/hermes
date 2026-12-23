#!/usr/bin/env python3
"""
5435 processing_queue 소비자.
task_type='decision_outcome'인 pending 작업 1건을 가져와
decision_outcome_writer.evaluate_and_record(target_id)를 호출하고
큐 상태를 completed/failed/RETRY로 갱신한다.
"""
from __future__ import annotations

import logging
import os
import sys
import time
from pathlib import Path

import psycopg2

HERMES_HOME = Path(__file__).resolve().parents[1]
sys_path = str(HERMES_HOME)
if sys_path not in os.sys.path:
    os.sys.path.insert(0, sys_path)

from libs.core.db_config import get_knowledge_db_config  # noqa: E402
from scripts.investment.decision_outcome_writer import evaluate_and_record  # noqa: E402
from scripts.investment.investment_replay_bridge import save_decision_replay  # noqa: E402

DB_CONFIG = {
    "host": get_knowledge_db_config()["host"],
    "port": int(get_knowledge_db_config()["port"]),
    "dbname": get_knowledge_db_config()["dbname"],
    "user": get_knowledge_db_config()["user"],
    "password": get_knowledge_db_config()["password"],
}

logger = logging.getLogger("decision_outcome_consumer")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
MAX_RETRY_ATTEMPTS = int(os.environ.get("DECISION_OUTCOME_MAX_RETRY", "10"))
MAX_ATTEMPTS_HARD = int(os.environ.get("DECISION_OUTCOME_MAX_RETRY_HARD", "20"))
PENDING_RETRY = "pending"
STATUS_FAILED = "failed"


def _claim_one(conn):
    """pending 1건을 processing으로 전환하고 반환."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, task_type, target_id FROM processing_queue
            WHERE status='pending'
              AND task_type='decision_outcome'
              AND attempts < %s
            ORDER BY created_at ASC
            LIMIT 1
            FOR UPDATE SKIP LOCKED
            """,
            (MAX_ATTEMPTS_HARD,),
        )
        row = cur.fetchone()
        if row:
            cur.execute(
                """
                UPDATE processing_queue
                SET status='processing'
                WHERE id=%s
                RETURNING id, task_type, target_id
                """,
                (row[0],),
            )
            return cur.fetchone()
        return None


def _complete_queue(conn, qid: int, status: str = "completed", error: str | None = None):
    with conn.cursor() as cur:
        if status == STATUS_FAILED:
            cur.execute(
                """
                UPDATE processing_queue
                SET status='failed', last_error=%(err)s
                WHERE id=%(qid)s
                """,
                {"err": error, "qid": qid},
            )
        elif status == PENDING_RETRY:
            cur.execute(
                """
                UPDATE processing_queue
                SET status=%(status)s, attempts=attempts+1, last_error=%(err)s
                WHERE id=%(qid)s
                """,
                {"err": error, "qid": qid, "status": PENDING_RETRY},
            )
            if error == "max_attempts_reached_no_outcome":
                cur.execute(
                    """
                    UPDATE processing_queue
                    SET status='failed', last_error='max_attempts_reached_no_outcome'
                    WHERE id=%(qid)s
                    """,
                    {"qid": qid},
                )
        elif status == "completed":
            cur.execute(
                """
                UPDATE processing_queue
                SET status='completed', attempts=attempts+1
                WHERE id=%(qid)s
                """,
                {"qid": qid},
            )


def _existing_outcome_id(conn, decision_id: int) -> int | None:
    """Find the idempotent outcome produced by an earlier consumer run."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id FROM signal_outcome WHERE source_key=%s ORDER BY id DESC LIMIT 1",
            (f"decision_log:{decision_id}",),
        )
        row = cur.fetchone()
    return int(row[0]) if row else None


def _save_replay_or_raise(decision_id: int, outcome_id: int) -> str:
    replay_id = save_decision_replay(decision_id, outcome_id, verdict="평가완료", reason="")
    if not replay_id:
        raise RuntimeError(f"replay_not_saved: decision_id={decision_id} outcome_id={outcome_id}")
    return replay_id


def run_once() -> dict:
    with psycopg2.connect(**DB_CONFIG) as conn:
        conn.autocommit = False
        item = _claim_one(conn)
        if not item:
            conn.commit()
            return {"status": "idle", "processed": 0}

        qid = item[0]
        target_id = item[2]
        logger.info("Claimed queue id=%s target_id=%s", qid, target_id)

        try:
            result = evaluate_and_record(int(target_id))
            if result and result.get("outcome_id"):
                replay_id = _save_replay_or_raise(int(target_id), int(result["outcome_id"]))
                _complete_queue(conn, qid, status="completed")
                conn.commit()
                logger.info(
                    "Completed queue id=%s outcome_id=%s ticker=%s replay=%s",
                    qid,
                    result.get("outcome_id"),
                    result.get("ticker"),
                    replay_id or "none",
                )
                return {"status": "completed", "qid": qid, "outcome_id": result.get("outcome_id"), "replay_id": replay_id}
            elif result and result.get("status") == "pending_evaluation":
                _complete_queue(conn, qid, status=PENDING_RETRY, error=result.get("reason", "pending_evaluation"))
                conn.commit()
                logger.warning(
                    "Deferred decision_id=%s: %s",
                    target_id,
                    result.get("reason"),
                )
                return {"status": "deferred", "qid": qid}
            else:
                _complete_queue(conn, qid, status=PENDING_RETRY, error="no outcome produced")
                conn.commit()
                logger.warning("No outcome produced for decision_id=%s", target_id)
                return {"status": "no_outcome", "qid": qid}
        except psycopg2.IntegrityError as exc:
            conn.rollback()
            logger.warning("decision_id=%s duplicate/conflict: %s", target_id, exc)
            with psycopg2.connect(**DB_CONFIG) as conn2:
                existing_outcome_id = _existing_outcome_id(conn2, int(target_id))
                if existing_outcome_id is None:
                    _complete_queue(conn2, qid, status=PENDING_RETRY, error="duplicate_without_outcome")
                    conn2.commit()
                    return {"status": "duplicate_missing_outcome", "qid": qid}
                replay_id = _save_replay_or_raise(int(target_id), existing_outcome_id)
                _complete_queue(conn2, qid, status="completed")
                conn2.commit()
            logger.info("Recovered duplicate queue id=%s outcome_id=%s replay=%s", qid, existing_outcome_id, replay_id)
            return {"status": "duplicate_replayed", "qid": qid, "outcome_id": existing_outcome_id, "replay_id": replay_id}
        except Exception as exc:
            conn.rollback()
            logger.exception("decision_id=%s evaluation failed: %s", target_id, exc)
            with psycopg2.connect(**DB_CONFIG) as conn2:
                _complete_queue(conn2, qid, status=PENDING_RETRY, error=str(exc))
                conn2.commit()
            return {"status": "error", "qid": qid, "error": str(exc)}


def main():
    interval = int(os.environ.get("DECISION_OUTCOME_INTERVAL_SEC", "30"))
    logger.info(
        "Starting decision-outcome consumer, interval=%ss, db=%s:%s/%s",
        interval,
        DB_CONFIG["host"],
        DB_CONFIG["port"],
        DB_CONFIG["dbname"],
    )
    while True:
        try:
            res = run_once()
            if res.get("status") in ("idle", "deferred", "no_outcome", "error", "duplicate_ok", "completed"):
                time.sleep(interval)
        except KeyboardInterrupt:
            break
        except Exception as exc:
            logger.exception("consumer loop error: %s", exc)
            time.sleep(interval)


if __name__ == "__main__":
    main()
