#!/usr/bin/env python3
"""
retry_youtube_queue.py — 유튜브 파이프라인 실패 큐 자동 재시도 스케줄러

동작:
- runtime/queue/youtube_retry_queue.jsonl 에 등록된 실패 항목을 순차적으로 재시도
- 최대 재시도(MAX_RETRIES=3) 초과 건은 youtube_dead_letter.jsonl 로 이관
- 성공 건은 큐에서 제거
"""

from __future__ import annotations

import json
import logging
import os
import sys
import time
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("youtube_retry_queue")

HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
if str(HERMES_HOME / "hermes-agent") not in sys.path:
    sys.path.insert(0, str(HERMES_HOME / "hermes-agent"))

from tools.youtube_pipeline import run_youtube_pipeline, _is_completed_asset_verified

QUEUE_FILE = HERMES_HOME / "runtime" / "queue" / "youtube_retry_queue.jsonl"
DEAD_LETTER_FILE = HERMES_HOME / "runtime" / "queue" / "youtube_dead_letter.jsonl"
MAX_RETRIES = 3


def process_retry_queue(max_items: int = 5) -> dict:
    if not QUEUE_FILE.exists():
        return {"processed": 0, "succeeded": 0, "failed": 0, "remaining": 0}

    lines = [line.strip() for line in QUEUE_FILE.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not lines:
        return {"processed": 0, "succeeded": 0, "failed": 0, "remaining": 0}

    items = []
    for line in lines:
        try:
            items.append(json.loads(line))
        except Exception:
            continue

    processed_count = 0
    succeeded_count = 0
    failed_count = 0
    remaining_items = []

    for item in items:
        video_id = item.get("video_id")
        url = item.get("url")
        retry_count = item.get("retry_count", 0)

        if not video_id or not url:
            continue

        if _is_completed_asset_verified(video_id):
            logger.info("영상 [%s] 이미 정상 적재되어 있어 큐에서 제거합니다.", video_id)
            succeeded_count += 1
            continue

        if processed_count >= max_items:
            remaining_items.append(item)
            continue

        processed_count += 1
        logger.info("영상 [%s] 재시도 중... (시도 횟수: %d/%d)", video_id, retry_count + 1, MAX_RETRIES)
        try:
            res = run_youtube_pipeline(url, session_id="auto_retry_cron", source_user="cron_retry")
            stage = res.get("stage")
            if stage in {"asset_saved", "existing_asset"} and res.get("postgres_saved"):
                logger.info("영상 [%s] 재시도 성공! (stage: %s)", video_id, stage)
                succeeded_count += 1
            else:
                retry_count += 1
                item["retry_count"] = retry_count
                item["last_error"] = res.get("error", "retry failed")
                if retry_count >= MAX_RETRIES:
                    logger.warning("영상 [%s] 최대 재시도 횟수 초과. 데드레터 큐로 이관합니다.", video_id)
                    failed_count += 1
                    DEAD_LETTER_FILE.parent.mkdir(parents=True, exist_ok=True)
                    with DEAD_LETTER_FILE.open("a", encoding="utf-8") as dlf:
                        dlf.write(json.dumps(item, ensure_ascii=False) + "\n")
                else:
                    failed_count += 1
                    remaining_items.append(item)
        except Exception as exc:
            logger.error("영상 [%s] 재시도 실행 중 예외 발생: %s", video_id, exc)
            retry_count += 1
            item["retry_count"] = retry_count
            item["last_error"] = str(exc)
            remaining_items.append(item)

    tmp_queue = QUEUE_FILE.with_suffix(".jsonl.tmp")
    with tmp_queue.open("w", encoding="utf-8") as f:
        for r in remaining_items:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    tmp_queue.replace(QUEUE_FILE)

    return {
        "processed": processed_count,
        "succeeded": succeeded_count,
        "failed": failed_count,
        "remaining": len(remaining_items),
    }


if __name__ == "__main__":
    result = process_retry_queue()
    print(json.dumps(result, ensure_ascii=False, indent=2))
