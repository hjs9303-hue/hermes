#!/usr/bin/env python3
"""
pipeline_audit.py — 파이프라인 3중 닫힘 검증 (프로세스/로그/DB)

실행: 6시간마다 systemd 타이머로 자동 실행
실패 시: 텔레그램 알림 전송
"""

from __future__ import annotations

import os
import sys
import json
import subprocess
import time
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
    """텔레그램 봇으로 알림 전송"""
    try:
        # hermes-telegram-gateway가 떠있으면 로컬 API 사용
        import httpx
        resp = httpx.post(
            "http://127.0.0.1:8080/api/send",
            json={"chat_id": "5579592681", "text": message},
            timeout=5
        )
        return resp.status_code == 200
    except Exception:
        # 폴백: journal에 기록
        subprocess.run(["logger", "-t", "pipeline-audit", message], capture_output=True)
        return False


# === 1. 프로세스 검증 ===
def check_processes() -> Dict[str, Any]:
    """systemd 서비스 상태 확인 (oneshot은 inactive 정상이므로 타이머 연동 확인)"""
    # 상시 실행 서비스 (항상 active여야 함)
    always_active = []
    
    # 주기적 oneshot 서비스 (타이머가 enabled면 OK, inactive 정상이므로 is-enabled 확인)
    timer_services = [
        "newspipe-tick.service",  # 261220: 구형 4단(news-consumer) -> newspipe-tick 단일 3단 이주(261220-905)
        "paperless-sync.service",  # 261221-535: hermes-nas-ocr.service 는 not-found(없는 유닛). 실제 OCR 적재는 paperless-sync(30분 타이머)
        "hermes-telegram-bridge.service",
        "hermes-book-pipeline.service",
        "hermes-compound-learning.service",
        "hermes-investment-watchdog.service",
    ]
    
    results = {}
    failed = []
    
    # 상시 서비스 확인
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
    
    # 타이머 서비스 확인 (enabled/static면 OK, disabled면 타이머 확인)
    for svc in timer_services:
        try:
            out = subprocess.run(
                ["systemctl", "--user", "is-enabled", svc],
                capture_output=True, text=True, timeout=5
            )
            enabled = out.stdout.strip()
            # static/enabled 모두 정상 (타이머로 트리거됨)
            # disabled면 타이머가 enabled인지 확인
            if enabled in ("enabled", "static"):
                results[svc] = f"enabled={enabled}"
            elif enabled in ("not-found", ""):
                # 261221-535: 검사 목록의 유닛이 사라지면 그건 '검사가 낡았다'는 신호다.
                #   조용히 통과시키면 감사가 무뎌지므로 실패로 잡아 목록 갱신을 강제한다.
                results[svc] = f"unit-missing({enabled or 'empty'})"
                failed.append(f"{svc} unit-missing(검사 목록 갱신 필요)")
            elif enabled == "disabled":
                # 타이머가 enabled인지 확인
                timer_name = svc.replace(".service", ".timer")
                try:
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
                except Exception:
                    results[svc] = f"enabled={enabled}, timer check failed"
                    failed.append(f"{svc} timer check failed")
            else:
                results[svc] = f"enabled={enabled}"
                failed.append(f"{svc} unknown state")
        except Exception as e:
            results[svc] = f"error: {e}"
            failed.append(f"{svc}=error")
    
    return {
        "ok": len(failed) == 0,
        "details": results,
        "failed": failed
    }


# === 2. 로그 검증 ===
def check_logs() -> Dict[str, Any]:
    """최근 6시간 내 실행 로그 존재 확인"""
    pipelines = {
        "paperless-sync": "paperless-sync.service",  # 261221-535: 위와 같은 이유로 교체
        "telegram-bridge": "hermes-telegram-bridge.service",
        "book-pipeline": "hermes-book-pipeline.service",
        "compound-learning": "hermes-compound-learning.service",
        "investment-watchdog": "hermes-investment-watchdog.service",
    }
    
    since = (datetime.now(timezone.utc) - timedelta(hours=6)).isoformat()
    results = {}
    
    for name, svc in pipelines.items():
        # 261221-535: 유닛이 없으면 건너뛰지 않고 실패로 잡는다(감사를 약하게 만들지 않는다).
        try:
            _ex = subprocess.run(["systemctl", "--user", "is-enabled", svc],
                                 capture_output=True, text=True, timeout=5).stdout.strip()
            if _ex in ("not-found", ""):
                results[name] = {"has_recent_log": False, "skipped": "unit-missing"}
                continue
        except Exception:
            pass
        try:
            out = subprocess.run(
                ["journalctl", "--user", "-u", svc, "--since", since, "--no-pager"],
                capture_output=True, text=True, timeout=10
            )
            has_log = len(out.stdout.strip()) > 0
            results[name] = {"has_recent_log": has_log, "lines": len(out.stdout.splitlines())}
        except Exception as e:
            results[name] = {"has_recent_log": False, "error": str(e)}
    
    failed = [name for name, r in results.items() if not r.get("has_recent_log")]
    return {
        "ok": len(failed) == 0,
        "details": results,
        "failed": failed
    }


# === 3. DB 검증 ===
def check_database() -> Dict[str, Any]:
    """최근 6시간 내 concepts 적재 확인"""
    cfg = get_knowledge_db_config()
    conn = psycopg2.connect(**cfg)
    cur = conn.cursor()
    
    since_6h = datetime.now(timezone.utc) - timedelta(hours=6)
    since_24h = datetime.now(timezone.utc) - timedelta(hours=24)
    
    # 소스별 최근 6시간 적재 수
    cur.execute("""
        SELECT source_type, COUNT(*) as cnt, MAX(created_at) as latest
        FROM concepts
        WHERE created_at > %s
        GROUP BY source_type
        ORDER BY latest DESC
    """, (since_6h,))
    recent_6h = cur.fetchall()
    
    # 전체 파이프라인별 총계
    cur.execute("""
        SELECT source_type, COUNT(*) as total, MAX(created_at) as latest
        FROM concepts
        WHERE source_type IN ('youtube', 'telegram', 'news', 'book', 'pdf', 'investment_decision_replay')
        GROUP BY source_type
    """)
    total = cur.fetchall()
    
    cur.close()
    conn.close()
    
    # 핵심 파이프라인 최근 적재 확인
    # youtube는 대기열(미처리 영상)이 남아있을 때만 concepts 적재를 점검하고, 대기열이 비어있으면 정상으로 판정
    active_sources_6h = {r[0] for r in recent_6h}
    missing = set()
    if "youtube" not in active_sources_6h:
        # 미연동된 대기 영상이 있는지 확인 (대기 영상이 없으면 신규 유입 없는 정상이므로 결측 처리 제외)
        try:
            conn_yt = psycopg2.connect(**cfg)
            cur_yt = conn_yt.cursor()
            cur_yt.execute("""
                SELECT 1 FROM youtube_assets 
                WHERE (concept_ids IS NULL OR jsonb_array_length(concept_ids) = 0)
                  AND transcript_status = 'ok' AND video_status = 'ok'
                  AND created_at > NOW() - INTERVAL '24 hours'
                LIMIT 1
            """)
            has_pending_youtube = cur_yt.fetchone() is not None
            cur_yt.close()
            conn_yt.close()
            if has_pending_youtube:
                missing.add("youtube")
        except Exception:
            pass

    # telegram 적재 여부 확인
    # 261221 공장점검: 텔레그램 정본이 news-pipe tg_ingest -> news_pipe_items 로 이주(261220-905).
    #   raw_messages 는 12-20 수집기 중단 이후 비어 24시간 무적재가 정상이다.
    #   news_pipe_items 에 24시간 내 수집분이 있으면 텔레그램 수집은 살아 있는 것으로 본다.
    telegram_active = False
    try:
        conn_op = psycopg2.connect(**get_operational_db_config())
        cur_op = conn_op.cursor()
        cur_op.execute("SELECT 1 FROM raw_messages WHERE ingested_at > NOW() - INTERVAL '24 hours' LIMIT 1")
        telegram_active = cur_op.fetchone() is not None
        if not telegram_active:
            try:
                cur_op.execute("SELECT 1 FROM news_pipe_items WHERE created_at > NOW() - INTERVAL '24 hours' LIMIT 1")
                telegram_active = cur_op.fetchone() is not None
            except Exception:
                conn_op.rollback()
        cur_op.close()
        conn_op.close()
    except Exception:
        telegram_active = False
    if not telegram_active and "telegram" not in active_sources_6h:
        missing.add("telegram")
    
    # news는 품질 게이트로 간헐적 → 24시간 내 있으면 OK
    # 261221: 뉴스 정본이 newspipe-tick(news_pipe_items, 운영DB)으로 이주(261220-905).
    #         concepts 적재가 없어도 news_pipe_items에 24시간 내 기사가 있으면 정상으로 본다.
    news_recent_6h = any(r[0] == "news" for r in recent_6h)
    if not news_recent_6h:
        news_24h = False
        try:
            conn2 = psycopg2.connect(**cfg)
            cur2 = conn2.cursor()
            cur2.execute("SELECT 1 FROM concepts WHERE source_type = 'news' AND created_at > %s LIMIT 1", (since_24h,))
            news_24h = cur2.fetchone() is not None
            cur2.close()
            conn2.close()
        except Exception:
            news_24h = False
        if not news_24h:
            try:
                op_cfg2 = get_operational_db_config()
                conn_np = psycopg2.connect(**op_cfg2)
                cur_np = conn_np.cursor()
                cur_np.execute("SELECT 1 FROM news_pipe_items WHERE created_at > NOW() - INTERVAL '24 hours' LIMIT 1")
                news_24h = cur_np.fetchone() is not None
                cur_np.close()
                conn_np.close()
            except Exception:
                pass
        if not news_24h:
            missing.add("news")
    
    return {
        "ok": len(missing) == 0,
        "recent_6h": [{"source": r[0], "count": r[1], "latest": str(r[2])} for r in recent_6h],
        "total_by_source": [{"source": r[0], "total": r[1], "latest": str(r[2])} for r in total],
        "missing_active": list(missing)
    }


# === 메인 ===
def main():
    _args = sys.argv[1:]
    _usage = "사용법: pipeline_audit.py  (무인자만 파이프라인 검사 시작)"
    if _args in (["-h"], ["--help"]):
        print(_usage); return 0
    if _args:
        print(_usage, file=sys.stderr); raise SystemExit(2)
    print(f"[{datetime.now().isoformat()}] 파이프라인 닫힘 검증 시작")
    
    all_results = {}
    all_failed = []
    
    # 1. 프로세스
    proc = check_processes()
    all_results["process"] = proc
    if not proc["ok"]:
        all_failed.append(f"프로세스: {proc['failed']}")
    
    # 2. 로그
    log = check_logs()
    all_results["log"] = log
    if not log["ok"]:
        all_failed.append(f"로그: {log['failed']}")
    
    # 3. DB
    db = check_database()
    all_results["database"] = db
    if not db["ok"]:
        all_failed.append(f"DB: {db['missing_active']} 24시간 무적재")
    
    # 종합 결과
    overall_ok = len(all_failed) == 0
    summary = {
        "timestamp": datetime.now().isoformat(),
        "overall_ok": overall_ok,
        "failed_categories": all_failed,
        "details": all_results
    }
    
    # 실패 시 알림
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