"""
Portfolio Repository — Data Access Layer for Portfolio Domain.
"""
from decimal import Decimal
from typing import Optional, List

from sqlalchemy import select, func, delete
from sqlalchemy.ext.asyncio import AsyncSession

from libs.models.portfolio import Portfolio, VRState
from libs.models.transaction import Transaction
from libs.models.dead_letter import DeadLetter
from libs.core.exceptions import NotFoundError


class PortfolioRepository:
    """Portfolio data access."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_by_user_id(self, user_id: str) -> Optional[Portfolio]:
        """Get portfolio by user ID."""
        result = await self.session.execute(
            select(Portfolio).where(Portfolio.user_id == user_id)
        )
        return result.scalar_one_or_none()

    async def get_or_create(self, user_id: str, default_cash: Decimal = Decimal("20000")) -> Portfolio:
        """Get existing portfolio or create new one with defaults."""
        portfolio = await self.get_by_user_id(user_id)
        if portfolio is None:
            portfolio = Portfolio(
                user_id=user_id,
                cash=default_cash,
                tqqq_shares=Decimal("0"),
                soxl_shares=Decimal("0"),
                avg_price_tqqq=Decimal("0"),
                avg_price_soxl=Decimal("0"),
            )
            self.session.add(portfolio)
            await self.session.flush()
        return portfolio

    async def update_cash(self, portfolio_id: int, cash: Decimal) -> Portfolio:
        """Update portfolio cash balance."""
        portfolio = await self._get_by_id(portfolio_id)
        portfolio.cash = cash
        portfolio.updated_at = func.now()
        await self.session.flush()
        return portfolio

    async def update_shares(
        self,
        portfolio_id: int,
        symbol: str,
        shares: Decimal,
        avg_price: Decimal,
    ) -> Portfolio:
        """Update shares and average price for a symbol."""
        portfolio = await self._get_by_id(portfolio_id)
        if symbol == "TQQQ":
            portfolio.tqqq_shares = shares
            portfolio.avg_price_tqqq = avg_price
        elif symbol == "SOXL":
            portfolio.soxl_shares = shares
            portfolio.avg_price_soxl = avg_price
        else:
            raise ValueError(f"Unknown symbol: {symbol}")
        portfolio.updated_at = func.now()
        await self.session.flush()
        return portfolio

    async def _get_by_id(self, portfolio_id: int) -> Portfolio:
        result = await self.session.execute(
            select(Portfolio).where(Portfolio.id == portfolio_id)
        )
        portfolio = result.scalar_one_or_none()
        if portfolio is None:
            raise NotFoundError("Portfolio", portfolio_id)
        return portfolio


class TransactionRepository:
    """Transaction data access."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def add(
        self,
        portfolio_id: int,
        symbol: str,
        side: str,
        quantity: Decimal,
        price: Decimal,
        notes: Optional[str] = None,
    ) -> Transaction:
        """Record a new transaction."""
        amount = quantity * price
        tx = Transaction(
            portfolio_id=portfolio_id,
            symbol=symbol,
            side=side,
            quantity=quantity,
            price=price,
            amount=amount,
            notes=notes,
        )
        self.session.add(tx)
        await self.session.flush()
        return tx

    async def get_by_portfolio_transactions(
        self,
        portfolio_id: int,
        limit: int = 100,
        offset: int = 0,
    ) -> List[Transaction]:
        """Get paginated transactions for a portfolio."""
        result = await self.session.execute(
            select(Transaction)
            .where(Transaction.portfolio_id == portfolio_id)
            .order_by(Transaction.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(result.scalars().all())

    async def count_by_portfolio(self, portfolio_id: int) -> int:
        """Count total transactions for a portfolio."""
        result = await self.session.execute(
            select(func.count(Transaction.id)).where(Transaction.portfolio_id == portfolio_id)
        )
        return result.scalar_one()

    async def get_recent_buys(
        self,
        portfolio_id: int,
        symbol: str,
        limit: int = 10,
    ) -> List[Transaction]:
        """Get recent buy transactions for a symbol."""
        result = await self.session.execute(
            select(Transaction)
            .where(
                Transaction.portfolio_id == portfolio_id,
                Transaction.symbol == symbol,
                Transaction.side == "BUY",
            )
            .order_by(Transaction.created_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())


class VRStateRepository:
    """VR Engine state data access."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_by_portfolio(self, portfolio_id: int) -> Optional[VRState]:
        """Get VR state for a portfolio."""
        result = await self.session.execute(
            select(VRState).where(VRState.portfolio_id == portfolio_id)
        )
        return result.scalar_one_or_none()

    async def get_or_create(self, portfolio_id: int, defaults: Optional[dict] = None) -> VRState:
        """Get existing VR state or create with defaults for given portfolio_id."""
        state = await self.get_by_portfolio(portfolio_id)
        if state is None:
            state = VRState(
                portfolio_id=portfolio_id,
                tqqq_shares=Decimal("0"),
                pool_cash=Decimal("0"),
                v_value=Decimal("0"),
                g_cycles=10,
                band_pct=Decimal("0.15"),
                mode="적립식",
                cycle_contribution=Decimal("0"),
                total_invested=Decimal("0"),
                total_withdrawn=Decimal("0"),
            )
            if defaults:
                for key, value in defaults.items():
                    if hasattr(state, key):
                        setattr(state, key, value)
            self.session.add(state)
            await self.session.flush()
        return state

    async def get_or_create_default(self) -> VRState:
        """Return the existing VRState or create a default one for the first portfolio.
        Assumes a single‑user setup where portfolio ID is 1.
        """
        # Try to fetch any existing VRState
        result = await self.session.execute(select(VRState).limit(1))
        vr = result.scalar_one_or_none()
        if vr:
            return vr
        # Fallback: create a VRState tied to the first portfolio (id=1)
        return await self.get_or_create(portfolio_id=1)

    async def update(self, portfolio_id: int, **kwargs) -> VRState:
        """Update VR state fields."""
        state = await self.get_or_create(portfolio_id)
        for key, value in kwargs.items():
            if hasattr(state, key):
                setattr(state, key, value)
        state.updated_at = func.now()
        await self.session.flush()
        return state


class DeadLetterRepository:
    """Repository for dead_letter_queue CRUD operations."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_by_queue_id(self, queue_id: int) -> Optional[DeadLetter]:
        """Fetch a dead letter record by its queue_id."""
        result = await self.session.execute(
            select(DeadLetter).where(DeadLetter.queue_id == queue_id)
        )
        return result.scalar_one_or_none()

    async def delete_by_queue_id(self, queue_id: int) -> None:
        """Delete dead letter record by queue_id."""
        await self.session.execute(
            delete(DeadLetter).where(DeadLetter.queue_id == queue_id)
        )
