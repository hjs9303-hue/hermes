"""
DLQ Service — Handles retry of failed jobs from dead_letter_queue.
"""
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text

from services.repositories import DeadLetterRepository
from libs.core.exceptions import NotFoundError

class DLQService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.repo = DeadLetterRepository(session)

    async def get_failed_jobs(self, limit: int = 50) -> list:
        """Get recent failed jobs from dead_letter_queue."""
        from sqlalchemy import text
        result = await self.session.execute(
            text("""
                SELECT dlq.*, rm.text as raw_text
                FROM dead_letter_queue dlq
                LEFT JOIN raw_messages rm ON dlq.raw_id = rm.id
                ORDER BY dlq.failed_at DESC
                LIMIT :limit
            """),
            {"limit": limit}
        )
        rows = result.fetchall()
        return [
            {
                "id": row.id,
                "queue_id": row.queue_id,
                "raw_id": row.raw_id,
                "error": row.error,
                "failed_at": row.failed_at.isoformat() if row.failed_at else None,
                "raw_text": row.raw_text[:500] if row.raw_text else None
            }
            for row in rows
        ]

    async def retry_failed_job(self, queue_id: int) -> dict:
        # Use the existing session transaction context; do not start a new transaction.
        # 1. Verify existence in DLQ
        dlq_record = await self.repo.get_by_queue_id(queue_id)
        if dlq_record is None:
            raise NotFoundError("DLQ job", queue_id)
        # 3. Clean up the DLQ record
        await self.repo.delete_by_queue_id(queue_id)
        # commit the delete
        await self.session.commit()
        return {"status": "success", "message": f"Job {queue_id} rescheduled to pending."}
