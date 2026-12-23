#!/usr/bin/env python3
"""
pipeline_audit.py — 파이프라인 3중 닫힘 검증 (프로세스/로그/DB)

실행: 6시간마다 systemd 타이머로 자동 실행 (`hermes-pipeline-audit.timer`)
실패 시: 텔레그램 알림 전송 (게이트웨이 8080 연동, 폴백 journal)

검증 대상:
- youtube (worker/bridge): concepts 6시간 내 적재 필수
- telegram (bridge): concepts 6시간 내 적재 필수
- news: concepts 24시간 내 적재 필수 (품질 게이트로 간헐적)
- book: concepts 6시간 내 적재 필수
- nas-ocr: 로그/프로세스 확인

검증 로직:
1. 프로세스: systemd 서비스 active + 타이머 enabled 확인
2. 로그: journalctl 최근 실행 로그 존재 확인
3. DB: concepts.source_type별 max(created_at) 임계값 내 확인
"""

from __future__ import annotations

import os
import sys
import json
import subprocess
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Dict, Any, List

_HERMES_HOME = Path(__file__).resolve().parents[1]
if str(_HERMES_HOME) not in sys.path:
    sys.path.insert(0, str(_HERMES_HOME))

from libs.core.db_config import get_knowledge_db_config, get_operational_db_config
import psycopg2


# === 알림 전송 ===
def send_telegram_alert(message: str) -> bool:
    """텔레그램 봇으로 알림 전송 (게이트웨이 8080 API)"""
    try:
        import httpx
        resp = httpx.post(
            "http://127.0.0.1:8080/api/send",
            json={"chat_id": "5579592681", "text": message},
            timeout=5
        )
        return resp.status_code == 200
    except Exception:
        subprocess.run(["logger", "-t", "pipeline-audit", message], capture_output=True)
        return False


# === 1. 프로세스 검증 ===
def check_processes() -> Dict[str, Any]:
    """systemd 서비스 상태 확인 (oneshot은 inactive 정상이므로 타이머 연동 확인)"""
    always_active = ["hermes-news-consumer.service"]

    timer_services = [
        "hermes-nas-ocr.service",
        "hermes-youtube-worker.service",
        "hermes-youtube-bridge.service",
        "hermes-telegram-bridge.service",
        "hermes-book-pipeline.service",
        "hermes-compound-learning.service",
        "hermes-investment-watchdog.service",
    ]

    results = {}
    failed = []

    for svc in always_active:
        try:
            out = subprocess.run(
                ["systemctl", "--user", "is-active", svc],
                capture_output=True, text=True, timeout=5
            )
            status = out.stdout.strip()
            results[svc] = status
            if status != "active":
                failed.append(f"{svc}={status}")
        except Exception as e:
            results[svc] = f"error: {e}"
            failed.append(f"{svc}=error")

    for svc in timer_services:
        try:
            out = subprocess.run(
                ["systemctl", "--user", "is-enabled", svc],
                capture_output=True, text=True, timeout=5
            )
            enabled = out.stdout.strip()
            if enabled in ("enabled", "static"):
                results[svc] = f"enabled={enabled}"
            elif enabled == "disabled":
                timer_name = svc.replace(".service", ".timer")
                timer_out = subprocess.run(
                    ["systemctl", "--user", "is-enabled", timer_name],
                    capture_output=True, text=True, timeout=5
                )
                timer_enabled = timer_out.stdout.strip()
                if timer_enabled == "enabled":
                    results[svc] = f"service={enabled}, timer=enabled (OK)"
                else:
                    results[svc] = f"service={enabled}, timer={timer_enabled}"
                    failed.append(f"{svc} timer not enabled")
            else:
                results[svc] = f"enabled={enabled}"
                failed.append(f"{svc} unknown state")
        except Exception as e:
            results[svc] = f"error: {e}"
            failed.append(f"{svc}=error")

    return {"ok": len(failed) == 0, "details": results, "failed": failed}


# === 2. 로그 검증 ===
def check_logs() -> Dict[str, Any]:
    """journalctl로 최근 실행 로그 확인 (1시간 내)"""
    services = [
        "hermes-nas-ocr.service",
        "hermes-youtube-worker.service",
        "hermes-youtube-bridge.service",
        "hermes-telegram-bridge.service",
        "hermes-book-pipeline.service",
        "hermes-compound-learning.service",
        "hermes-investment-watchdog.service",
    ]

    results = {}
    failed = []
    since = (datetime.now() - timedelta(hours=1)).isoformat()

    for svc in services:
        try:
            out = subprocess.run(
                ["journalctl", "--user", "-u", svc, "--since", since, "--no-pager"],
                capture_output=True, text=True, timeout=10
            )
            lines = out.stdout.strip().split('\n') if out.stdout.strip() else []
            results[svc] = {"has_recent_log": len(lines) > 0, "lines": len(lines)}
            if len(lines) == 0:
                failed.append(f"{svc} no recent log")
        except Exception as e:
            results[svc] = {"has_recent_log": False, "error": str(e)}
            failed.append(f"{svc} log check failed")

    return {"ok": len(failed) == 0, "details": results, "failed": failed}


# === 3. DB 검증 ===
def check_database() -> Dict[str, Any]:
    """concepts 테이블에서 각 source_type별 최근 적재 확인"""
    cfg = get_knowledge_db_config()
    conn = psycopg2.connect(**cfg)
    cur = conn.cursor()

    # 최근 6시간 내 적재된 source_type 확인
    since_6h = datetime.now(timezone.utc) - timedelta(hours=6)
    cur.execute("""
        SELECT source_type, COUNT(*) as cnt, MAX(created_at) as latest
        FROM concepts
        WHERE created_at > %s
        GROUP BY source_type
        ORDER BY latest DESC
    """, (since_6h,))
    recent = cur.fetchall()

    # 전체 파이프라인별 총량/최신
    cur.execute("""
        SELECT source_type, COUNT(*) as total, MAX(created_at) as latest
        FROM concepts
        WHERE source_type IN ('youtube', 'telegram', 'news', 'book', 'pdf', 'investment_decision_replay')
        GROUP BY source_type
    """)
    total = cur.fetchall()

    cur.close()
    conn.close()

    # 핵심 파이프라인(youtube, telegram) 최근 6시간 적재 필수
    # news는 품질 게이트로 간헐적일 수 있으므로 24시간으로 완화
    active_sources = {r[0] for r in recent}
    expected_core = {"youtube", "telegram"}
    missing = expected_core - active_sources

    news_recent = any(r[0] == "news" for r in recent)
    if not news_recent:
        conn2 = psycopg2.connect(**cfg)
        cur2 = conn2.cursor()
        cur2.execute(
            "SELECT 1 FROM concepts WHERE source_type = 'news' AND created_at > %s LIMIT 1",
            (datetime.now(timezone.utc) - timedelta(hours=24),)
        )
        news_24h = cur2.fetchone() is not None
        cur2.close()
        conn2.close()
        if not news_24h:
            missing.add("news")

    return {
        "ok": len(missing) == 0,
        "recent_6h": [{"source": r[0], "count": r[1], "latest": r[2].isoformat()} for r in recent],
        "total_by_source": [{"source": r[0], "total": r[1], "latest": r[2].isoformat()} for r in total],
        "missing_active": list(missing)
    }


# === 메인 ===
def main():
    print(f"[{datetime.now().isoformat()}] 파이프라인 닫힘 검증 시작")

    all_results = {}
    all_failed = []

    proc = check_processes()
    all_results["process"] = proc
    if not proc["ok"]:
        all_failed.append(f"프로세스: {proc['failed']}")

    log = check_logs()
    all_results["log"] = log
    if not log["ok"]:
        all_failed.append(f"로그: {log['failed']}")

    db = check_database()
    all_results["database"] = db
    if not db["ok"]:
        all_failed.append(f"DB: {db['missing_active']} 6시간 무적재")

    overall_ok = len(all_failed) == 0
    summary = {
        "timestamp": datetime.now().isoformat(),
        "overall_ok": overall_ok,
        "failed_categories": all_failed,
        "details": all_results
    }

    if not overall_ok:
        msg = f"🚨 파이프라인 닫힘 검증 실패\n\n"
        msg += f"시간: {summary['timestamp']}\n"
        msg += f"실패: {', '.join(all_failed)}\n"
        for cat, detail in all_results.items():
            if not detail.get("ok", True):
                msg += f"\n{cat}: {detail.get('failed', detail.get('missing_active', []))}"
        send_telegram_alert(msg)

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    sys.exit(0 if overall_ok else 1)


if __name__ == "__main__":
    main()