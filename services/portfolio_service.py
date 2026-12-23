"""
Portfolio Service — Business Logic for Portfolio Management.

Handles:
- Portfolio CRUD
- Cash/shares updates with transaction recording
- Average price calculation
- Portfolio valuation
"""
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from libs.core.exceptions import NotFoundError, BusinessLogicError
from libs.models.portfolio import Portfolio
from libs.models.transaction import Transaction
from services.repositories import PortfolioRepository, TransactionRepository, VRStateRepository
from libs.engines.infinite_buy_v4 import InfiniteBuyEngineV4, PortfolioState
from libs.core.config import get_v4_config, V4Config


@dataclass
class PortfolioSnapshot:
    """Portfolio valuation snapshot."""
    cash: Decimal
    tqqq_shares: Decimal
    soxl_shares: Decimal
    avg_price_tqqq: Decimal
    avg_price_soxl: Decimal
    tqqq_price: Decimal
    soxl_price: Decimal
    total_value: Decimal
    invested: Decimal
    unrealized_pnl: Decimal
    unrealized_pct: Decimal


class PortfolioService:
    """Portfolio business logic."""

    def __init__(self, session: AsyncSession):
        self.session = session
        self.portfolio_repo = PortfolioRepository(session)
        self.tx_repo = TransactionRepository(session)
        self.vr_repo = VRStateRepository(session)
        self._v4_engine: Optional[InfiniteBuyEngineV4] = None

    @property
    def v4_engine(self) -> InfiniteBuyEngineV4:
        """Lazy-loaded V4 engine with config."""
        if self._v4_engine is None:
            config = get_v4_config()
            self._v4_engine = InfiniteBuyEngineV4(
                V4Config(
                    divisions=config.divisions,
                    target_pct=config.target_pct,
                    star_base_pct=config.star_base_pct,
                    star_decay_per_t=config.star_decay_per_t,
                )
            )
        return self._v4_engine

    async def get_portfolio(self, user_id: str = "default") -> Portfolio:
        """Get or create portfolio for user."""
        return await self.portfolio_repo.get_or_create(user_id)

    async def create_portfolio(self, user_id: str, initial_cash: float) -> Portfolio:
        """Create a new portfolio for the given user_id with initial cash."""
        return await self.initialize_portfolio(
            user_id=user_id,
            cash=Decimal(str(initial_cash)),
            tqqq_shares=Decimal("0"),
            soxl_shares=Decimal("0"),
            avg_price_tqqq=Decimal("0"),
            avg_price_soxl=Decimal("0"),
        )

    async def get_snapshot(self, user_id: str = "default") -> PortfolioSnapshot:
        """Get full portfolio valuation with current prices."""
        portfolio = await self.get_portfolio(user_id)

        # Fetch current prices
        from services.market_data import MarketDataService
        market = MarketDataService()
        tqqq_price = await market.get_price("TQQQ")
        soxl_price = await market.get_price("SOXL")

        # Calculate valuations
        tqqq_value = portfolio.tqqq_shares * tqqq_price
        soxl_value = portfolio.soxl_shares * soxl_price
        invested = (portfolio.tqqq_shares * portfolio.avg_price_tqqq +
                   portfolio.soxl_shares * portfolio.avg_price_soxl)
        total_value = portfolio.cash + tqqq_value + soxl_value
        unrealized_pnl = total_value - portfolio.cash - invested
        unrealized_pct = (unrealized_pnl / invested * Decimal("100")) if invested > 0 else Decimal("0")

        return PortfolioSnapshot(
            cash=portfolio.cash,
            tqqq_shares=portfolio.tqqq_shares,
            soxl_shares=portfolio.soxl_shares,
            avg_price_tqqq=portfolio.avg_price_tqqq,
            avg_price_soxl=portfolio.avg_price_soxl,
            tqqq_price=tqqq_price,
            soxl_price=soxl_price,
            total_value=total_value.quantize(Decimal("0.01")),
            invested=invested.quantize(Decimal("0.01")),
            unrealized_pnl=unrealized_pnl.quantize(Decimal("0.01")),
            unrealized_pct=unrealized_pct.quantize(Decimal("0.01")),
        )

    async def record_buy(
        self,
        user_id: str,
        symbol: str,
        quantity: Decimal,
        price: Decimal,
        notes: Optional[str] = None,
    ) -> Transaction:
        """Record a buy transaction and update portfolio."""
        if quantity <= 0:
            raise BusinessLogicError("Quantity must be positive", "positive_quantity")
        if price <= 0:
            raise BusinessLogicError("Price must be positive", "positive_price")

        portfolio = await self.get_portfolio(user_id)

        # Check sufficient cash
        cost = quantity * price
        if portfolio.cash < cost:
            raise BusinessLogicError(
                f"Insufficient cash: {portfolio.cash} < {cost}",
                "sufficient_cash",
            )

        # Record transaction
        tx = await self.tx_repo.add(
            portfolio_id=portfolio.id,
            symbol=symbol,
            side="BUY",
            quantity=quantity,
            price=price,
            notes=notes,
        )

        # Update portfolio
        new_cash = portfolio.cash - cost
        if symbol == "TQQQ":
            new_shares = portfolio.tqqq_shares + quantity
            # Recalculate average price
            total_cost = (portfolio.tqqq_shares * portfolio.avg_price_tqqq) + cost
            new_avg = total_cost / new_shares if new_shares > 0 else Decimal("0")
            await self.portfolio_repo.update_shares(
                portfolio.id, "TQQQ", new_shares, new_avg.quantize(Decimal("0.01"))
            )
        elif symbol == "SOXL":
            new_shares = portfolio.soxl_shares + quantity
            total_cost = (portfolio.soxl_shares * portfolio.avg_price_soxl) + cost
            new_avg = total_cost / new_shares if new_shares > 0 else Decimal("0")
            await self.portfolio_repo.update_shares(
                portfolio.id, "SOXL", new_shares, new_avg.quantize(Decimal("0.01"))
            )
        else:
            raise BusinessLogicError(f"Unknown symbol: {symbol}", "valid_symbol")

        await self.portfolio_repo.update_cash(portfolio.id, new_cash)

        return tx

    async def record_sell(
        self,
        user_id: str,
        symbol: str,
        quantity: Decimal,
        price: Decimal,
        notes: Optional[str] = None,
    ) -> Transaction:
        """Record a sell transaction and update portfolio."""
        if quantity <= 0:
            raise BusinessLogicError("Quantity must be positive", "positive_quantity")

        portfolio = await self.get_portfolio(user_id)

        # Check sufficient shares
        if symbol == "TQQQ":
            if portfolio.tqqq_shares < quantity:
                raise BusinessLogicError(
                    f"Insufficient TQQQ shares: {portfolio.tqqq_shares} < {quantity}",
                    "sufficient_shares",
                )
        elif symbol == "SOXL":
            if portfolio.soxl_shares < quantity:
                raise BusinessLogicError(
                    f"Insufficient SOXL shares: {portfolio.soxl_shares} < {quantity}",
                    "sufficient_shares",
                )
        else:
            raise BusinessLogicError(f"Unknown symbol: {symbol}", "valid_symbol")

        # Record transaction
        tx = await self.tx_repo.add(
            portfolio_id=portfolio.id,
            symbol=symbol,
            side="SELL",
            quantity=quantity,
            price=price,
            notes=notes,
        )

        # Update portfolio
        proceeds = quantity * price
        new_cash = portfolio.cash + proceeds

        if symbol == "TQQQ":
            new_shares = portfolio.tqqq_shares - quantity
            # Average price unchanged on sell
            await self.portfolio_repo.update_shares(
                portfolio.id, "TQQQ", new_shares, portfolio.avg_price_tqqq
            )
        elif symbol == "SOXL":
            new_shares = portfolio.soxl_shares - quantity
            await self.portfolio_repo.update_shares(
                portfolio.id, "SOXL", new_shares, portfolio.avg_price_soxl
            )

        await self.portfolio_repo.update_cash(portfolio.id, new_cash)

        return tx

    async def get_v4_signal(
        self,
        user_id: str = "default",
        symbol: str = "TQQQ",
    ) -> dict:
        """Get V4 trading signal for current portfolio state."""
        portfolio = await self.get_portfolio(user_id)

        # Get current price
        from services.market_data import MarketDataService
        market = MarketDataService()
        current_price = await market.get_price(symbol)

        # Build portfolio state for engine
        state = PortfolioState(
            cash=portfolio.cash,
            shares=portfolio.tqqq_shares if symbol == "TQQQ" else portfolio.soxl_shares,
            avg_price=portfolio.avg_price_tqqq if symbol == "TQQQ" else portfolio.avg_price_soxl,
            t_buys=await self._count_buys(portfolio.id, symbol),
        )

        signal = self.v4_engine.compute_signal(state, current_price)
        full_state = self.v4_engine.compute_full_state(state, current_price)

        return {
            "signal": signal.to_dict(),
            "portfolio": full_state["portfolio"],
        }

    async def _count_buys(self, portfolio_id: int, symbol: str) -> int:
        """Count total buy transactions for a symbol."""
        result = await self.session.execute(
            select(func.count(Transaction.id)).where(
                Transaction.portfolio_id == portfolio_id,
                Transaction.symbol == symbol,
                Transaction.side == "BUY",
            )
        )
        return result.scalar_one() or 0

    async def get_transactions(
        self,
        user_id: str = "default",
        limit: int = 50,
        offset: int = 0,
    ) -> list[Transaction]:
        """Get paginated transaction history."""
        portfolio = await self.get_portfolio(user_id)
        return await self.tx_repo.get_by_portfolio_transactions(
            portfolio.id, limit=limit, offset=offset
        )

    async def execute_trade(
        self,
        portfolio_id: int,
        symbol: str,
        action: str,
        shares: float,
        price: float,
    ) -> Transaction:
        """Execute a trade (buy or sell) on the portfolio."""
        # Get the portfolio by id
        from sqlalchemy import select
        from libs.models.portfolio import Portfolio
        result = await self.session.execute(select(Portfolio).where(Portfolio.id == portfolio_id))
        portfolio = result.scalar_one_or_none()
        if portfolio is None:
            raise NotFoundError(f"Portfolio with id {portfolio_id} not found")
        user_id = portfolio.user_id
        if action.upper() == "BUY":
            return await self.record_buy(
                user_id=user_id,
                symbol=symbol,
                quantity=Decimal(str(shares)),
                price=Decimal(str(price)),
            )
        elif action.upper() == "SELL":
            return await self.record_sell(
                user_id=user_id,
                symbol=symbol,
                quantity=Decimal(str(shares)),
                price=Decimal(str(price)),
            )
        else:
            raise BusinessLogicError(f"Invalid action: {action}", "invalid_action")

    async def initialize_portfolio(
        self,
        user_id: str,
        cash: Decimal,
        tqqq_shares: Decimal = Decimal("0"),
        soxl_shares: Decimal = Decimal("0"),
        avg_price_tqqq: Decimal = Decimal("0"),
        avg_price_soxl: Decimal = Decimal("0"),
    ) -> Portfolio:
        """Initialize portfolio with specific values (admin/reset)."""
        portfolio = await self.portfolio_repo.get_by_user_id(user_id)
        if portfolio:
            # Update existing
            portfolio.cash = cash
            portfolio.tqqq_shares = tqqq_shares
            portfolio.soxl_shares = soxl_shares
            portfolio.avg_price_tqqq = avg_price_tqqq
            portfolio.avg_price_soxl = avg_price_soxl
            portfolio.updated_at = func.now()
        else:
            portfolio = Portfolio(
                user_id=user_id,
                cash=cash,
                tqqq_shares=tqqq_shares,
                soxl_shares=soxl_shares,
                avg_price_tqqq=avg_price_tqqq,
                avg_price_soxl=avg_price_soxl,
            )
            self.session.add(portfolio)
        await self.session.flush()
        return portfolio