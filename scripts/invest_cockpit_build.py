#!/usr/bin/env python3
"""261221-INV-COCKPIT-SNAP — 투자앱 10분 의사결정 조종석 0토큰 사전계산.

역할
  - /invest 화면이 탭마다 여러 API를 쏘지 않도록, 4단계 조종석에 필요한 값을
    미리 계산해 data/invest_cockpit_snapshot.json 하나로 모은다.
  - GET /api/investment/cockpit 은 그 JSON 을 읽기만 한다(수십 ms, 0토큰).

안전장치 (작업팩 02 · 실패 숨기기·빈값 덮기 방어)
  - INVEST_COCKPIT_V1=0 이면 즉시 OFF: 아무것도 쓰지 않고 disabled 로 끝난다.
  - 입력이 없거나 비면 기존 스냅샷을 덮지 않는다(성공 위장 금지).
  - 쓰기는 임시파일 → os.replace 원자 교체. 실패하면 옛 파일 그대로 남는다.
  - load_gate 정본(load5) 부하가 INVEST_COCKPIT_LOAD_MAX(기본 12) 이상이면 건너뛴다.
  - 실패는 exit code 1 + stderr 로 또렷이 알린다(조용한 성공 위장 없음).

사용
  python3 invest_cockpit_build.py            # 1회 계산(10분 체인에서 부른다)
  INVEST_COCKPIT_V1=0 python3 ...            # 즉시 OFF 스위치
  python3 invest_cockpit_build.py --dry-run  # 쓰지 않고 계산만
  python3 invest_cockpit_build.py --status   # 현재 스냅샷 요약
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

try:  # 261227 INVEST_DECIMAL_GUARD_V1 — 가격·등락률 반올림 Decimal 가드레일
    import quant_zero_math as _qzm
except Exception:  # pragma: no cover
    _qzm = None

HOME = Path(os.environ.get("HERMES_HOME") or (Path.home() / ".hermes"))
DASH = HOME / "services" / "runtime" / "dashboard"
DATA = DASH / "data"
OUT = Path(os.environ.get("INVEST_COCKPIT_OUT") or (DATA / "invest_cockpit_snapshot.json"))
WATCHLIST = Path(os.environ.get("INVEST_COCKPIT_WATCHLIST") or (DATA / "watchlist_snapshot.json"))
# 261229 TB-ISO1: 30일 플랜 정본은 invest_overlay/ict. 없을 때만 dashboard/data 폴백.
_ICT_CANON = HOME / "data" / "invest_overlay" / "ict" / "ict_30day_plan.json"
ICT_PLAN = Path(os.environ.get("INVEST_COCKPIT_ICT") or (_ICT_CANON if _ICT_CANON.is_file() else (DATA / "ict_30day_plan.json")))
LOAD_MAX = float(os.environ.get("INVEST_COCKPIT_LOAD_MAX") or 12.0)
FLAG = str(os.environ.get("INVEST_COCKPIT_V1", "1")).strip().lower()
SCHEMA = "invest_cockpit_snapshot/v1"
STALE_WARN_DAYS = int(os.environ.get("INVEST_COCKPIT_STALE_DAYS") or 5)


def q(v, nd=2):
    """Decimal 반올림 — 부동소수 잔차를 남기지 않는다.
    261227 INVEST_DECIMAL_GUARD_V1: 가드레일이 켜져 있으면 quant_zero_math.round_half_up 경로로
    같은 반올림을 한다(INVEST_DECIMAL_GUARD_V1=0 이면 기존 코드 그대로)."""
    if v is None:
        return None
    try:
        if _qzm is not None and _qzm.guard_enabled():
            return _qzm.round_half_up(v, nd)
        return float(Decimal(str(v)).quantize(Decimal(1).scaleb(-nd), rounding=ROUND_HALF_UP))
    except Exception:
        return None


def loadavg1():
    try:
        import load_gate
        return float(load_gate.check(persist=False).get("load1") or 0.0)  # 261227 load_gate 정본
    except Exception:
        return 0.0


def read_json(p: Path):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def decide(s: dict) -> dict:
    """한 종목의 오늘 결정 — 규칙은 이 함수 하나에만 둔다(0토큰, 결정론)."""
    sym = s.get("symbol") or "?"
    price = s.get("price")
    rsi = s.get("rsi14")
    ma20 = s.get("ma20")
    ma60 = s.get("ma60")
    gap20 = s.get("gap20_pct")
    gap60 = s.get("gap60_pct")
    chg = s.get("change_pct")
    reasons = []
    if price is None or rsi is None:
        return {"symbol": sym, "verdict": "HOLD", "label": "자료 없음",
                "reasons": ["가격·RSI 없음 — 판단 보류"], "veto": False,
                "price": price, "rsi14": rsi, "gap20_pct": gap20, "gap60_pct": gap60,
                "change_pct": chg, "data_as_of": s.get("data_as_of")}
    veto = False
    if rsi >= 70 and (gap20 or 0) >= 15:
        verdict, label = "VETO", "과열 · 추격 금지"
        reasons.append("RSI %.1f + 20일선 대비 +%.1f%% — 추격 매수 금지" % (rsi, gap20 or 0))
        veto = True
    elif rsi <= 30:
        verdict, label = "WATCH", "과매도 · 분할 관찰"
        reasons.append("RSI %.1f — 과매도 구간, 한 번에 사지 않고 분할" % rsi)
    elif ma20 is not None and ma60 is not None and price > ma20 > ma60:
        verdict, label = "UP", "상승 배열"
        reasons.append("가격 > 20일선 > 60일선 — 추세 유지")
    elif ma20 is not None and ma60 is not None and price < ma20 < ma60:
        verdict, label = "DOWN", "하락 배열"
        reasons.append("가격 < 20일선 < 60일선 — 반등 확인 전 신규 매수 보류")
    else:
        verdict, label = "HOLD", "중립 · 관망"
        reasons.append("추세 배열 뚜렷하지 않음 — 기존 계획만 유지")
    if gap60 is not None and gap60 <= -20:
        reasons.append("60일선 대비 %.1f%% — 낙폭 큼, 손절선 먼저 확인" % gap60)
    return {"symbol": sym, "verdict": verdict, "label": label, "reasons": reasons,
            "veto": veto, "price": q(price), "rsi14": q(rsi, 1),
            "gap20_pct": q(gap20, 1), "gap60_pct": q(gap60, 1),
            "change_pct": q(chg, 2), "data_as_of": s.get("data_as_of")}


def build_payload():
    ws = read_json(WATCHLIST)
    if not isinstance(ws, dict) or not (ws.get("symbols") or []):
        return None, "watchlist_snapshot 없음 또는 종목 0건 — 기존 스냅샷 유지"
    rows = [decide(s) for s in ws["symbols"] if isinstance(s, dict)]
    if not rows:
        return None, "종목 판정 결과 0건 — 기존 스냅샷 유지"
    veto_rows = [r for r in rows if r.get("veto")]
    warn_rows = [r for r in rows if r.get("verdict") == "HOLD" and "자료 없음" in r.get("label", "")]

    # 기준일: 종목별 data_as_of 중 가장 오래된 날
    dates = [r.get("data_as_of") for r in rows if r.get("data_as_of")]
    oldest = min(dates) if dates else None
    stale_days = None
    if oldest:
        try:
            stale_days = (date.today() - date.fromisoformat(oldest)).days
        except Exception:
            stale_days = None

    plan = read_json(ICT_PLAN)
    plan_days = len(plan.get("days") or []) if isinstance(plan, dict) else 0
    plan_enabled = bool(plan.get("enabled")) if isinstance(plan, dict) else False

    warnings = []
    if stale_days is not None and stale_days > STALE_WARN_DAYS:
        warnings.append("일봉 기준일이 %d일 전(%s) — 값이 오래됐습니다" % (stale_days, oldest))
    if warn_rows:
        warnings.append("%d종목은 가격·RSI 자료가 비어 판단을 보류했습니다" % len(warn_rows))

    steps = [
        {"no": 1, "key": "today", "title": "오늘 결정",
         "summary_ko": "%d종목 중 %d종목 추격 금지(VETO), %d종목 관찰" % (len(rows), len(veto_rows), len(rows) - len(veto_rows)),
         "items": [{"symbol": r["symbol"], "verdict": r["verdict"], "label": r["label"],
                    "reason_ko": r["reasons"][0] if r["reasons"] else ""} for r in rows]},
        {"no": 2, "key": "chart", "title": "실전 차트",
         "summary_ko": "심볼을 누르면 차트 프리셋과 함께 열립니다",
         "items": [{"symbol": r["symbol"], "href": "/invest?sym=%s&preset=SWING_TREND" % r["symbol"]} for r in rows]},
        {"no": 3, "key": "strategy", "title": "전략 · 자산",
         "summary_ko": "관심종목 %d개 · 추세 상승 %d · 하락 %d" % (
             len(rows), sum(1 for r in rows if r["verdict"] == "UP"), sum(1 for r in rows if r["verdict"] == "DOWN")),
         "items": [{"symbol": r["symbol"], "gap20_pct": r["gap20_pct"], "gap60_pct": r["gap60_pct"]} for r in rows]},
        {"no": 4, "key": "book", "title": "교재 · 복기",
         "summary_ko": ("ICT 30일 교재 %d일차 준비됨" % plan_days) if plan_days else "교재 사전계산 전입니다",
         "items": [{"days": plan_days, "enabled": plan_enabled, "href": "/invest?view=book"}]},
    ]
    payload = {
        "schema": SCHEMA,
        "ticket": "261221-INV-COCKPIT-SNAP",
        "ok": True,
        "status": "ready",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "source": {"watchlist": str(WATCHLIST.name), "watchlist_generated_at": ws.get("generated_at"),
                   "ict_plan": str(ICT_PLAN.name) if plan else None},
        "symbol_count": len(rows),
        "veto_count": len(veto_rows),
        "stale_days": stale_days,
        "data_as_of": oldest,
        "warnings": warnings,
        "steps": steps,
        "symbols": rows,
        "summary_ko": "오늘 결정: %s" % (" · ".join("%s %s" % (r["symbol"], r["label"]) for r in rows)),
    }
    return payload, ""


def atomic_write(path: Path, payload: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp%d" % os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def main():
    ap = argparse.ArgumentParser(description="투자앱 조종석 0토큰 사전계산")
    ap.add_argument("--dry-run", action="store_true", help="쓰지 않고 계산만")
    ap.add_argument("--status", action="store_true", help="현재 스냅샷 요약")
    ap.add_argument("--force", action="store_true", help="부하 게이트 무시")
    args = ap.parse_args()

    if args.status:
        cur = read_json(OUT)
        if not isinstance(cur, dict):
            print("STATUS 없음 (%s)" % OUT)
            return 1
        print("STATUS ok=%s veto=%s sym=%s stale_days=%s generated_at=%s" % (
            cur.get("ok"), cur.get("veto_count"), cur.get("symbol_count"),
            cur.get("stale_days"), cur.get("generated_at")))
        return 0

    if FLAG in ("0", "false", "off", "no"):
        print("DISABLED INVEST_COCKPIT_V1=0 — 아무것도 쓰지 않았습니다")
        return 0

    ld = loadavg1()
    if ld >= LOAD_MAX and not args.force:
        print("SKIP 부하 %.2f >= %.1f — 다음 회차로 미룹니다" % (ld, LOAD_MAX))
        return 0

    t0 = time.time()
    payload, why = build_payload()
    if payload is None:
        print("FAIL " + why, file=sys.stderr)
        return 1
    payload["build_ms"] = int((time.time() - t0) * 1000)
    if args.dry_run:
        print(json.dumps({k: payload[k] for k in ("ok", "veto_count", "symbol_count", "stale_days", "summary_ko")},
                         ensure_ascii=False))
        return 0
    try:
        atomic_write(OUT, payload)
    except Exception as exc:  # noqa: BLE001
        print("FAIL 쓰기 실패(%s) — 옛 스냅샷 유지" % type(exc).__name__, file=sys.stderr)
        return 1
    print("OK cockpit sym=%d veto=%d stale_days=%s build_ms=%d -> %s" % (
        payload["symbol_count"], payload["veto_count"], payload["stale_days"],
        payload["build_ms"], OUT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
