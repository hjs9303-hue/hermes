#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""대시보드 투자 자료 갱신 연결 (2026-12-21 수리).

원인: invest_app/invest_news/invest_market/inv_earnings_db 는 수동 실행만
있었고 타이머·크론 연결이 없어 상태 자료가 2026-12-18, 실적 자료가
2026-12-12에서 멈췄다. 또 실적은 원본(~/.hermes/data + NAS MD)만 만들고
대시보드가 읽는 earnings_db.json 변환 단계가 없었다.

이 스크립트가 그 연결이다. 읽기 전용 조회만 하며 주문 호출은 없다.
금액 등 민감값은 출력하지 않고 단계별 성공 여부와 자료 날짜만 찍는다.

사용: invest_dashboard_refresh.py [--only invest|earnings|all]
"""
import argparse
import fcntl
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone

HOME = os.path.expanduser("~")
DASH = os.path.join(HOME, ".hermes/services/runtime/dashboard")
KST = timezone(timedelta(hours=9))

INVEST_STEPS = [
    ("invest_state", [sys.executable, os.path.join(HOME, "invest/invest_app.py")], 240,
     os.path.join(DASH, "invest_state.json"), "updated"),
    ("invest_news", [sys.executable, os.path.join(HOME, "invest/invest_news.py")], 180,
     os.path.join(DASH, "invest_news.json"), "updated"),
    ("invest_market", [sys.executable, os.path.join(HOME, "invest/invest_market.py")], 420,
     os.path.join(DASH, "invest_market.json"), "updated"),
]
ORGANIZE = os.path.join(HOME, ".hermes/scripts/invest_folder_organize.py")


def run_organize(timeout=180):
    """INVF-P4: 새 유입 투자파일 5칸 분류 + 중복 해시 아카이브(--incremental, 삭제 0건).
    새 타이머 없이 이 기존 아침 루틴(invest-dashboard-refresh)에만 붙는다."""
    if os.getenv("INVF_INCREMENTAL_V1", "1") == "0":
        print("STEP invest_organize OFF (INVF_INCREMENTAL_V1=0)")
        return True
    if not os.path.exists(ORGANIZE):
        print("STEP invest_organize SKIP (스크립트 없음)")
        return False
    try:
        r = subprocess.run([sys.executable, ORGANIZE, "--incremental", "--apply"],
                           capture_output=True, text=True, timeout=timeout)
        lines = (r.stdout or "").strip().splitlines()
        tail = lines[-1][:200] if lines else ""
        print(f"STEP invest_organize rc={r.returncode} {tail}")
        return r.returncode == 0
    except Exception as e:  # noqa
        print(f"STEP invest_organize ERROR {str(e)[:160]}")
        return False


def run_precalc(timeout=90):
    """261225-P1-INVEST-PRECALC-SWITCHER: 시세 갱신 직후 장전 사전계산 스냅샷 생성(새 타이머 0개).
    실패해도 다른 갱신 결과를 막지 않는다. INVEST_PRECALC_V1=0 이면 OFF(1초 롤백)."""
    if os.getenv("INVEST_PRECALC_V1", "1") == "0":
        print("STEP invest_precalc OFF (INVEST_PRECALC_V1=0)")
        return True
    sync = os.path.join(HOME, ".hermes/scripts/investment/invest_market_db_sync.py")
    try:
        r = subprocess.run([sys.executable, sync, "--precalc-only"],
                           capture_output=True, text=True, timeout=timeout)
        lines = (r.stdout or "").strip().splitlines()
        tail = lines[-1][:200] if lines else ""
        print(f"STEP invest_precalc rc={r.returncode} {tail}")
        return r.returncode == 0
    except Exception as e:  # noqa
        print(f"STEP invest_precalc ERROR {str(e)[:160]}")
        return False


def run_pillars(timeout=120):
    """261229 SLOT2: 15년 장기 백테스트·지표(invest_pillars.json·invest_backtest_summary.json) 일일 갱신.
    장전 루틴(invest-dashboard-refresh 07:50·16:10)에 연결(새 타이머 0).
    실측 재계산 10~19초 → r80 스캔루프의 옛 8초 컷에서는 매번 중간에 죽어 갱신 0 이던 구멍.
    실패해도 다른 갱신 결과를 막지 않는다. INVEST_PILLARS_DAILY_V1=0 이면 OFF(1초 롤백)."""
    if os.getenv("INVEST_PILLARS_DAILY_V1", "1") == "0":
        print("STEP invest_pillars OFF (INVEST_PILLARS_DAILY_V1=0)")
        return True
    script = os.path.join(HOME, ".hermes/scripts/investment/update_invest_pillars.py")
    if not os.path.exists(script):
        print("STEP invest_pillars SKIP (스크립트 없음)")
        return False
    try:
        r = subprocess.run([sys.executable, script], capture_output=True, text=True, timeout=timeout)
        lines = (r.stdout or "").strip().splitlines()
        tail = lines[-1][:200] if lines else ""
        print(f"STEP invest_pillars rc={r.returncode} {tail}")
        return r.returncode == 0
    except Exception as e:  # noqa
        print(f"STEP invest_pillars ERROR {str(e)[:160]}")
        return False


EARNINGS_SRC = os.path.join(HOME, ".hermes/data/earnings_db.json")
EARNINGS_DASH = os.path.join(DASH, "earnings_db.json")


def today_kst():
    return datetime.now(KST).strftime("%Y-%m-%d")


def read_date(path, field):
    try:
        with open(path, encoding="utf-8") as f:
            return str(json.load(f).get(field) or "")[:10]
    except Exception:
        return ""


def run_step(name, cmd, timeout, out_path, field):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        rc = r.returncode
        err = (r.stderr or "").strip().splitlines()
        err_tail = err[-1][:160] if err else ""
    except subprocess.TimeoutExpired:
        print(f"STEP {name} TIMEOUT after={timeout}s")
        return False
    except Exception as e:  # noqa
        print(f"STEP {name} ERROR {str(e)[:160]}")
        return False
    date = read_date(out_path, field)
    ok = rc == 0 and date == today_kst()
    print(f"STEP {name} rc={rc} date={date or '-'} ok={ok}"
          + (f" err={err_tail}" if rc != 0 and err_tail else ""))
    return ok


def convert_earnings():
    """원본 earnings_db.json -> 대시보드 earnings_db.json (기존 화면 스키마)."""
    with open(EARNINGS_SRC, encoding="utf-8") as f:
        src = json.load(f)
    upcoming = [{
        "name": r.get("name_ko", ""), "ticker": r.get("ticker", ""),
        "when": r.get("session_kst", ""), "d_day": r.get("d_day", ""),
        "consensus": r.get("consensus", ""), "link": r.get("source_url", ""),
    } for r in src.get("upcoming", [])]
    recent = [{
        "date": r.get("event_date", ""), "name": r.get("name_ko", ""),
        "ticker": r.get("ticker", ""), "status": r.get("result_status", ""),
        "summary": r.get("snippet", ""), "link": r.get("source_url", ""),
    } for r in src.get("mentions", [])[:15]]
    tickers = {}
    for it in upcoming:
        t = tickers.setdefault(it["ticker"], {"name": it["name"],
                                              "ticker": it["ticker"],
                                              "upcoming": [], "recent": []})
        t["upcoming"].append(it)
    for it in recent:
        t = tickers.setdefault(it["ticker"], {"name": it["name"],
                                              "ticker": it["ticker"],
                                              "upcoming": [], "recent": []})
        t["recent"].append(it)
    out = {
        "ok": True,
        "generated_at": datetime.now(KST).strftime("%Y-%m-%dT%H:%M:%S+09:00"),
        "source_updated": src.get("updated_at", ""),
        "source": "시놀로지 02_투자_자산/리서치/빅테크_반도체_실적DB.md",
        "upcoming_count": len(upcoming),
        "recent_count": len(recent),
        "upcoming": upcoming,
        "recent": recent,
        "tickers": tickers,
        "data_latest": max([r["date"] for r in recent], default=""),
        "note": "수집 원장에서 확인된 실적 일정·기록만 옮겼습니다. 투자 판단이 아닙니다.",
    }
    tmp = EARNINGS_DASH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    os.replace(tmp, EARNINGS_DASH)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=["invest", "earnings", "all"], default="all")
    a = ap.parse_args()

    lock = open("/tmp/invest_dashboard_refresh.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("SKIP already running")
        return 0

    results = []
    if a.only in ("invest", "all"):
        results.append(run_organize())
        for name, cmd, timeout, out_path, field in INVEST_STEPS:
            results.append(run_step(name, cmd, timeout, out_path, field))
        results.append(run_precalc())
        results.append(run_pillars())
    if a.only in ("earnings", "all"):
        ok = run_step(
            "earnings_src",
            [sys.executable,
             os.path.join(HOME, ".hermes/scripts/investment/inv_earnings_db.py")],
            180, EARNINGS_SRC, "updated_at")
        if ok:
            try:
                out = convert_earnings()
                date = str(out["source_updated"])[:10]
                ok = date == today_kst()
                print(f"STEP earnings_dash date={date} ok={ok} "
                      f"upcoming={out['upcoming_count']} recent={out['recent_count']} "
                      f"data_latest={out['data_latest'] or '-'}")
            except Exception as e:  # noqa
                print(f"STEP earnings_dash ERROR {str(e)[:160]}")
                ok = False
        results.append(ok)

    print("RESULT", "OK" if all(results) else "FAIL", f"{sum(results)}/{len(results)}")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
