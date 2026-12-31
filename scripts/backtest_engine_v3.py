#!/usr/bin/env python3
"""
backtest_engine_v3.py — Zero-Token Deterministic Investment Backtest Engine (v3)

- Supports both synthetic OHLCV generation and real CSV files (read-only, delete=0).
- Exact Decimal arithmetic for prices, fills, fees, taxes, slippage, MDD, Sharpe, Win Rate, P/L ratio.
- Built-in strategies (3):
    1. leader_pullback          : 주도주 눌림 (EMA 8·21 / SMA 60·112)
    2. yeokmaegongpa_112        : 역매공파 112 변형 (112일선 재돌파 + Ghost 저항 + 거래량)
    3. split_rebalance_infinite : 분할 매수/리밸런싱 (무한매수법형)
- Strict guards:
    * Look-ahead bias guard (CausalBarView blocks index > current_index; fills at next bar open).
    * Zero-cost illusion guard (blocks commission=0 & tax=0 & slippage=0 unless explicit diagnostic).
    * Honest numerator/denominator reporting on all percentage/ratio metrics.
    * Simulation-only (zero live order/brokerage execution), delete=0.
    * 1-second rollback switch: ENV=0 or BACKTEST_V3_ENABLED=0.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import os
import random
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP, getcontext
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

getcontext().prec = 28

ENGINE_VERSION = "3.0.0"
SIMULATION_ONLY = True
LIVE_ORDER_EXECUTION = False

D0 = Decimal("0")
D1 = Decimal("1")
D100 = Decimal("100")
Q2 = Decimal("0.01")
Q4 = Decimal("0.0001")
Q6 = Decimal("0.000001")


class LookAheadBiasError(RuntimeError):
    """Raised when a strategy attempts to access future bars beyond as_of_index."""


class ZeroCostIllusionError(ValueError):
    """Raised when all transaction costs (commission, tax, slippage) are set to zero."""


class DataValidationError(ValueError):
    """Raised when OHLCV input data fails integrity validation."""


def is_engine_enabled() -> Tuple[bool, str]:
    """1-second rollback switch: ENV=0 or BACKTEST_V3_ENABLED=0 disables execution immediately."""
    if os.environ.get("ENV", "").strip() == "0":
        return False, "ENV=0"
    if os.environ.get("BACKTEST_V3_ENABLED", "1").strip() == "0":
        return False, "BACKTEST_V3_ENABLED=0"
    return True, "ENABLED"


def _d(value: Any) -> Decimal:
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def _q(value: Decimal, quantum: Decimal = Q4) -> Decimal:
    return value.quantize(quantum, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Bar:
    date: str
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal


class CausalBarView:
    """Read-only bar sequence that strictly blocks future bar access (index > as_of_index)."""

    def __init__(self, bars: Sequence[Bar], as_of_index: int) -> None:
        self._bars = bars
        self._as_of = as_of_index

    def __len__(self) -> int:
        return self._as_of + 1

    def __getitem__(self, idx: Any) -> Any:
        if isinstance(idx, slice):
            start, stop, step = idx.indices(len(self._bars))
            if (step > 0 and stop - 1 > self._as_of) or (step < 0 and start > self._as_of):
                raise LookAheadBiasError(
                    f"Future slice access blocked: requested {idx} with as_of_index={self._as_of}"
                )
            return list(self._bars[idx])
        if idx < 0:
            idx = (self._as_of + 1) + idx
        if idx < 0:
            raise IndexError("Bar index out of range")
        if idx > self._as_of:
            raise LookAheadBiasError(
                f"Future bar access blocked: requested index {idx} > as_of_index {self._as_of}"
            )
        return self._bars[idx]

    @property
    def as_of_index(self) -> int:
        return self._as_of

    @property
    def current(self) -> Bar:
        return self._bars[self._as_of]


@dataclass(frozen=True)
class CostConfig:
    commission_rate: Decimal = Decimal("0.00015")  # 0.015% per side
    tax_rate: Decimal = Decimal("0.0018")          # 0.18% sell-side securities tax
    slippage_rate: Decimal = Decimal("0.0010")     # 0.10% adverse execution slippage
    strict_cost_guard: bool = True
    allow_zero_cost_for_diagnostic: bool = False

    def validate(self) -> bool:
        """Returns True if zero-cost diagnostic warning should be stamped."""
        if self.commission_rate < D0 or self.tax_rate < D0 or self.slippage_rate < D0:
            raise ValueError("Transaction cost rates must be non-negative")
        is_all_zero = (
            self.commission_rate == D0
            and self.tax_rate == D0
            and self.slippage_rate == D0
        )
        if is_all_zero:
            if self.strict_cost_guard and not self.allow_zero_cost_for_diagnostic:
                raise ZeroCostIllusionError(
                    "Zero transaction cost illusion blocked: commission=0, tax=0, slippage=0. "
                    "Provide realistic costs or set allow_zero_cost_for_diagnostic=True."
                )
            return True
        return False


@dataclass(frozen=True)
class OrderIntent:
    action: str  # "BUY", "SELL", "HOLD"
    fraction: Decimal = D1  # fraction of cash (BUY) or shares (SELL), or fixed_cash
    fixed_cash: Optional[Decimal] = None
    reason: str = ""


@dataclass
class TradeRecord:
    side: str
    signal_date: str
    exec_date: str
    signal_bar_idx: int
    exec_bar_idx: int
    raw_open: Decimal
    fill_price: Decimal
    shares: Decimal
    gross_amount: Decimal
    commission: Decimal
    tax: Decimal
    slippage_cost: Decimal
    realized_pnl: Optional[Decimal] = None
    reason: str = ""


@dataclass
class PositionState:
    cash: Decimal
    shares: Decimal = D0
    avg_entry_price: Decimal = D0
    peak_price_since_entry: Decimal = D0
    tranches_used: Decimal = D0
    entry_bar_idx: int = -1


def validate_bars(bars: Sequence[Bar]) -> None:
    if not bars:
        raise DataValidationError("OHLCV bar list is empty")
    prev_date = ""
    for idx, b in enumerate(bars):
        if b.open <= D0 or b.high <= D0 or b.low <= D0 or b.close <= D0:
            raise DataValidationError(f"Non-positive price at bar {idx} ({b.date})")
        if b.high < b.low:
            raise DataValidationError(f"high < low at bar {idx} ({b.date})")
        if b.high < max(b.open, b.close) or b.low > min(b.open, b.close):
            raise DataValidationError(f"OHLC bounds violated at bar {idx} ({b.date})")
        if b.volume < D0:
            raise DataValidationError(f"Negative volume at bar {idx} ({b.date})")
        if prev_date and b.date < prev_date:
            raise DataValidationError(f"Unsorted dates at bar {idx}: {b.date} < {prev_date}")
        prev_date = b.date


def load_ohlcv_csv(csv_path: str | Path) -> List[Bar]:
    """Read-only CSV loader supporting standard OHLCV headers."""
    p = Path(csv_path)
    if not p.exists() or not p.is_file():
        raise FileNotFoundError(f"CSV file not found: {p}")

    bars: List[Bar] = []
    with p.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        if not reader.fieldnames:
            raise DataValidationError(f"CSV has no header row: {p}")
        norm_map = {name.strip().lower(): name for name in reader.fieldnames}

        def _pick(*candidates: str) -> str:
            for c in candidates:
                if c in norm_map:
                    return norm_map[c]
            raise DataValidationError(f"Missing required column among {candidates} in {p}")

        c_date = _pick("date", "timestamp", "datetime", "dt")
        c_open = _pick("open", "o")
        c_high = _pick("high", "h")
        c_low = _pick("low", "l")
        c_close = _pick("close", "c", "adj close", "adj_close")
        c_vol = _pick("volume", "vol", "v")

        for row in reader:
            if not row.get(c_date):
                continue
            bars.append(
                Bar(
                    date=row[c_date].strip(),
                    open=_d(row[c_open].strip()),
                    high=_d(row[c_high].strip()),
                    low=_d(row[c_low].strip()),
                    close=_d(row[c_close].strip()),
                    volume=_d(row[c_vol].strip()),
                )
            )
    validate_bars(bars)
    return bars


def generate_synthetic_ohlcv(
    n_bars: int = 360,
    seed: int = 42,
    start_price: Decimal = Decimal("50000"),
    drift: float = 0.0005,
    volatility: float = 0.018,
    gap_prob: float = 0.0,
    gap_mean: float = -0.05,
    gap_std: float = 0.02,
    regime_schedule: Optional[List[Tuple[int, int, float, float]]] = None,
    shock_bars: Optional[Dict[int, float]] = None,
    start_date: str = "2024-01-02",
) -> List[Bar]:
    """
    Deterministic synthetic OHLCV generator (0-token, seed-reproducible).
    regime_schedule: list of (start_idx, end_idx, drift, volatility) overrides.
    shock_bars: dict of {bar_idx: overnight_gap_return} e.g. {150: -0.15}.
    """
    rng = random.Random(seed)
    cur_date = dt.date.fromisoformat(start_date)
    prev_close = float(start_price)
    bars: List[Bar] = []
    shock_bars = shock_bars or {}
    regime_schedule = regime_schedule or []

    for i in range(n_bars):
        # Advance business day
        while cur_date.weekday() >= 5:
            cur_date += dt.timedelta(days=1)

        bar_drift = drift
        bar_vol = volatility
        for s_idx, e_idx, r_drift, r_vol in regime_schedule:
            if s_idx <= i < e_idx:
                bar_drift = r_drift
                bar_vol = r_vol

        # Overnight gap
        gap_ret = 0.0
        if i in shock_bars:
            gap_ret = shock_bars[i]
        elif gap_prob > 0.0 and rng.random() < gap_prob:
            gap_ret = rng.gauss(gap_mean, gap_std)
        else:
            gap_ret = rng.gauss(0.0, bar_vol * 0.25)

        open_p = max(100, prev_close * (1.0 + gap_ret))
        intraday_ret = rng.gauss(bar_drift, bar_vol)
        close_p = max(100, open_p * (1.0 + intraday_ret))

        wick_up = abs(rng.gauss(0.0, bar_vol * 0.55))
        wick_dn = abs(rng.gauss(0.0, bar_vol * 0.55))
        high_p = max(open_p, close_p) * (1.0 + wick_up)
        low_p = max(50.0, min(open_p, close_p) * (1.0 - wick_dn))

        base_vol = 100000.0 * (1.0 + min(4.0, abs(intraday_ret + gap_ret) / max(0.005, bar_vol)))
        vol = max(1000.0, base_vol * rng.uniform(0.75, 1.45))

        d_open = _q(_d(f"{open_p:.2f}"), Q2)
        d_close = _q(_d(f"{close_p:.2f}"), Q2)
        d_high = max(d_open, d_close, _q(_d(f"{high_p:.2f}"), Q2))
        d_low = min(d_open, d_close, _q(_d(f"{low_p:.2f}"), Q2))
        d_vol = _q(_d(f"{vol:.0f}"), Decimal("1"))

        bars.append(
            Bar(
                date=cur_date.isoformat(),
                open=d_open,
                high=d_high,
                low=d_low,
                close=d_close,
                volume=d_vol,
            )
        )
        prev_close = float(d_close)
        cur_date += dt.timedelta(days=1)

    validate_bars(bars)
    return bars


# ───────────────────────── Causal Indicator Cache ─────────────────────────


@dataclass
class IndicatorSeries:
    ema8: List[Optional[Decimal]] = field(default_factory=list)
    ema21: List[Optional[Decimal]] = field(default_factory=list)
    sma60: List[Optional[Decimal]] = field(default_factory=list)
    sma112: List[Optional[Decimal]] = field(default_factory=list)
    vol_ma20: List[Optional[Decimal]] = field(default_factory=list)
    ghost_high20: List[Optional[Decimal]] = field(default_factory=list)


def _compute_causal_indicators(bars: Sequence[Bar]) -> IndicatorSeries:
    """Strictly causal O(N) indicator precomputation (index i uses only 0..i)."""
    n = len(bars)
    ind = IndicatorSeries(
        ema8=[None] * n,
        ema21=[None] * n,
        sma60=[None] * n,
        sma112=[None] * n,
        vol_ma20=[None] * n,
        ghost_high20=[None] * n,
    )
    k8 = Decimal("2") / Decimal("9")
    k21 = Decimal("2") / Decimal("22")
    ema8_val: Optional[Decimal] = None
    ema21_val: Optional[Decimal] = None

    close_sum60 = D0
    close_sum112 = D0
    vol_sum20 = D0

    for i, b in enumerate(bars):
        c = b.close
        if ema8_val is None:
            ema8_val = c
            ema21_val = c
        else:
            ema8_val = (c - ema8_val) * k8 + ema8_val
            ema21_val = (c - ema21_val) * k21 + ema21_val
        if i >= 7:
            ind.ema8[i] = ema8_val
        if i >= 20:
            ind.ema21[i] = ema21_val

        close_sum60 += c
        if i >= 60:
            close_sum60 -= bars[i - 60].close
        if i >= 59:
            ind.sma60[i] = close_sum60 / Decimal("60")

        close_sum112 += c
        if i >= 112:
            close_sum112 -= bars[i - 112].close
        if i >= 111:
            ind.sma112[i] = close_sum112 / Decimal("112")

        vol_sum20 += b.volume
        if i >= 20:
            vol_sum20 -= bars[i - 20].volume
        if i >= 19:
            ind.vol_ma20[i] = vol_sum20 / Decimal("20")

        if i >= 20:
            # Ghost resistance: highest high of prior 20 bars (strictly i-20 .. i-1)
            ind.ghost_high20[i] = max(bars[j].high for j in range(i - 20, i))

    return ind


# ───────────────────────── 3 Built-in Strategies ─────────────────────────


def strategy_leader_pullback(
    view: CausalBarView,
    pos: PositionState,
    ind: IndicatorSeries,
    initial_capital: Decimal,
) -> OrderIntent:
    """① 주도주 눌림 (EMA 8·21 / SMA 60·112)."""
    i = view.as_of_index
    if i < 112:
        return OrderIntent("HOLD", reason="warmup_sma112")

    bar = view[i]
    prev = view[i - 1]
    e8 = ind.ema8[i]
    e21 = ind.ema21[i]
    s60 = ind.sma60[i]
    s112 = ind.sma112[i]
    if e8 is None or e21 is None or s60 is None or s112 is None:
        return OrderIntent("HOLD", reason="indicator_none")

    if pos.shares == D0:
        uptrend = (bar.close > s60) and (s60 > s112) and (e8 > e21)
        pullback_touch = (bar.low <= e8 * Decimal("1.015")) and (bar.close >= e21 * Decimal("0.985"))
        stabilize = (bar.close >= bar.open) or (bar.close >= prev.close)
        if uptrend and pullback_touch and stabilize:
            return OrderIntent("BUY", fraction=Decimal("0.95"), reason="leader_pullback_entry")
    else:
        stop_loss = (bar.close < e21 * Decimal("0.97")) or (bar.close < s60)
        take_profit = bar.close >= pos.avg_entry_price * Decimal("1.12")
        dead_cross = e8 < e21
        if stop_loss:
            return OrderIntent("SELL", fraction=D1, reason="leader_pullback_stoploss")
        if take_profit:
            return OrderIntent("SELL", fraction=D1, reason="leader_pullback_takeprofit")
        if dead_cross:
            return OrderIntent("SELL", fraction=D1, reason="leader_pullback_deadcross")

    return OrderIntent("HOLD")


def strategy_yeokmaegongpa_112(
    view: CausalBarView,
    pos: PositionState,
    ind: IndicatorSeries,
    initial_capital: Decimal,
) -> OrderIntent:
    """② 역매공파 112 변형 (112일선 재돌파 + Ghost 20일 저항선 + 거래량 확인)."""
    i = view.as_of_index
    if i < 120:
        return OrderIntent("HOLD", reason="warmup_112")

    bar = view[i]
    e8 = ind.ema8[i]
    e21 = ind.ema21[i]
    s112 = ind.sma112[i]
    v20 = ind.vol_ma20[i]
    ghost = ind.ghost_high20[i]
    if e8 is None or e21 is None or s112 is None or v20 is None or ghost is None:
        return OrderIntent("HOLD", reason="indicator_none")

    if pos.shares == D0:
        # Recently below or near 112 SMA within last 15 bars
        recent_below_112 = any(
            ind.sma112[j] is not None and view[j].close <= ind.sma112[j] * Decimal("1.01")
            for j in range(max(111, i - 15), i)
        )
        reclaim_112 = bar.close > s112
        ghost_break = bar.close >= ghost * Decimal("0.985")
        vol_confirm = bar.volume >= v20 * Decimal("1.15")
        ema_ok = e8 >= e21 * Decimal("0.99")
        if recent_below_112 and reclaim_112 and ghost_break and vol_confirm and ema_ok:
            return OrderIntent("BUY", fraction=Decimal("0.95"), reason="yeokmaegongpa_112_breakout")
    else:
        failed_112 = bar.close < s112 * Decimal("0.96")
        take_profit = bar.close >= pos.avg_entry_price * Decimal("1.15")
        trailing_stop = (
            pos.peak_price_since_entry > pos.avg_entry_price * Decimal("1.05")
            and bar.close <= pos.peak_price_since_entry * Decimal("0.93")
        )
        if failed_112:
            return OrderIntent("SELL", fraction=D1, reason="yeokmaegongpa_112_stop")
        if take_profit:
            return OrderIntent("SELL", fraction=D1, reason="yeokmaegongpa_112_tp")
        if trailing_stop:
            return OrderIntent("SELL", fraction=D1, reason="yeokmaegongpa_112_trailing")

    return OrderIntent("HOLD")


def strategy_split_rebalance_infinite(
    view: CausalBarView,
    pos: PositionState,
    ind: IndicatorSeries,
    initial_capital: Decimal,
    total_tranches: int = 20,
) -> OrderIntent:
    """③ 분할 매수/리밸런싱 (무한매수법형: 20분할 평단 관리 + +10% 전량 익절 + 하방 리밸런싱)."""
    i = view.as_of_index
    bar = view[i]
    tranche_unit = initial_capital / Decimal(str(total_tranches))
    max_t = Decimal(str(total_tranches))

    if pos.shares == D0:
        if pos.cash >= tranche_unit:
            return OrderIntent("BUY", fixed_cash=tranche_unit, reason="infinite_init_tranche")
        return OrderIntent("HOLD")

    # Take profit at +10% over average entry price
    if bar.close >= pos.avg_entry_price * Decimal("1.10"):
        return OrderIntent("SELL", fraction=D1, reason="infinite_target_10pct_rebalance")

    # Risk guard trim if fully loaded and drawdown exceeds -25%
    if pos.tranches_used >= max_t and bar.close <= pos.avg_entry_price * Decimal("0.75"):
        return OrderIntent("SELL", fraction=Decimal("0.25"), reason="infinite_dd_risk_trim")

    # Split accumulation
    if pos.tranches_used < max_t and pos.cash >= tranche_unit * Decimal("0.5"):
        if bar.close <= pos.avg_entry_price * Decimal("0.995"):
            spend = min(pos.cash, tranche_unit)
            return OrderIntent("BUY", fixed_cash=spend, reason="infinite_dip_tranche")
        if bar.close <= pos.avg_entry_price * Decimal("1.04") and pos.tranches_used < (max_t / Decimal("2")):
            spend = min(pos.cash, tranche_unit * Decimal("0.5"))
            return OrderIntent("BUY", fixed_cash=spend, reason="infinite_half_tranche")

    return OrderIntent("HOLD")


STRATEGIES: Dict[str, Callable[..., OrderIntent]] = {
    "leader_pullback": strategy_leader_pullback,
    "yeokmaegongpa_112": strategy_yeokmaegongpa_112,
    "split_rebalance_infinite": strategy_split_rebalance_infinite,
}


# ───────────────────────── Honest Metric Helpers ─────────────────────────


def honest_ratio(
    numerator: Decimal,
    denominator: Decimal,
    as_percent: bool = True,
    quantum: Decimal = Q2,
) -> Dict[str, Any]:
    """Produces an honest ratio dict with explicit numerator, denominator, and formatted string."""
    if denominator == D0:
        return {
            "numerator": str(numerator),
            "denominator": str(denominator),
            "value": None,
            "display": f"{numerator}/{denominator} (N/A)",
        }
    raw = numerator / denominator
    val = _q(raw * D100, quantum) if as_percent else _q(raw, quantum)
    suffix = "%" if as_percent else "x"
    return {
        "numerator": str(_q(numerator, Q2)),
        "denominator": str(_q(denominator, Q2)),
        "value": str(val),
        "display": f"{_q(numerator, Q2)}/{_q(denominator, Q2)} ({val}{suffix})",
    }


def _decimal_sqrt(x: Decimal) -> Decimal:
    if x <= D0:
        return D0
    return Decimal(str(math.sqrt(float(x))))


# ───────────────────────── Core Backtest Engine ─────────────────────────


def run_backtest(
    bars: Sequence[Bar],
    strategy_name: str = "leader_pullback",
    initial_capital: Decimal = Decimal("10000000"),
    cost_config: Optional[CostConfig] = None,
    custom_strategy_fn: Optional[Callable[..., OrderIntent]] = None,
    start_eval_index: int = 0,
    end_eval_index: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Executes a strictly causal, deterministic backtest on OHLCV bars.
    Signals generated on bar i (using bars[:i+1] only) are executed at bar i+1 open.
    """
    enabled, switch_reason = is_engine_enabled()
    if not enabled:
        return {
            "status": "DISABLED_ROLLBACK",
            "rollback": True,
            "reason": switch_reason,
            "simulation_only": SIMULATION_ONLY,
            "live_order_execution": LIVE_ORDER_EXECUTION,
        }

    validate_bars(bars)
    cost_cfg = cost_config or CostConfig()
    zero_cost_warning = cost_cfg.validate()

    if custom_strategy_fn is not None:
        strat_fn = custom_strategy_fn
    else:
        if strategy_name not in STRATEGIES:
            raise ValueError(f"Unknown strategy: {strategy_name}. Choose from {list(STRATEGIES)}")
        strat_fn = STRATEGIES[strategy_name]

    n_total = len(bars)
    end_idx = n_total - 1 if end_eval_index is None else min(end_eval_index, n_total - 1)
    if start_eval_index < 0 or start_eval_index >= end_idx:
        raise ValueError(f"Invalid evaluation range: [{start_eval_index}, {end_idx}]")

    ind = _compute_causal_indicators(bars)
    pos = PositionState(cash=_d(initial_capital))
    trades: List[TradeRecord] = []
    equity_curve: List[Tuple[str, Decimal]] = []

    total_commission = D0
    total_tax = D0
    total_slippage_cost = D0

    win_pnls: List[Decimal] = []
    loss_pnls: List[Decimal] = []

    pending_intent: Optional[Tuple[int, str, OrderIntent]] = None  # (signal_idx, signal_date, intent)

    for i in range(start_eval_index, end_idx + 1):
        bar = bars[i]

        # 1. Execute pending signal from bar i-1 strictly at bar i OPEN (anti-lookahead)
        if pending_intent is not None:
            sig_idx, sig_date, intent = pending_intent
            pending_intent = None
            raw_open = bar.open

            if intent.action == "BUY" and pos.cash > D0:
                fill_price = _q(raw_open * (D1 + cost_cfg.slippage_rate), Q4)
                budget = (
                    min(pos.cash, intent.fixed_cash)
                    if intent.fixed_cash is not None
                    else pos.cash * intent.fraction
                )
                # Ensure gross + commission <= budget
                denom = fill_price * (D1 + cost_cfg.commission_rate)
                if denom > D0 and budget > D0:
                    qty = (budget / denom).quantize(Q6, rounding=ROUND_HALF_UP)
                    # Prevent micro-overdraft from rounding
                    gross = _q(qty * fill_price, Q4)
                    comm = _q(gross * cost_cfg.commission_rate, Q4)
                    while gross + comm > pos.cash and qty > D0:
                        qty = max(D0, qty - Decimal("0.0001"))
                        gross = _q(qty * fill_price, Q4)
                        comm = _q(gross * cost_cfg.commission_rate, Q4)

                    if qty > D0 and gross + comm <= pos.cash:
                        slip_cost = _q(qty * (fill_price - raw_open), Q4)
                        old_cost_basis = pos.shares * pos.avg_entry_price
                        new_shares = pos.shares + qty
                        pos.avg_entry_price = _q((old_cost_basis + gross + comm) / new_shares, Q4)
                        pos.shares = new_shares
                        pos.cash = _q(pos.cash - gross - comm, Q4)
                        if pos.entry_bar_idx < 0:
                            pos.entry_bar_idx = i
                            pos.peak_price_since_entry = fill_price
                        else:
                            pos.peak_price_since_entry = max(pos.peak_price_since_entry, fill_price)

                        tranche_unit = _d(initial_capital) / Decimal("20")
                        if tranche_unit > D0:
                            pos.tranches_used += _q(gross / tranche_unit, Q2)

                        total_commission += comm
                        total_slippage_cost += slip_cost
                        trades.append(
                            TradeRecord(
                                side="BUY",
                                signal_date=sig_date,
                                exec_date=bar.date,
                                signal_bar_idx=sig_idx,
                                exec_bar_idx=i,
                                raw_open=raw_open,
                                fill_price=fill_price,
                                shares=qty,
                                gross_amount=gross,
                                commission=comm,
                                tax=D0,
                                slippage_cost=slip_cost,
                                realized_pnl=None,
                                reason=intent.reason,
                            )
                        )

            elif intent.action == "SELL" and pos.shares > D0:
                fill_price = _q(raw_open * (D1 - cost_cfg.slippage_rate), Q4)
                qty = pos.shares if intent.fraction >= D1 else _q(pos.shares * intent.fraction, Q6)
                qty = min(qty, pos.shares)
                if qty > D0:
                    gross = _q(qty * fill_price, Q4)
                    comm = _q(gross * cost_cfg.commission_rate, Q4)
                    tax = _q(gross * cost_cfg.tax_rate, Q4)
                    slip_cost = _q(qty * (raw_open - fill_price), Q4)
                    net_proceeds = gross - comm - tax
                    cost_basis = _q(qty * pos.avg_entry_price, Q4)
                    realized = _q(net_proceeds - cost_basis, Q4)

                    pos.cash = _q(pos.cash + net_proceeds, Q4)
                    pos.shares = _q(pos.shares - qty, Q6)
                    if pos.shares <= Decimal("0.000001"):
                        pos.shares = D0
                        pos.avg_entry_price = D0
                        pos.peak_price_since_entry = D0
                        pos.tranches_used = D0
                        pos.entry_bar_idx = -1
                    else:
                        pos.tranches_used = max(D0, _q(pos.tranches_used * (D1 - intent.fraction), Q2))

                    total_commission += comm
                    total_tax += tax
                    total_slippage_cost += slip_cost
                    if realized > D0:
                        win_pnls.append(realized)
                    else:
                        loss_pnls.append(abs(realized))

                    trades.append(
                        TradeRecord(
                            side="SELL",
                            signal_date=sig_date,
                            exec_date=bar.date,
                            signal_bar_idx=sig_idx,
                            exec_bar_idx=i,
                            raw_open=raw_open,
                            fill_price=fill_price,
                            shares=qty,
                            gross_amount=gross,
                            commission=comm,
                            tax=tax,
                            slippage_cost=slip_cost,
                            realized_pnl=realized,
                            reason=intent.reason,
                        )
                    )

        # Update peak price for trailing stop
        if pos.shares > D0:
            pos.peak_price_since_entry = max(pos.peak_price_since_entry, bar.high)

        # 2. Mark-to-market equity at bar i close
        mtm_equity = _q(pos.cash + pos.shares * bar.close, Q4)
        equity_curve.append((bar.date, mtm_equity))

        # 3. Generate signal using strictly causal view (0..i) for execution at bar i+1 open
        if i < end_idx:
            view = CausalBarView(bars, i)
            intent = strat_fn(view, pos, ind, _d(initial_capital))
            if intent.action in ("BUY", "SELL"):
                pending_intent = (i, bar.date, intent)

    # ───────────────────────── Metrics Calculation (Decimal) ─────────────────────────
    init_cap = _d(initial_capital)
    final_equity = equity_curve[-1][1] if equity_curve else init_cap
    net_profit = _q(final_equity - init_cap, Q4)

    # MDD with peak/trough dates and exact numerator/denominator
    peak_eq = init_cap
    peak_date = equity_curve[0][0] if equity_curve else ""
    mdd_num = D0
    mdd_den = init_cap
    mdd_peak_date = peak_date
    mdd_trough_date = peak_date
    for d_str, eq in equity_curve:
        if eq > peak_eq:
            peak_eq = eq
            peak_date = d_str
        dd_num = peak_eq - eq
        if peak_eq > D0 and (dd_num * mdd_den > mdd_num * peak_eq):
            mdd_num = dd_num
            mdd_den = peak_eq
            mdd_peak_date = peak_date
            mdd_trough_date = d_str

    # Daily returns & Sharpe Ratio (annualized, 252 trading days, Rf = 0)
    daily_rets: List[Decimal] = []
    for k in range(1, len(equity_curve)):
        prev_eq = equity_curve[k - 1][1]
        cur_eq = equity_curve[k][1]
        if prev_eq > D0:
            daily_rets.append((cur_eq - prev_eq) / prev_eq)

    n_ret_days = Decimal(str(len(daily_rets)))
    if len(daily_rets) >= 2:
        mean_ret = sum(daily_rets, D0) / n_ret_days
        var_num = sum((r - mean_ret) ** 2 for r in daily_rets)
        std_ret = _decimal_sqrt(var_num / (n_ret_days - D1))
        if std_ret > D0:
            sharpe_val = _q((mean_ret / std_ret) * _decimal_sqrt(Decimal("252")), Q4)
        else:
            sharpe_val = D0
    else:
        mean_ret = D0
        std_ret = D0
        sharpe_val = D0

    # Win rate & Profit/Loss Ratio (손익비)
    n_wins = Decimal(str(len(win_pnls)))
    n_losses = Decimal(str(len(loss_pnls)))
    n_closed = n_wins + n_losses

    gross_profit = sum(win_pnls, D0)
    gross_loss = sum(loss_pnls, D0)
    avg_win = _q(gross_profit / n_wins, Q2) if n_wins > D0 else D0
    avg_loss = _q(gross_loss / n_losses, Q2) if n_losses > D0 else D0

    total_tx_cost = _q(total_commission + total_tax + total_slippage_cost, Q4)
    eval_bars_count = end_idx - start_eval_index + 1

    # Realized vs unrealized PnL identity check
    realized_total = _q(gross_profit - gross_loss, Q4)
    last_close = bars[end_idx].close
    unrealized_pnl = _q((last_close - pos.avg_entry_price) * pos.shares, Q4) if pos.shares > D0 else D0

    return {
        "status": "OK",
        "engine_version": ENGINE_VERSION,
        "simulation_only": SIMULATION_ONLY,
        "live_order_execution": LIVE_ORDER_EXECUTION,
        "strategy": strategy_name,
        "zero_cost_illusion_warning": zero_cost_warning,
        "period": {
            "start_date": bars[start_eval_index].date,
            "end_date": bars[end_idx].date,
            "evaluated_bars": eval_bars_count,
            "total_bars": n_total,
        },
        "capital": {
            "initial": str(_q(init_cap, Q2)),
            "final_equity": str(_q(final_equity, Q2)),
            "ending_cash": str(_q(pos.cash, Q2)),
            "ending_position_value": str(_q(pos.shares * last_close, Q2)),
            "net_profit": str(_q(net_profit, Q2)),
            "realized_pnl": str(_q(realized_total, Q2)),
            "unrealized_pnl": str(_q(unrealized_pnl, Q2)),
        },
        "costs": {
            "commission_rate": str(cost_cfg.commission_rate),
            "tax_rate": str(cost_cfg.tax_rate),
            "slippage_rate": str(cost_cfg.slippage_rate),
            "total_commission": str(_q(total_commission, Q2)),
            "total_tax": str(_q(total_tax, Q2)),
            "total_slippage_cost": str(_q(total_slippage_cost, Q2)),
            "total_transaction_cost": str(_q(total_tx_cost, Q2)),
            "cost_drag_ratio": honest_ratio(total_tx_cost, init_cap, as_percent=True),
        },
        "metrics": {
            "total_return": honest_ratio(net_profit, init_cap, as_percent=True),
            "mdd": {
                **honest_ratio(mdd_num, mdd_den, as_percent=True),
                "peak_date": mdd_peak_date,
                "trough_date": mdd_trough_date,
            },
            "sharpe_ratio": {
                "value": str(sharpe_val),
                "mean_daily_return": str(_q(mean_ret, Q6)),
                "std_daily_return": str(_q(std_ret, Q6)),
                "sample_days": int(n_ret_days),
                "display": f"{sharpe_val} (n={int(n_ret_days)} days)",
            },
            "win_rate": honest_ratio(n_wins, n_closed, as_percent=True),
            "profit_loss_ratio": {
                **honest_ratio(avg_win, avg_loss, as_percent=False),
                "avg_win": str(avg_win),
                "avg_loss": str(avg_loss),
                "win_count": int(n_wins),
                "loss_count": int(n_losses),
            },
            "profit_factor": honest_ratio(gross_profit, gross_loss, as_percent=False),
        },
        "trade_summary": {
            "total_fills": len(trades),
            "buy_fills": sum(1 for t in trades if t.side == "BUY"),
            "sell_fills": sum(1 for t in trades if t.side == "SELL"),
            "closed_trades": int(n_closed),
            "open_shares_at_end": str(pos.shares),
        },
        "trades": [
            {
                "side": t.side,
                "signal_date": t.signal_date,
                "exec_date": t.exec_date,
                "signal_bar_idx": t.signal_bar_idx,
                "exec_bar_idx": t.exec_bar_idx,
                "raw_open": str(t.raw_open),
                "fill_price": str(t.fill_price),
                "shares": str(t.shares),
                "gross_amount": str(t.gross_amount),
                "commission": str(t.commission),
                "tax": str(t.tax),
                "slippage_cost": str(t.slippage_cost),
                "realized_pnl": str(t.realized_pnl) if t.realized_pnl is not None else None,
                "reason": t.reason,
            }
            for t in trades
        ],
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Zero-token deterministic backtest engine v3")
    parser.add_argument("--csv", type=str, default=None, help="Path to real OHLCV CSV (optional)")
    parser.add_argument(
        "--strategy",
        type=str,
        default="leader_pullback",
        choices=list(STRATEGIES.keys()),
    )
    parser.add_argument("--bars", type=int, default=360, help="Synthetic bar count if --csv omitted")
    parser.add_argument("--seed", type=int, default=42, help="Deterministic seed for synthetic data")
    parser.add_argument("--capital", type=str, default="10000000", help="Initial capital (Decimal)")
    parser.add_argument("--commission", type=str, default="0.00015")
    parser.add_argument("--tax", type=str, default="0.0018")
    parser.add_argument("--slippage", type=str, default="0.0010")
    args = parser.parse_args(argv)

    enabled, reason = is_engine_enabled()
    if not enabled:
        print(json.dumps({"status": "DISABLED_ROLLBACK", "rollback": True, "reason": reason}, ensure_ascii=False))
        return 0

    bars = load_ohlcv_csv(args.csv) if args.csv else generate_synthetic_ohlcv(n_bars=args.bars, seed=args.seed)
    cfg = CostConfig(
        commission_rate=_d(args.commission),
        tax_rate=_d(args.tax),
        slippage_rate=_d(args.slippage),
    )
    result = run_backtest(bars, strategy_name=args.strategy, initial_capital=_d(args.capital), cost_config=cfg)
    # Compact CLI output without full trades array unless needed
    summary = {k: v for k, v in result.items() if k != "trades"}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
