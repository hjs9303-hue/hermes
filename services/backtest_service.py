"""
Backtest Service — V4 Infinite Buy & VR Strategy Backtesting.

The heavy lifting lives in ``libs.backtest.unified_engine`` so that the API, the
CLI, ``scripts/chabun_live_radar.py`` and the infinite-buy script all use one
calculation path and one metric implementation.

What changed on 2026-12-11 (audit REQ-2026-12-11-BACKTEST):
* VR 5.0 backtest used to raise ``TypeError`` on every call (VR5State was built
  with G/band_pct/total_invested and compute_signal got a cycle_date kwarg the
  engine does not accept). It now drives the engine's real cycle API.
* V4 backtest froze after the first 40 buys: reverse mode forced ``t_buys`` to
  ``divisions`` and the cycle-restart condition needed ``shares <= 0``, so no
  further trade ever happened. Cycles now complete and restart.
* ``win_rate`` was ``SELL cash_change > 0 / all trades`` = always ~34%, which is
  meaningless. It is now realised round-trip P&L based, and profit factor,
  expectancy, exposure, payoff ratio and closed-trade counts are reported too.
* CAGR used the requested end date instead of the last bar actually loaded.

Kept for compatibility: async methods, ``BacktestResult`` fields and
``get_backtest_service()``.
"""
import asyncio
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Optional

from libs.core.hermes_logging import get_logger

logger = get_logger(__name__)

# unified engine lives in ~/.hermes/libs/backtest
_HERMES_ROOT = Path(__file__).resolve().parents[1]
if str(_HERMES_ROOT) not in sys.path:
    sys.path.insert(0, str(_HERMES_ROOT))

from libs.backtest import unified_engine as ue  # noqa: E402
from libs.backtest.prices import load_bars  # noqa: E402


@dataclass(frozen=True)
class BacktestResult:
    """Unified backtest result container."""

    strategy: str
    symbol: str
    start_date: str
    end_date: str
    initial_cash: float
    final_value: float
    total_return_pct: float
    cagr: float
    max_drawdown_pct: float
    sharpe_ratio: float
    win_rate: float
    total_trades: int
    equity_curve: list[dict] = field(default_factory=list)
    trade_log: list[dict] = field(default_factory=list)
    params: dict = field(default_factory=dict)
    # --- added 2026-12-11 -------------------------------------------------
    profit_factor: Optional[float] = None
    closed_trades: int = 0
    avg_win_pct: Optional[float] = None
    avg_loss_pct: Optional[float] = None
    payoff_ratio: Optional[float] = None
    expectancy_pct: Optional[float] = None
    exposure_pct: Optional[float] = None
    sortino_ratio: Optional[float] = None
    calmar_ratio: Optional[float] = None
    open_position: Optional[dict] = None
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        """Serialize for API response."""
        return {
            "strategy": self.strategy,
            "symbol": self.symbol,
            "start_date": self.start_date,
            "end_date": self.end_date,
            "initial_cash": self.initial_cash,
            "final_value": self.final_value,
            "total_return_pct": self.total_return_pct,
            "cagr": self.cagr,
            "max_drawdown_pct": self.max_drawdown_pct,
            "sharpe_ratio": self.sharpe_ratio,
            "win_rate": self.win_rate,
            "total_trades": self.total_trades,
            "profit_factor": self.profit_factor,
            "closed_trades": self.closed_trades,
            "avg_win_pct": self.avg_win_pct,
            "avg_loss_pct": self.avg_loss_pct,
            "payoff_ratio": self.payoff_ratio,
            "expectancy_pct": self.expectancy_pct,
            "exposure_pct": self.exposure_pct,
            "sortino_ratio": self.sortino_ratio,
            "calmar_ratio": self.calmar_ratio,
            "open_position": self.open_position,
            "warnings": self.warnings,
            "equity_curve": self.equity_curve,
            "trade_log": self.trade_log,
            "params": self.params,
        }


def _to_backtest_result(kind: str, symbol: str, initial_cash: float, res: dict) -> BacktestResult:
    m = res["metrics"]
    equity = res["equity"]
    return BacktestResult(
        strategy=kind,
        symbol=symbol.upper(),
        start_date=equity[0]["date"] if equity else "",
        end_date=equity[-1]["date"] if equity else "",
        initial_cash=round(initial_cash, 2),
        final_value=m.get("final_value", initial_cash),
        total_return_pct=m.get("total_return_pct", 0.0),
        cagr=m.get("cagr_pct") if m.get("cagr_pct") is not None else 0.0,
        max_drawdown_pct=m.get("mdd_pct", 0.0),
        sharpe_ratio=m.get("sharpe") if m.get("sharpe") is not None else 0.0,
        win_rate=m.get("win_rate_pct") if m.get("win_rate_pct") is not None else 0.0,
        total_trades=m.get("total_trades", 0),
        equity_curve=equity,
        trade_log=res["trades"],
        params=res["params"],
        profit_factor=m.get("profit_factor"),
        closed_trades=m.get("closed_trades", 0),
        avg_win_pct=m.get("avg_win_pct"),
        avg_loss_pct=m.get("avg_loss_pct"),
        payoff_ratio=m.get("payoff_ratio"),
        expectancy_pct=m.get("expectancy_pct"),
        exposure_pct=m.get("exposure_pct"),
        sortino_ratio=m.get("sortino"),
        calmar_ratio=m.get("calmar"),
        open_position=m.get("open_position"),
        warnings=(
            ["profit_factor is infinite: no losing round trips (strategy has no stop-loss and only exits at target)"]
            if m.get("profit_factor_infinite")
            else []
        ),
    )


class BacktestService:
    """Orchestrates backtests using the shared unified engine."""

    async def _fetch_history(self, symbol: str, start_date: str, end_date: str):
        """Legacy helper: return a pandas DataFrame of daily closes."""
        loop = asyncio.get_event_loop()

        def _sync():
            import pandas as pd

            bars = load_bars(symbol, start_date, end_date)
            return pd.DataFrame(
                [{"Date": b["date"], "close": b["close"], "volume": b["volume"]} for b in bars]
            )

        return await loop.run_in_executor(None, _sync)

    async def _run(self, fn, *args, **kwargs):
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, lambda: fn(*args, **kwargs))

    # =====================================================================
    # V4 Infinite Buy Backtest
    # =====================================================================
    async def run_v4_backtest(
        self,
        symbol: str = "TQQQ",
        start_date: str = "2022-01-01",
        end_date: Optional[str] = None,
        initial_cash: float = 100000.0,
        divisions: int = 40,
        target_pct: float = 15.0,
        fee_bps: float = 2.0,
    ) -> BacktestResult:
        end_date = end_date or date.today().isoformat()
        logger.info(
            "Starting V4 backtest",
            symbol=symbol,
            start=start_date,
            end=end_date,
            cash=initial_cash,
            divisions=divisions,
        )
        bars = await self._run(load_bars, symbol, start_date, end_date)
        res = await self._run(
            ue.run_lao_v4,
            bars,
            initial_cash=initial_cash,
            divisions=divisions,
            target_pct=target_pct,
            fee_bps=fee_bps,
        )
        return _to_backtest_result("V4_INFINITE_BUY", symbol, initial_cash, res)

    # =====================================================================
    # VR Strategy Backtest
    # =====================================================================
    async def run_vr_backtest(
        self,
        symbol: str = "TQQQ",
        start_date: str = "2022-01-01",
        end_date: Optional[str] = None,
        initial_cash: float = 100000.0,
        g_cycles: int = 10,
        band_pct: float = 0.15,
        cycle_days: int = 14,
        monthly_contribution: float = 0.0,
        fee_bps: float = 2.0,
    ) -> BacktestResult:
        end_date = end_date or date.today().isoformat()
        logger.info(
            "Starting VR backtest",
            symbol=symbol,
            start=start_date,
            end=end_date,
            cash=initial_cash,
            g_cycles=g_cycles,
            band=band_pct,
            monthly=monthly_contribution,
        )
        bars = await self._run(load_bars, symbol, start_date, end_date)
        res = await self._run(
            ue.run_vr5,
            bars,
            initial_cash=initial_cash,
            g_cycles=g_cycles,
            band_pct=band_pct,
            cycle_days=cycle_days,
            monthly_contribution=monthly_contribution,
            fee_bps=fee_bps,
        )
        return _to_backtest_result("VR_5.0", symbol, initial_cash, res)

    # =====================================================================
    # Generic entry point (chabun_swing / kobong_flip / lao_v4 / vr5)
    # =====================================================================
    async def run_backtest(
        self,
        strategy: str,
        symbol: str = "TSLA",
        start_date: str = "2022-01-01",
        end_date: Optional[str] = None,
        initial_cash: float = 100000.0,
        fee_bps: float = 2.0,
        **strategy_params: Any,
    ) -> BacktestResult:
        end_date = end_date or date.today().isoformat()
        bars = await self._run(load_bars, symbol, start_date, end_date)
        res = await self._run(
            ue.run_strategy,
            strategy,
            bars,
            initial_cash=initial_cash,
            fee_bps=fee_bps,
            **strategy_params,
        )
        return _to_backtest_result(strategy.upper(), symbol, initial_cash, res)


# Singleton instance
_backtest_service: Optional[BacktestService] = None


def get_backtest_service() -> BacktestService:
    """Get singleton backtest service."""
    global _backtest_service
    if _backtest_service is None:
        _backtest_service = BacktestService()
    return _backtest_service
