"""
Signal Service — Unified interface for all trading signals.

Combines V4 Infinite Buy and VR Strategy engines.
Provides high-level API for Flask/FastAPI routes and Telegram handlers.
"""
from decimal import Decimal
from typing import Optional
from dataclasses import dataclass

from libs.engines.infinite_buy_v4 import (
    InfiniteBuyEngineV4,
    PortfolioState as V4PortfolioState,
    V4Signal,
)
from libs.engines.vr_engine import (
    VREngine,
    VRConfig,
    VRState,
    MarketData,
    VRSignal,
)
from libs.core.config import get_v4_config, V4Config
from services.market_data import MarketDataService
from services.portfolio_service import PortfolioService


@dataclass
class UnifiedSignal:
    """Combined signal from all engines."""
    v4_signal: Optional[V4Signal] = None
    vr_signal: Optional[VRSignal] = None
    timestamp: str = ""
    symbol: str = "TQQQ"

    def to_dict(self) -> dict:
        result = {
            "symbol": self.symbol,
            "timestamp": self.timestamp,
        }
        if self.v4_signal:
            result["v4"] = self.v4_signal.to_dict()
        if self.vr_signal:
            result["vr"] = self.vr_signal.to_dict()
        return result


class SignalService:
    """
    High-level signal orchestration service.

    Responsibilities:
    - Fetch current market data
    - Load portfolio/VR state from database
    - Compute signals from all engines
    - Return unified response
    """

    def __init__(
        self,
        portfolio_service: PortfolioService,
        market_service: MarketDataService,
        v4_config: Optional[V4Config] = None,
        vr_config: Optional[VRConfig] = None,
    ):
        self.portfolio_service = portfolio_service
        self.market_service = market_service
        self.v4_engine = InfiniteBuyEngineV4(v4_config or get_v4_config())
        self.vr_engine = VREngine(vr_config or VRConfig())

    async def get_v4_signal(self, user_id: str = "default", symbol: str = "TQQQ") -> V4Signal:
        """Get V4 Infinite Buy signal for a symbol."""
        # Load portfolio from DB
        portfolio = await self.portfolio_service.get_portfolio(user_id)
        if not portfolio:
            # Create default portfolio
            portfolio = await self.portfolio_service.create_portfolio(user_id)

        # Get current price
        price = await self.market_service.get_price(symbol)

        # Build portfolio state
        state = V4PortfolioState(
            cash=portfolio.cash,
            shares=portfolio.get_shares(symbol),
            avg_price=portfolio.get_avg_price(symbol),
            t_buys=portfolio.t_buys,
        )

        return self.v4_engine.compute_signal(state, price)

    async def get_vr_signal(self, user_id: str = "default") -> VRSignal:
        """Get VR Strategy signal."""
        # Load VR state from DB (need to add to portfolio service)
        vr_state = await self.portfolio_service.get_vr_state(user_id)
        if not vr_state:
            # Create default VR state
            vr_state = await self.portfolio_service.create_vr_state(user_id)

        # Get current prices
        tqqq_price = await self.market_service.get_price("TQQQ")
        soxl_price = await self.market_service.get_price("SOXL")

        market = MarketData(
            tqqq_price=tqqq_price,
            soxl_price=soxl_price,
        )

        return self.vr_engine.compute_signal(vr_state, market)

    async def get_unified_signal(self, user_id: str = "default", symbol: str = "TQQQ") -> UnifiedSignal:
        """Get combined V4 + VR signals."""
        from datetime import datetime

        v4_signal = await self.get_v4_signal(user_id, symbol)
        vr_signal = await self.get_vr_signal(user_id)

        return UnifiedSignal(
            v4_signal=v4_signal,
            vr_signal=vr_signal,
            timestamp=datetime.utcnow().isoformat(),
            symbol=symbol,
        )

    def compute_v4_signal_direct(
        self,
        cash: Decimal,
        shares: Decimal,
        avg_price: Decimal,
        t_buys: int,
        current_price: Decimal,
    ) -> V4Signal:
        """Compute V4 signal directly without DB (for testing/backtest)."""
        state = V4PortfolioState(
            cash=cash,
            shares=shares,
            avg_price=avg_price,
            t_buys=t_buys,
        )
        return self.v4_engine.compute_signal(state, current_price)

    def compute_vr_signal_direct(
        self,
        tqqq_shares: Decimal,
        soxl_shares: Decimal,
        pool_cash: Decimal,
        v_value: Decimal,
        g_cycles: int,
        band_pct: float,
        tqqq_price: Decimal,
        soxl_price: Decimal,
        tqqq_vr: Optional[float] = None,
        soxl_vr: Optional[float] = None,
    ) -> VRSignal:
        """Compute VR signal directly without DB (for testing/backtest)."""
        state = VRState(
            tqqq_shares=tqqq_shares,
            soxl_shares=soxl_shares,
            pool_cash=pool_cash,
            v_value=v_value,
            g_cycles=g_cycles,
            band_pct=band_pct,
        )
        market = MarketData(
            tqqq_price=tqqq_price,
            soxl_price=soxl_price,
            tqqq_vr=tqqq_vr,
            soxl_vr=soxl_vr,
        )
        return self.vr_engine.compute_signal(state, market)