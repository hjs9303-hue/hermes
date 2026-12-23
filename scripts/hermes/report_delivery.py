"""공통 Telegram 리포트 파일 전달 경로."""
from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path
from typing import Any, Awaitable, Callable

logger = logging.getLogger("hermes.report_delivery")
DELIVERY_LOG = Path(__file__).resolve().parents[2] / "runtime" / "report_delivery.jsonl"


def _record(event: dict[str, Any]) -> None:
    DELIVERY_LOG.parent.mkdir(parents=True, exist_ok=True)
    with DELIVERY_LOG.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"at": int(time.time()), **event}, ensure_ascii=False) + "\n")


async def deliver_document(
    send_document: Callable[..., Awaitable[Any]],
    file_path: str | Path,
    *,
    caption: str = "",
    file_name: str = "",
    reply_to: Any = None,
    attempts: int = 3,
) -> dict[str, Any]:
    """전송 완료 응답을 확인한 뒤에만 성공을 반환한다."""
    path = Path(file_path).expanduser()
    if not path.is_file() or path.stat().st_size == 0:
        result = {"ok": False, "stage": "file_missing", "path": str(path)}
        _record(result)
        return result

    last_error = ""
    for attempt in range(1, max(1, attempts) + 1):
        try:
            receipt = await send_document(
                file_path=str(path), caption=caption,
                file_name=file_name or path.name, reply_to=reply_to,
            )
            if receipt is None:
                raise RuntimeError("Telegram 전송 영수증이 없습니다")
            message_id = getattr(receipt, "message_id", None)
            if isinstance(receipt, dict):
                message_id = receipt.get("message_id") or receipt.get("id")
            result = {
                "ok": True, "stage": "delivered", "path": str(path),
                "bytes": path.stat().st_size, "attempt": attempt,
                "message_id": message_id,
            }
            _record(result)
            return result
        except Exception as exc:
            last_error = str(exc)
            logger.warning("REPORT_DELIVERY_RETRY path=%s attempt=%d error=%s", path, attempt, exc)
            if attempt < attempts:
                await asyncio.sleep(3 if attempt == 1 else 10)
    result = {"ok": False, "stage": "delivery_failed", "path": str(path), "error": last_error}
    _record(result)
    return result
