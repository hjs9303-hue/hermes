#!/usr/bin/env python3
"""
DailyBriefing Worker — Batch News Pipeline

Role:
- RunDaily at 09:00 KST via APScheduler
- Collect news → summarize → store to DB → push to Telegram

Architecture:
- Separate from hermes_worker.py (Realtime vs Batch separation)
- APScheduler for internal scheduling
- Shared libs/workflows/daily_briefing.py for pipeline logic
"""

import asyncio
import sys
import os
import json
import logging
from datetime import datetime, time
from pathlib import Path
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from zoneinfo import ZoneInfo

# Add project root to PYTHONPATH
project_root = Path(__file__).resolve().parent.parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

# Defensive: ensure libs is importable even if environment changes
libs_root = project_root / "libs"
if str(libs_root) not in sys.path:
    sys.path.insert(0, str(libs_root))

from libs.core.database import db_session, get_sync_session_factory
from libs.scheduler.engine import Scheduler
from libs.workflows.personalized_daily_briefing import PersonalizedDailyBriefingWorkflow
from libs.core.notification import send_message_safe, _get_home_chat_id
from sqlalchemy import text
from scripts import execution_ledger as ledger


# ---------------------------------------------------------------------------
# AlertHub helper
# ---------------------------------------------------------------------------
_alert_hub_dailybrief = None


def get_alert_hub():
    global _alert_hub_dailybrief
    if _alert_hub_dailybrief is None:
        _alert_hub_dailybrief = AlertHub()
    return _alert_hub_dailybrief


# ---------------------------------------------------------------------------
# Configuration & Logging
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("dailybrief_worker")

# Ensure log file handler
if not any(isinstance(h, logging.FileHandler) and getattr(h, 'baseFilename', None) == '/tmp/dailybrief_worker.log' for h in logger.handlers):
    fh = logging.FileHandler('/home/fred9303/.hermes/runtime/logs/dailybrief/worker.log')
    fh.setLevel(logging.INFO)
    fh.setFormatter(logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s"))
    logger.addHandler(fh)

# KST timezone
KST = ZoneInfo("Asia/Seoul")

# ---------------------------------------------------------------------------
# Helper Functions
# ---------------------------------------------------------------------------

async def run_daily_briefing_workflow():
    """Execute DailyBriefingWorkflow and deliver results."""
    logger.info("Starting DailyBriefing workflow run")
    # One logical scheduled edition per KST day, shared across processes/restarts.
    # --run-once cannot silently resend an already delivered or uncertain edition.
    edition = datetime.now(KST).date().isoformat()
    job = ledger.create_job('dailybrief', 'dailybrief:' + edition,
                            owner='dailybrief_worker', request_id=edition)
    current, claimed = ledger.claim_job(job['job_id'])
    if not claimed:
        if current['state'] == 'SUCCEEDED':
            return {'state': 'ALREADY_DELIVERED', 'job_id': job['job_id']}
        raise RuntimeError('DailyBrief edition already claimed or requires review')
    delivery_started = False
    try:
        # The workflow owns its mapper and ranker.
        workflow = PersonalizedDailyBriefingWorkflow()
        
        result = await workflow.run()

        logger.info(f"Workflow completed: state={result.get('state')}, selected={result.get('selected')}")

        # Persist uncertainty BEFORE the first external side effect (DB commit).
        # A death between DB commit and Telegram receipt must not replay the edition.
        ledger.transition(job['job_id'], 'RUNNING', delivery_pending=True)
        delivery_started = True
        store_result_to_db(result)

        if result.get("state") not in {"FULL_SUCCESS", "PARTIAL_SUCCESS"}:
            raise RuntimeError(f"DailyBrief workflow did not succeed: {result.get('state')}")

        # Push to Telegram
        await push_to_telegram(result, job_id=job['job_id'])

        logger.info("DailyBriefing workflow run completed successfully")
        return result

    except Exception as e:
        if not delivery_started:
            ledger.transition(job['job_id'], 'FAILED_FINAL', failure_class=type(e).__name__)
        # Once storage/delivery started, retain the pending record for review.
        # No automatic replay after ambiguous commits or Telegram responses.
        logger.error(f"DailyBriefing workflow failed: {e}", exc_info=True)
        raise


def store_result_to_db(result):
    """Store workflow result to PostgreSQL using existing libs."""
    try:
        summary = result.get("summary")
        state = result.get("state")
        selected = result.get("selected")
        selected_json = json.dumps(selected, default=str) if selected is not None else None
        chat_id = _get_home_chat_id()

        with db_session() as sess:
            sess.execute(text("""
                INSERT INTO dailybrief_records (summary, state, selected, sent_to_chat)
                VALUES (:summary, :state, :selected, :chat_id)
            """), {
                "summary": str(summary) if summary else None,
                "state": str(state) if state else "UNKNOWN",
                "selected": selected_json,
                "chat_id": chat_id if chat_id else None
            })
            sess.commit()
        logger.info("DB storage: dailybrief result successfully persisted to dailybrief_records")
    except Exception as e:
        logger.error(f"DB storage failed for dailybrief: {e}", exc_info=True)
        raise


async def push_to_telegram(result, *, job_id):
    """Push DailyBriefing summary to Telegram via notification.py."""
    try:
        summary = result.get("summary")
        selected = result.get("selected")
        if summary:
            brief_text = str(summary).strip()
        elif selected:
            brief_text = getattr(selected, "title", str(selected)).strip()
        else:
            brief_text = ""

        if not brief_text:
            state = result.get("state")
            logger.warning(f"Telegram push skipped: empty brief result state={state}")
            raise RuntimeError("DailyBrief result has no deliverable content")

        chat_id = _get_home_chat_id()
        if not chat_id:
            logger.warning("Telegram push skipped: TELEGRAM_HOME_CHANNEL is not set")
            raise RuntimeError("DailyBrief Telegram destination is not configured")

        content = brief_text[:4000]
        target = 'telegram:dailybrief:' + str(chat_id)
        content_hash = ledger.source_hash(content)
        ledger.record_file_delivery(job_id, artifact_id='dailybrief-summary',
                                    sha256=content_hash, delivery_target=target)
        sent = send_message_safe(chat_id, content, return_receipt=True)
        try:
            message_id = ledger.delivery_receipt_id(sent)
        except ValueError as exc:
            raise RuntimeError('DailyBrief Telegram receipt is unconfirmed') from exc
        ledger.record_file_delivery(job_id, artifact_id='dailybrief-summary',
                                    sha256=content_hash, delivery_target=target,
                                    message_id=message_id)
        ledger.complete_delivery(job_id, evidence_path=str(ledger.DEFAULT_PATH),
                                 delivery_target=target, receipt_ids=[message_id], expected_count=1)
        logger.info('Telegram push confirmed for dailybrief job_id=%s', job_id)
    except Exception as e:
        logger.error(f"Telegram push error: {e}")
        raise


# ---------------------------------------------------------------------------
# Scheduler Setup
# ---------------------------------------------------------------------------

async def create_scheduler():
    """Create and configure APScheduler."""
    scheduler = AsyncIOScheduler(timezone=KST)
    
    # Add job: run daily at 09:00 KST
    scheduler.add_job(
        run_daily_briefing_workflow,
        trigger=CronTrigger(hour=9, minute=0, timezone=KST),
        id='daily_briefing',
        name='DailyBriefing Workflow',
        replace_existing=True
    )
    
    logger.info("Scheduler configured: DailyBriefing at 09:00 KST")
    return scheduler


# ---------------------------------------------------------------------------
# Main Entry Point
# ---------------------------------------------------------------------------

async def main():
    """Main loop: start scheduler and run forever, or run once if --run-once is passed."""
    logger.info("DailyBriefing Worker starting...")
    
    if "--run-once" in sys.argv:
        logger.info("Manual run-once mode")
        await run_daily_briefing_workflow()
        return
    
    scheduler = await create_scheduler()
    scheduler.start()
    
    logger.info("Scheduler started. Running forever...")
    
    try:
        # Keep the worker running
        while True:
            await asyncio.sleep(60)
    except (KeyboardInterrupt, SystemExit):
        logger.info("Shutting down...")
        scheduler.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
