#!/usr/bin/env python3
"""
Muhan Maesoo Backtester Service (무한매수법 과거 시뮬레이터 내재화)

외부 MKS 사이트 의존 없이 헤르메스 서버에서 과거 일봉으로 직접 시뮬레이션한다.
계산은 ``libs.backtest.unified_engine.run_lao_v4`` 한 곳에서만 이루어지므로
서비스(backtest_service)·CLI·레이더와 같은 숫자가 나온다.

기존 호출부(invest_performance.py) 호환을 위해 ``run_infinite_backtest`` 의
인자와 반환 키는 그대로 두고, 지표만 추가했다:
  기존: status, ticker, period, initial_cash, final_equity, total_return_pct,
        completed_cycles, max_drawdown_pct, current_holding, recent_cycles, equity_curve
  추가: cagr_pct, sharpe, profit_factor, win_rate_pct, total_trades, closed_trades,
        avg_win_pct, avg_loss_pct, expectancy_pct, avg_hold_days

2026-12-11 이전 버전의 문제:
  * 매일 무조건 1회분 매수 → 회차(T)가 40에 닿으면 영원히 정지 (사이클 재시작 없음)
  * 평단이 아니라 '당일 종가'에 목표가를 걸어 매도가 사실상 발생하지 않거나,
    별%가 0 이하로 내려가면 즉시 매도되는 착시
  * 승률·PF·샤프·CAGR 없음 (수익률·MDD·익절횟수만)
"""
from __future__ import annotations

import json
import logging
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger("infinite_backtest")

_HERMES_ROOT = Path(__file__).resolve().parents[2]
if str(_HERMES_ROOT) not in sys.path:
    sys.path.insert(0, str(_HERMES_ROOT))

PERIOD_DAYS = {
    "1m": 31,
    "3m": 92,
    "6m": 183,
    "6mo": 183,
    "1y": 366,
    "2y": 731,
    "3y": 1096,
    "5y": 1826,
    "10y": 3653,
    "max": 7305,
}


def _period_to_start(period: str) -> str:
    days = PERIOD_DAYS.get(str(period).lower(), 366)
    return (date.today() - timedelta(days=days)).isoformat()


def run_infinite_backtest(
    ticker: str = "TQQQ",
    initial_cash: float = 20000.0,
    divisions: int = 40,
    target_profit_rate: float = 0.10,
    period: str = "1y",
    fee_bps: float = 2.0,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> Dict[str, Any]:
    """라오어 무한매수법 4.0 백테스트 (unified engine 위임)."""
    try:
        from libs.backtest.prices import load_bars
        from libs.backtest.unified_engine import run_lao_v4

        start = start_date or _period_to_start(period)
        end = end_date or date.today().isoformat()
        bars = load_bars(ticker, start, end)
        if len(bars) < 10:
            raise ValueError(f"시세 데이터가 부족합니다: {ticker} ({len(bars)}봉)")

        res = run_lao_v4(
            bars,
            initial_cash=initial_cash,
            divisions=divisions,
            target_pct=target_profit_rate * 100.0,
            fee_bps=fee_bps,
        )
        m = res["metrics"]
        op = m.get("open_position") or {}

        cycles = [
            {
                "cycle": i + 1,
                "exit_date": c["exit_date"],
                "exit_price": c["exit_price"],
                "shares": c["qty"],
                "profit_usd": c["pnl"],
                "profit_pct": c["pnl_pct"],
                "hold_days": c["hold_days"],
            }
            for i, c in enumerate(res["closed"])
        ]

        eq = res["equity"]
        step = max(1, len(eq) // 25)
        sampled = [{"date": e["date"], "equity": e["value"]} for e in eq[::step]]
        if sampled and sampled[-1]["date"] != eq[-1]["date"]:
            sampled.append({"date": eq[-1]["date"], "equity": eq[-1]["value"]})

        return {
            "status": "success",
            "ticker": ticker.upper(),
            "period": f"{eq[0]['date']} ~ {eq[-1]['date']} ({len(eq)}거래일)",
            "initial_cash": round(initial_cash, 2),
            "final_equity": m["final_value"],
            "total_return_pct": m["total_return_pct"],
            "completed_cycles": m["closed_trades"],
            "max_drawdown_pct": m["mdd_pct"],
            "cagr_pct": m["cagr_pct"],
            "sharpe": m["sharpe"],
            "win_rate_pct": m["win_rate_pct"],
            "profit_factor": m["profit_factor"],
            "profit_factor_infinite": m["profit_factor_infinite"],
            "total_trades": m["total_trades"],
            "closed_trades": m["closed_trades"],
            "avg_win_pct": m["avg_win_pct"],
            "avg_loss_pct": m["avg_loss_pct"],
            "expectancy_pct": m["expectancy_pct"],
            "avg_hold_days": m["avg_hold_days"],
            "divisions": divisions,
            "target_profit_rate": target_profit_rate,
            "fee_bps": fee_bps,
            "current_holding": {
                "shares": op.get("shares", 0.0),
                "avg_price": op.get("avg_price", 0.0),
                "current_price": op.get("last_price"),
                "unrealized_pct": op.get("unrealized_pct"),
                "t_count": m.get("t_buys"),
                "per_division": m.get("per_division"),
            },
            "recent_cycles": cycles[-10:],
            "equity_curve": sampled,
        }
    except Exception as e:  # noqa: BLE001 - caller expects {"status": "error"}
        logger.error(f"Backtest failed: {e}")
        return {"status": "error", "message": str(e)}


if __name__ == "__main__":
    periods = sys.argv[1:] or ["TSLA", "NVDA"]
    out = {}
    for t in periods[:1] if len(periods) == 1 and "," in periods[0] else periods:
        for sym in t.split(","):
            out[sym] = run_infinite_backtest(sym, 20000, 40, 0.10, "2y")
    print(json.dumps(out, ensure_ascii=False, indent=2))
