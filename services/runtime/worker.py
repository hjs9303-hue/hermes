import os
import sys
import time
import json
import hashlib
import logging
import asyncio
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from pathlib import Path

# Logging setup
LOG_DIR = "/home/fred9303/.hermes/logs"
os.makedirs(LOG_DIR, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[
        logging.FileHandler(f"{LOG_DIR}/worker.log"),
        logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger("worker")

# Project root
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, PROJECT_ROOT)
sys.path.insert(0, os.path.join(PROJECT_ROOT, "libs"))
sys.path.insert(0, os.path.join(PROJECT_ROOT, "governance"))

# Set DATABASE_URL from the worker's explicit ownership before importing
# consumers that can lazily create a SQLAlchemy session.
# 5434: 운영 데이터 (telegram_messages, raw_messages, processing_queue 등)
# 5435: 지식 정본 (concepts, knowledge_objects, relations)
# 주의: DATABASE_URL은 5434만 가리킴. 5435는 get_knowledge_db_config()로 별도 획득.
from libs.core.db_config import get_operational_database_url
os.environ["DATABASE_URL"] = get_operational_database_url()
print("[boot] DATABASE_URL set from canonical config: 5434 operational DB")

from libs.core.database import db_session
from libs.core.notification import send_message_safe, _get_home_chat_id
from libs.core.event_ledger import record_event
from libs.core.failure_guard import FailureGuard
from sqlalchemy import text


# ── TQQQ price update ──────────────────────────────────────────────
async def _fetch_tqqq_price() -> Decimal | None:
    """Fetch latest TQQQ price via realtime hub."""
    try:
        from realtime.hub import get_price
    except Exception:
        return None
    price = get_price("TQQQ")
    if price is not None:
        try:
            return Decimal(str(price))
        except Exception:
            return None
    return None


_fetch_fail_count = 0
_fetch_fail_window_start = None


def _fetch_and_update_sync() -> tuple[Decimal | None, datetime]:
    """Fetch latest TQQQ price and update portfolio/vr_state timestamps."""
    global _fetch_fail_count, _fetch_fail_window_start
    price = asyncio.run(_fetch_tqqq_price())
    if price is None:
        _fetch_fail_count += 1
        if _fetch_fail_count >= 10:
            logger.warning("TQQQ fetch failed %s times in a row; suppressing stack traces until success", _fetch_fail_count)
    else:
        _fetch_fail_count = 0
        _fetch_fail_window_start = None
    ts = datetime.now(timezone.utc)
    with db_session() as session:
        session.execute(
            text("UPDATE portfolios SET updated_at=:ts WHERE id=1"),
            {"ts": ts.isoformat()},
        )
        session.execute(
            text("UPDATE vr_states SET updated_at=:ts WHERE id=1"),
            {"ts": ts.isoformat()},
        )
        session.commit()
    logger.info(f"Updated portfolios/vr_states timestamp to {ts.isoformat()} (TQQQ price={price})")
    return price, ts

# ── Telegram send target resolution ───────────────────────────────
def resolve_target_chat_id(raw_message: dict) -> str | None:
    """Determine the Telegram chat_id for a raw_message.

    Priority:
    1. raw_messages.channel_id when it is a valid Telegram chat_id
    2. Operational default from notification.py (TELEGRAM_HOME_CHANNEL)

    Returns a string chat_id, or None if no valid target can be resolved.
    Caller must handle None as 'no valid target'.
    """
    channel_id = raw_message.get("channel_id")
    if channel_id is not None and str(channel_id).strip() not in ("", "0", "None"):
        return str(channel_id)
    return _get_home_chat_id()


# ── processing_queue worker ───────────────────────────────────────
_STALE_PROCESSING_SECONDS = 300
_MAX_SEND_ATTEMPTS = 5
_failure_guard = FailureGuard("bot-worker")



def _recover_stale_processing(session) -> int:
    """Reset long-running 'processing' items back to 'pending'."""
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=_STALE_PROCESSING_SECONDS)
    result = session.execute(
        text("""
            UPDATE processing_queue
            SET status='pending', attempts=attempts+1, last_error=:stale, failed_at=now()
            WHERE status='processing'
              AND attempted_at < :cutoff
        """),
        {"stale": "recovered from stale processing", "cutoff": cutoff.isoformat()}
    )
    return result.rowcount


def _claim_pending_items(session, limit: int = 10):
    """Atomically claim pending items by flipping them to processing.

    Returns list of (queue_id, task_type, target_id) or empty list.
    """
    result = session.execute(
        text("""
            UPDATE processing_queue
            SET status='processing', attempted_at=now()
            WHERE id IN (
                SELECT id FROM processing_queue
                WHERE status='pending'
                ORDER BY queued_at ASC
                LIMIT :limit
                FOR UPDATE SKIP LOCKED
            )
            RETURNING id, task_type, target_id
        """),
        {"limit": limit}
    )
    return result.fetchall()


def _process_one(session, qid: int, task_type: str, target_id: int) -> None:
    """Process a single claimed queue item by task_type."""
    if task_type == "raw_message" or task_type is None:
        record_event(
            "queue.claimed",
            source="services/runtime/worker.py",
            actor="bot-worker",
            correlation_id=f"processing_queue:{qid}",
            data={"queue_id": qid, "task_type": task_type or "raw_message", "target_id": target_id},
        )
        _process_raw_message(session, qid, target_id)
    else:
        logger.info(f"Skipping queue id={qid} task_type={task_type} target_id={target_id}; handled by dedicated consumer")
        session.execute(
            text("UPDATE processing_queue SET status='pending', last_error=:err WHERE id=:qid"),
            {"err": f"skipped by worker: {task_type}", "qid": qid},
        )


def _process_raw_message(session, qid: int, raw_id: int) -> None:
    """Process raw_messages send task."""
    raw_res = session.execute(
        text("SELECT content, channel_id FROM raw_messages WHERE id = :rid"),
        {"rid": raw_id}
    )
    raw_row = raw_res.fetchone()
    if not raw_row:
        session.execute(
            text("UPDATE processing_queue SET status='failed', last_error=:err, failed_at=now() WHERE id=:qid"),
            {"err": "raw_messages not found", "qid": qid}
        )
        return

    raw_content = raw_row[0]
    raw_channel_id = raw_row[1]
    raw_message = {"content": raw_content, "channel_id": raw_channel_id}

    chat_id = resolve_target_chat_id(raw_message)
    if not chat_id:
        session.execute(
            text("UPDATE processing_queue SET status='failed', last_error=:err, failed_at=now() WHERE id=:qid"),
            {"err": "no valid chat_id", "qid": qid}
        )
        return

    sent = send_message_safe(chat_id, raw_content or "")
    if sent:
        session.execute(
            text("UPDATE processing_queue SET status='completed', finished_at=now() WHERE id=:qid"),
            {"qid": qid}
        )
        record_event(
            "queue.completed",
            source="services/runtime/worker.py",
            actor="bot-worker",
            correlation_id=f"processing_queue:{qid}",
            data={"queue_id": qid, "target_id": raw_id, "result": "telegram_sent"},
        )
    else:
        session.execute(
            text("""
                UPDATE processing_queue
                SET status='pending', attempts=attempts+1, last_error=:err, failed_at=now()
                WHERE id=:qid
            """),
            {"err": "telegram send failed", "qid": qid}
        )
        # check max attempts and move to dead_letter if exceeded
        row = session.execute(
            text("SELECT attempts FROM processing_queue WHERE id=:qid"),
            {"qid": qid}
        ).fetchone()
        if row and row[0] is not None and row[0] >= _MAX_SEND_ATTEMPTS:
            session.execute(
                text("UPDATE processing_queue SET status='dead_letter', last_error=:err, failed_at=now() WHERE id=:qid"),
                {"err": f"dead_letter: telegram send failed after {_MAX_SEND_ATTEMPTS} attempts", "qid": qid}
            )
            record_event(
                "queue.dead_lettered",
                source="services/runtime/worker.py",
                actor="bot-worker",
                correlation_id=f"processing_queue:{qid}",
                data={"queue_id": qid, "target_id": raw_id, "attempts": row[0] if row else None},
            )





def _process_queue_sync():
    """Synchronous function to process items from processing_queue."""
    with db_session() as session:
        recovered = _recover_stale_processing(session)
        if recovered:
            logger.info(f"Recovered {recovered} stale processing items")

        claimed = _claim_pending_items(session, limit=10)
        if not claimed:
            return 0

        for qid, task_type, target_id in claimed:
            try:
                _process_one(session, qid, task_type, target_id)
            except Exception as e:
                logger.exception(f"Queue item {qid} processing error: {e}")
                session.execute(
                    text("""
                        UPDATE processing_queue
                        SET status='pending', attempts=attempts+1, last_error=:err, failed_at=now()
                        WHERE id=:qid
                    """),
                    {"err": str(e), "qid": qid}
                )
                # enforce max attempts after unexpected errors too
                row = session.execute(
                    text("SELECT attempts FROM processing_queue WHERE id=:qid"),
                    {"qid": qid}
                ).fetchone()
                if row and row[0] is not None and row[0] >= _MAX_SEND_ATTEMPTS:
                    session.execute(
                        text("UPDATE processing_queue SET status='dead_letter', last_error=:err, failed_at=now() WHERE id=:qid"),
                        {"err": f"dead_letter: processing error after {_MAX_SEND_ATTEMPTS} attempts", "qid": qid}
                    )
                    record_event(
                        "queue.failed",
                        source="services/runtime/worker.py",
                        actor="bot-worker",
                        correlation_id=f"processing_queue:{qid}",
                        data={"queue_id": qid, "error_type": type(e).__name__, "attempts": row[0] if row else None},
                    )
        session.commit()
        logger.info(f"Processed {len(claimed)} items from processing_queue")
        return len(claimed)

# ── Main loop ──────────────────────────────────────────────────────

async def worker_loop():
    """Main asynchronous worker loop."""
    while True:
        try:
            processed = _process_queue_sync()
            price, ts = await asyncio.to_thread(_fetch_and_update_sync)
            logger.info(f"Fetched latest TQQQ price: {price} at {ts.isoformat()}")
            record_event(
                "worker.heartbeat",
                source="services/runtime/worker.py",
                actor="bot-worker",
                data={"business_probe": True, "queue_processed": processed, "price_available": price is not None},
            )
            _failure_guard.record_success(context={"queue_processed": processed, "price_available": price is not None})
        except Exception as e:
            state = _failure_guard.record_failure(e, context={"phase": "worker_iteration"})
            record_event(
                "worker.failure",
                source="services/runtime/worker.py",
                actor="bot-worker",
                data={
                    "error_type": type(e).__name__,
                    "signature": state.get("last_signature"),
                    "consecutive_failures": state.get("consecutive_failures"),
                    "status": state.get("status", "degraded"),
                },
            )
            logger.exception(f"Worker iteration error: {e}")
            if state["consecutive_failures"] >= _failure_guard.limit:
                logger.critical("Worker circuit open: repeated failures require investigation; stopping")
                raise RuntimeError("worker circuit open; inspect runtime/incidents/first-failure-bot-worker.json") from e
        await asyncio.sleep(30)

if __name__ == "__main__":
    try:
        logger.info("Starting real-time background worker")
        asyncio.run(worker_loop())
    except KeyboardInterrupt:
        logger.info("Worker stopped by KeyboardInterrupt")
    except Exception as e:
        logger.exception(f"Worker crashed: {e}")
