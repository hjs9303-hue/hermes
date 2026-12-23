#!/usr/bin/env python3
"""샤도우 투자 엔진 — 페이퍼 트레이딩 + 데이터 수집 + 학습 루프.

실제 계좌와 분리된 가상 계좌에서 매매를 시뮬레이션하고,
그 결과를 DB에 기록하여 분석/학습에 활용합니다.

사용법:
    python shadow_trading_engine.py run          # 가상 매매 실행
    python shadow_trading_engine.py report        # 누적 통계 리포트
    python shadow_trading_engine.py learn         # 학습 데이터 내보내기
    python shadow_trading_engine.py reset         # 데이터 초기화
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, "/home/fred9303/.hermes/scripts")

# ── 경로 설정 ──────────────────────────────────────────────────────
SHADOW_DIR = Path("/home/fred9303/.hermes/data/shadow")
SHADOW_DB = SHADOW_DIR / "shadow_trades.json"
SHADOW_LOG = SHADOW_DIR / "shadow_trades.log"
STATS_FILE = SHADOW_DIR / "shadow_stats.json"
LEARN_FILE = SHADOW_DIR / "learning_data.json"

DEFAULT_BALANCE = 100_000_000  # 1억 원 가상 초기 자본

# ── 유틸리티 ───────────────────────────────────────────────────────

def _ensure_dirs() -> None:
    SHADOW_DIR.mkdir(parents=True, exist_ok=True)


def _load_json(path: Path, default: Any = None) -> Any:
    if path.exists():
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return default if default is not None else []


def _save_json(path: Path, data: Any) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def _log(msg: str) -> None:
    _ensure_dirs()
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(SHADOW_LOG, "a", encoding="utf-8") as f:
        f.write(f"[{ts}] {msg}\n")


# ── 가상 계좌 ──────────────────────────────────────────────────────────────

class ShadowAccount:
    """가상 투자 계좌. 실제 돈과는 완전히 분리됨."""

    def __init__(self, initial_balance: float = DEFAULT_BALANCE):
        self.initial_balance = initial_balance
        self.balance = initial_balance
        self.positions: dict[str, dict] = {}  # symbol -> {qty, entry_price, side}
        self.trade_history: list[dict] = []

    def buy(self, symbol: str, price: float, qty: float) -> dict:
        """매수 주문 (시뮬레이션)."""
        cost = price * qty
        if cost > self.balance:
            return {"ok": False, "reason": "잔고 부족", "balance": self.balance}

        self.balance -= cost
        if symbol in self.positions:
            # 평균 단가 갱신
            pos = self.positions[symbol]
            total_qty = pos["qty"] + qty
            avg_price = (pos["entry_price"] * pos["qty"] + price * qty) / total_qty
            pos["qty"] = total_qty
            pos["entry_price"] = avg_price
        else:
            self.positions[symbol] = {"qty": qty, "entry_price": price, "side": "long"}

        trade = {
            "id": len(self.trade_history) + 1,
            "timestamp": datetime.now().isoformat(),
            "symbol": symbol,
            "side": "buy",
            "price": price,
            "qty": qty,
            "cost": cost,
            "balance_after": self.balance,
        }
        self.trade_history.append(trade)
        _log(f"매수 | {symbol} {qty}주 @ {price}원 | 잔고 {self.balance:,.0f}원")
        return {"ok": True, "trade": trade}

    def sell(self, symbol: str, price: float, qty: float | None = None) -> dict:
        """매도 주문 (시뮬레이션). qty 생략 시 전량 매도."""
        if symbol not in self.positions:
            return {"ok": False, "reason": "보유仓位 없음"}

        pos = self.positions[symbol]
        sell_qty = qty if qty is not None else pos["qty"]
        if sell_qty > pos["qty"]:
            return {"ok": False, "reason": "보유수량 부족", "available": pos["qty"]}

        proceeds = price * sell_qty
        self.balance += proceeds
        pnl = (price - pos["entry_price"]) * sell_qty

        trade = {
            "id": len(self.trade_history) + 1,
            "timestamp": datetime.now().isoformat(),
            "symbol": symbol,
            "side": "sell",
            "price": price,
            "qty": sell_qty,
            "proceeds": proceeds,
            "pnl": round(pnl, 2),
            "balance_after": self.balance,
        }
        self.trade_history.append(trade)
        _log(f"매도 | {symbol} {sell_qty}주 @ {price}원 | PnL {pnl:,.0f}원 | 잔고 {self.balance:,.0f}원")

        pos["qty"] -= sell_qty
        if pos["qty"] <= 0:
            del self.positions[symbol]

        return {"ok": True, "trade": trade}

    def snapshot(self) -> dict:
        """현재 계좌 상태 스냅샷."""
        total_value = self.balance
        for sym, pos in self.positions.items():
            # 실시간 가격은 외부에서 주입 (기본은 진입가)
            total_value += pos["qty"] * pos.get("mark_price", pos["entry_price"])

        return {
            "balance": round(self.balance, 2),
            "positions": dict(self.positions),
            "total_value": round(total_value, 2),
            "unrealized_pnl": round(total_value - self.initial_balance, 2),
            "trade_count": len(self.trade_history),
        }


# ── 페이퍼 트레이딩 실행 ───────────────────────────────────────────

def _resolve_price(symbol: str) -> float:
    """심볼에 해당하는 현재가 조회. 포트폴리오 targets에서 가져옴."""
    try:
        from portfolio_rebalance import load_targets
        targets = load_targets()
        return targets.get(symbol, {}).get("price", 0)
    except Exception:
        return 0.0


def _simulate_entry(account: ShadowAccount, symbol: str, price: float, qty_pct: float = 0.1) -> dict:
    """가상 진입 매수 — 초기 자본의 qty_pct 비율만큼 매수."""
    trade_value = account.initial_balance * qty_pct
    trade_qty = trade_value / price if price > 0 else 0
    if trade_qty <= 0:
        return {"ok": False, "reason": "유효하지 않은 가격", "symbol": symbol}
    r = account.buy(symbol, price, trade_qty)
    return r


def run_shadow_trades() -> list[str]:
    """가상 매매를 실행하고 결과 리스트를 반환합니다.

    실제 시장 데이터 대신 시뮬레이션 가격을 사용합니다.
    분석 봇의 판단을 기반으로 주문을 시뮬레이션합니다.
    """
    _ensure_dirs()
    account = ShadowAccount()
    results: list[str] = []

    # 1. 리밸런싱 시그널에서 가상 매매 생성
    try:
        from portfolio_rebalance import load_targets, DEVIATION_THRESHOLD
        targets = load_targets()
        for symbol, cfg in targets.items():
            current_pct = cfg.get("current_pct", cfg["target_pct"])
            target_pct = cfg["target_pct"]
            diff = current_pct - target_pct

            if abs(diff) >= DEVIATION_THRESHOLD:
                # 리밸런싱 시그널 → 비중 조정 주문 시뮬레이션
                price = cfg.get("price", 100)
                target_value = target_pct / 100 * account.initial_balance
                current_value = current_pct / 100 * account.initial_balance
                trade_value = target_value - current_value
                trade_qty = abs(trade_value) / price

                if trade_value > 0:
                    r = account.buy(symbol, price, trade_qty)
                else:
                    r = account.sell(symbol, price, trade_qty)

                status = "✅" if r["ok"] else "❌"
                action = "매수" if trade_value > 0 else "매도"
                results.append(
                    f"{status} 샤도우 {action} | {symbol} {trade_qty:.1f}주 @ {price}원 | {r.get('reason', '성공')}"
                )
    except Exception as e:
        results.append(f"⚠️ 리밸런싱 시그널 처리 중 오류: {e}")

    # 2. 손절/익절 시그널에서 가상 매매 실행
    try:
        from trail_alert import load_trail, STOP_MARGIN
        trail = load_trail()
        for symbol, cfg in trail.items():
            buy = cfg["buy_price"]
            stop = cfg["stop_loss"]
            profit = cfg["take_profit"]

            # 보유 포지션이 있으면 손절/익절 체크
            if symbol in account.positions:
                pos = account.positions[symbol]
                if stop <= buy * (1 - STOP_MARGIN / 100):
                    r = account.sell(symbol, stop)
                    results.append(
                        f"⛔ 샤도우 손절 | {symbol} @ {stop}원 | PnL {r['trade']['pnl']:,.0f}원"
                    )
                elif profit >= buy * (1 + STOP_MARGIN / 100):
                    r = account.sell(symbol, profit)
                    results.append(
                        f"✅ 샤도우 익절 | {symbol} @ {profit}원 | PnL {r['trade']['pnl']:,.0f}원"
                    )
            else:
                # 보유 포지션 없으면 → 현재가 기준으로 진입 시뮬레이션
                price = _resolve_price(symbol)
                if price and price > 0:
                    r = _simulate_entry(account, symbol, price)
                    if r["ok"]:
                        results.append(
                            f"🔄 샤도우 진입 | {symbol} {r['trade']['qty']:.1f}주 @ {price}원 | 잔고 {r['trade']['balance_after']:,.0f}원"
                        )
    except Exception as e:
        results.append(f"⚠️ 손절/익절 처리 중 오류: {e}")

    # 3. 결과 기록
    snapshot = account.snapshot()
    _save_json(SHADOW_DB, {
        "account": snapshot,
        "trades": account.trade_history,
        "updated_at": datetime.now().isoformat(),
    })

    # 4. 통계 업데이트
    _update_stats(snapshot, account.trade_history)

    return results


def _update_stats(snapshot: dict, trades: list[dict]) -> None:
    """누적 통계를 갱신합니다."""
    stats = _load_json(STATS_FILE, {
        "total_trades": 0,
        "win_trades": 0,
        "loss_trades": 0,
        "total_pnl": 0,
        "best_trade": None,
        "worst_trade": None,
        "streak_win": 0,
        "streak_loss": 0,
        "max_streak_win": 0,
        "max_streak_loss": 0,
    })

    # 최근 거래들의 PnL로 승패 판정
    for t in trades[-10:]:  # 최근 10건만 분석
        pnl = t.get("pnl", 0)
        if pnl > 0:
            stats["win_trades"] += 1
            stats["streak_win"] += 1
            stats["streak_loss"] = 0
        elif pnl < 0:
            stats["loss_trades"] += 1
            stats["streak_loss"] += 1
            stats["streak_win"] = 0
        stats["total_trades"] += 1
        stats["total_pnl"] = round(stats["total_pnl"] + pnl, 2)

        if stats["best_trade"] is None or pnl > stats["best_trade"]["pnl"]:
            stats["best_trade"] = {"symbol": t.get("symbol"), "pnl": pnl, "date": t.get("timestamp")}
        if stats["worst_trade"] is None or pnl < stats["worst_trade"]["pnl"]:
            stats["worst_trade"] = {"symbol": t.get("symbol"), "pnl": pnl, "date": t.get("timestamp")}

    stats["max_streak_win"] = max(stats["max_streak_win"], stats["streak_win"])
    stats["max_streak_loss"] = max(stats["max_streak_loss"], stats["streak_loss"])
    stats["updated_at"] = datetime.now().isoformat()
    _save_json(STATS_FILE, stats)


# ── 리포트 생성 ────────────────────────────────────────────────────────────

def generate_shadow_report() -> str:
    """샤도우 투자 누적 통계 리포트를 생성합니다."""
    stats = _load_json(STATS_FILE, {})
    db = _load_json(SHADOW_DB, {})
    account = db.get("account", {})

    lines = [
        "═══ 샤도우 투자 리포트 ═══",
        f"가상 자본: {account.get('initial_balance', DEFAULT_BALANCE):,.0f}원",
        f"현재 잔고: {account.get('balance', 0):,.0f}원",
        f"평가손익: {account.get('unrealized_pnl', 0):+,.0f}원",
        f"총 거래: {stats.get('total_trades', 0)}건",
        f"승/패: {stats.get('win_trades', 0)}승 {stats.get('loss_trades', 0)}패",
    ]

    win_rate = 0
    total = stats.get("total_trades", 0)
    if total > 0:
        win_rate = round(stats.get("win_trades", 0) / total * 100, 1)
    lines.append(f"승률: {win_rate}%")
    lines.append(f"총 PnL: {stats.get('total_pnl', 0):+,.0f}원")

    best = stats.get("best_trade")
    worst = stats.get("worst_trade")
    if best:
        lines.append(f"최고 거래: {best.get('symbol')} | PnL {best.get('pnl'):+,.0f}원")
    if worst:
        lines.append(f"최악 거래: {worst.get('symbol')} | PnL {worst.get('pnl'):+,.0f}원")

    lines.append(f"최장 연승: {stats.get('max_streak_win', 0)}연승")
    lines.append(f"최장 연패: {stats.get('max_streak_loss', 0)}연패")
    lines.append("═══════════════════════════")

    return "\n".join(lines)


# ── 학습 데이터 내보내기 ───────────────────────────────────────────

def export_learning_data() -> dict:
    """샤도우 거래 데이터를 학습용으로 내보냅니다.

    분석 봇이 이 데이터를 참고해 판단 로직을 개선합니다.
    """
    db = _load_json(SHADOW_DB, {})
    stats = _load_json(STATS_FILE, {})

    learning = {
        "generated_at": datetime.now().isoformat(),
        "summary": stats,
        "recent_trades": db.get("trades", [])[-20:],  # 최근 20건
        "insights": _generate_insights(stats, db.get("trades", [])),
    }

    _save_json(LEARN_FILE, learning)
    return learning


def _generate_insights(stats: dict, trades: list[dict]) -> list[str]:
    """거래 데이터에서 학습 인사이트를 추출합니다."""
    insights = []

    total = stats.get("total_trades", 0)
    if total == 0:
        return ["거래 데이터가 충분하지 않아 인사이트를 생성할 수 없습니다."]

    win_rate = stats.get("win_trades", 0) / total * 100

    if win_rate < 40:
        insights.append("승률이 40% 미만입니다. 진입 타이밍을 재검토해야 합니다.")
    elif win_rate < 60:
        insights.append("승률이 평균 이하입니다. 손절 규칙을 더 엄격히 적용해보세요.")
    else:
        insights.append("승률 양호. 현재 전략을 유지하되, 과적합 여부를 확인하세요.")

    worst = stats.get("worst_trade")
    if worst and worst.get("pnl", 0) < -500_000:
        insights.append(f"최악의 거래({worst.get('symbol')}) 손실이 50만원을 초과합니다. 포지션 사이징을 점검하세요.")

    if stats.get("max_streak_loss", 0) >= 3:
        insights.append("3회 이상 연패 시퀀스 발생. 감정적 매수를 방지하기 위해 휴식 규칙을 적용하세요.")

    return insights


# ── CLI ────────────────────────────────────────────────────────────

def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="샤도우 투자 엔진")
    parser.add_argument("action", choices=["run", "report", "learn", "reset"],
                        help="run: 가상 매매 실행 | report: 통계 리포트 | learn: 학습 데이터 내보내기 | reset: 리셋")
    args = parser.parse_args()

    if args.action == "run":
        results = run_shadow_trades()
        print("\n".join(results) if results else "가상 매매 실행 완료 (신규 거래 없음)")

    elif args.action == "report":
        print(generate_shadow_report())

    elif args.action == "learn":
        learning = export_learning_data()
        print(json.dumps(learning, ensure_ascii=False, indent=2))

    elif args.action == "reset":
        _ensure_dirs()
        for f in [SHADOW_DB, SHADOW_LOG, STATS_FILE, LEARN_FILE]:
            if f.exists():
                f.unlink()
        print("샤도우 데이터 초기화 완료")


if __name__ == "__main__":
    main()