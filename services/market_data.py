"""
Market Data Service — Price Fetching with Caching & Retry.

Wraps realtime hub with:
- In-memory TTL cache
- Exponential backoff retry
- Timeout handling
- Structured logging
"""
import asyncio
import time
from decimal import Decimal
from typing import Optional
from functools import lru_cache

import httpx

# --------------------------------------------------------------
# Redis client setup (using redis.asyncio – built‑in async client)
# --------------------------------------------------------------
try:
    # ``redis`` is already installed as a dependency; its async submodule
    # provides a fully‑featured asyncio client.
    import redis.asyncio as aioredis  # type: ignore
    from redis.asyncio.client import Redis  # type: ignore
except Exception:  # pragma: no cover
    aioredis = None
    Redis = None

from libs.core.config import get_market_data_config
from libs.core.exceptions import ExternalAPIError
from libs.core.hermes_logging import get_logger

logger = get_logger(__name__)

_redis: Optional[Redis] = None

async def _get_redis() -> Optional[Redis]:
    """
    Lazily create a singleton Redis connection.
    Returns ``None`` if the library is unavailable or the connection fails.
    Callers must handle a ``None`` result.
    """
    global _redis
    if _redis is not None:
        return _redis
    if aioredis is None:
        return None
    try:
        cfg = get_market_data_config()
        url = getattr(cfg, "redis_url", "redis://localhost:6379/0")
        _redis = await aioredis.from_url(url, encoding="utf-8", decode_responses=True)
        return _redis
    except Exception as e:  # pragma: no cover
        logger.warning(f"Redis connection failed: {e}")
        _redis = None
        return None


class MarketDataService:
    """
    Market data provider with caching and resilience.

    Thread‑safe, async‑compatible.
    """

    def __init__(self):
        self._config = get_market_data_config()
        # In‑memory cache (fallback) – used when Redis is unavailable.
        self._cache: dict[str, tuple[Decimal, float]] = {}
        # Redis cache TTL (seconds) – same as in‑memory TTL.
        self._redis_ttl = self._config.cache_ttl_seconds
        self._lock = asyncio.Lock()

    async def get_price(self, symbol: str) -> Decimal:
        """
        Get current price for symbol.

        Uses cache if fresh, otherwise fetches from realtime hub.
        """
        # Prefer Redis; fall back to the local in‑memory cache.
        cached = await self._get_cached_redis(symbol)
        if cached is None:
            cached = self._get_cached(symbol)
        if cached is not None:
            return cached

        # Fetch with retry
        price = await self._fetch_with_retry(symbol)

        # Update both in‑memory and Redis (best‑effort, ignore errors)
        async with self._lock:
            self._cache[symbol] = (price, time.time())
            await self._set_redis_cached(symbol, price)

        return price

    def _get_cached(self, symbol: str) -> Optional[Decimal]:
        """In‑memory cache getter (fallback when Redis missing)."""
        entry = self._cache.get(symbol)
        if not entry:
            return None
        price, timestamp = entry
        if time.time() - timestamp < self._config.cache_ttl_seconds:
            return price
        return None

    async def _get_cached_redis(self, symbol: str) -> Optional[Decimal]:
        """Attempt to retrieve the price from Redis.

        Returns ``None`` if Redis is not configured, connection failed, or the key
        does not exist/has expired.
        """
        redis = await _get_redis()
        if redis is None:
            return None
        try:
            raw = await redis.get(f"md:{symbol}")
            if raw is None:
                return None
            return Decimal(raw)
        except Exception as e:  # pragma: no cover
            logger.warning(f"Failed to read Redis cache for {symbol}: {e}")
            return None

    async def _set_redis_cached(self, symbol: str, price: Decimal) -> None:
        """Write the price to Redis with the configured TTL.

        Silently ignore errors – the in‑memory cache will still be usable.
        """
        redis = await _get_redis()
        if redis is None:
            return
        try:
            await redis.setex(f"md:{symbol}", self._redis_ttl, str(price))
        except Exception as e:  # pragma: no cover
            logger.warning(f"Failed to write Redis cache for {symbol}: {e}")

    async def _fetch_with_retry(self, symbol: str) -> Decimal:
        """Fetch price with exponential backoff retry via realtime hub."""
        last_error = None

        for attempt in range(self._config.max_retries):
            try:
                price = await self._fetch_price(symbol)
                if price is not None and price > 0:
                    logger.debug(f"Fetched price for {symbol}: {price}")
                    return price
            except Exception as e:
                last_error = e
                logger.warning(f"Attempt {attempt + 1}/{self._config.max_retries} failed for {symbol}: {e}")

            if attempt < self._config.max_retries - 1:
                wait = self._config.retry_backoff_factor ** attempt
                await asyncio.sleep(wait)

        raise ExternalAPIError(
            service="realtime_hub",
            message=f"Failed to fetch price for {symbol} after {self._config.max_retries} attempts: {last_error}",
            details={"symbol": symbol, "attempts": self._config.max_retries},
        )

    async def _fetch_price(self, symbol: str) -> Optional[Decimal]:
        """Single price fetch attempt via realtime hub."""
        try:
            from realtime.hub import get_price
        except Exception:
            return None
        price = get_price(symbol)
        if price is not None:
            try:
                return Decimal(str(price))
            except Exception:
                return None
        return None

    async def get_history(
        self,
        symbol: str,
        period: str = "1y",
        interval: str = "1d",
    ) -> list[dict]:
        """Get historical price data via realtime hub."""
        try:
            from realtime.hub import get_dataframe
        except Exception:
            return []
        df = get_dataframe(symbol, period=period, interval=interval)
        if not isinstance(df, pd.DataFrame) or df.empty:
            return []
        df = df.copy()
        if hasattr(df.index, 'tz') and df.index.tz is not None:
            df.index = df.index.tz_convert(None)
        df = df.reset_index()
        date_col = 'date' if 'date' in df.columns else ('Datetime' if 'Datetime' in df.columns else df.columns[0])
        result = []
        for _, row in df.iterrows():
            result.append({
                "date": pd.to_datetime(row.get(date_col)).strftime("%Y-%m-%d"),
                "open": float(row.get("open", 0)),
                "high": float(row.get("high", 0)),
                "low": float(row.get("low", 0)),
                "close": float(row.get("close", 0)),
                "volume": int(row.get("volume", 0)),
            })
        return result

    async def invalidate_cache(self, symbol: Optional[str] = None) -> None:
        """Invalidate cache for a symbol or the whole namespace.
+
+        This method clears both the local in‑memory cache and the Redis entries.
+        """
        # ---- In‑memory clear -------------------------------------------------
        if symbol:
            self._cache.pop(symbol, None)
        else:
            self._cache.clear()

        # ---- Redis clear (best‑effort) --------------------------------------
        redis = await _get_redis()
        if redis is None:
            return
        try:
            if symbol:
                await redis.delete(f"md:{symbol}")
            else:
                # Remove every key with the "md:" prefix using SCAN.
                cursor = 0
                while True:
                    cursor, keys = await redis.scan(cursor=cursor, match="md:*")
                    if keys:
                        await redis.delete(*keys)
                    if cursor == 0:
                        break
        except Exception as e:  # pragma: no cover
            logger.warning(f"Redis cache invalidation failed: {e}")


# Singleton instance
_market_service: Optional[MarketDataService] = None


def get_market_service() -> MarketDataService:
    """Get singleton market data service."""
    global _market_service
    if _market_service is None:
        _market_service = MarketDataService()
    return _market_service
