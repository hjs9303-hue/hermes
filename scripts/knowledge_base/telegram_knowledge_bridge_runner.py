#!/usr/bin/env python3
"""telegram_knowledge_bridge_runner.py — Telegram 메시지 큐 → 5435 concepts/relations 브릿지 실행기."""

import os
import sys
import argparse
import time
from pathlib import Path

# Resolve the true Hermes home (global ~/.hermes, not profile dir)
# If HERMES_HOME points to a profile dir (~/.hermes/profiles/xxx), use its parent's parent
_HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
if _HERMES_HOME.parent.name == "profiles":
    _HERMES_HOME = _HERMES_HOME.parent.parent
elif _HERMES_HOME.name == "profiles":
    _HERMES_HOME = _HERMES_HOME.parent
if str(_HERMES_HOME) not in sys.path:
    sys.path.insert(0, str(_HERMES_HOME))

from scripts.knowledge_base.telegram_knowledge_bridge import save_telegram_message_to_knowledge
from libs.core.db_config import get_knowledge_db_config

import psycopg2


def main():
    parser = argparse.ArgumentParser(description="Telegram 메시지 → 5435 knowledge 브릿지")
    parser.add_argument("--limit", type=int, default=50, help="한 번에 처리할 최대 메시지 수 (기본 50)")
    parser.add_argument("--sleep", type=float, default=0.2, help="메시지 간 대기 시간(초, 기본 0.2)")
    parser.add_argument("--dry-run", action="store_true", help="실제 DB 변경 없이 시뮬레이션만 수행")
    args = parser.parse_args()

    db_config = get_knowledge_db_config()
    conn = psycopg2.connect(**db_config)
    cur = conn.cursor()
    cur.execute(
        """
        SELECT id, message_id, channel_id, raw_text
        FROM telegram_messages
        WHERE parse_status = 'SUCCESS'
        ORDER BY message_date ASC
        LIMIT %s
        """,
        (args.limit,),
    )
    rows = cur.fetchall()
    cur.close()
    conn.close()

    if not rows:
        print("Telegram bridge: 처리할 메시지 없음")
        return 0

    print(f"Telegram bridge: {len(rows)}개 메시지 처리 시작 (sleep={args.sleep}s)")

    processed = 0
    failed = 0
    conn = psycopg2.connect(**db_config)
    cur = conn.cursor()

    for i, row in enumerate(rows, 1):
        msg_id, message_id, channel_id, text = row
        if args.dry_run:
            print(f"  [{i}/{len(rows)}] DRY-RUN: {message_id} ({channel_id})")
            processed += 1
            continue

        result = save_telegram_message_to_knowledge(message_id, text, channel_id=channel_id or "unknown")
        if result.get("status") == "SUCCESS":
            processed += 1
            # 성공 시 parse_status를 BRIDGED로 업데이트 (재처리 방지)
            cur.execute(
                "UPDATE telegram_messages SET parse_status = 'BRIDGED' WHERE id = %s",
                (msg_id,),
            )
        else:
            failed += 1
            # 실패 시 parse_status를 BRIDGE_FAILED로 업데이트
            cur.execute(
                "UPDATE telegram_messages SET parse_status = 'BRIDGE_FAILED' WHERE id = %s",
                (msg_id,),
            )

        # 진행률 출력 (10개마다)
        if i % 10 == 0 or i == len(rows):
            print(f"  [{i}/{len(rows)}] ok={processed} fail={failed}")

        if args.sleep > 0 and i < len(rows):
            time.sleep(args.sleep)

    conn.commit()
    cur.close()
    conn.close()

    print(f"Telegram bridge: {processed}/{len(rows)} 처리 완료, {failed} 실패")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())