"""5434 persistence layer for realtime market data."""
from __future__ import annotations

from typing import Any
from datetime import datetime, timezone
import psycopg2
from psycopg2.extras import Json

import os as _os_lb, sys as _sys_lb
if _os_lb.getenv('LIBS_SYSPATH_V1', '1') != '0' and '/home/fred9303/.hermes' not in _sys_lb.path:
    _sys_lb.path.insert(0, '/home/fred9303/.hermes')
from libs.core.db_config import get_operational_db_config


INSERT_MARKET_DATA = """
INSERT INTO realtime_market_data (
    symbol, price, volume, collected_at, source, source_time, latency_ms, status, previous, change, change_pct, period, interval, raw_data
) VALUES (
    %(symbol)s, %(price)s, %(volume)s, %(collected_at)s, %(source)s, %(source_time)s, %(latency_ms)s, %(status)s, %(previous)s, %(change)s, %(change_pct)s, %(period)s, %(interval)s, %(raw_data)s
)
ON CONFLICT (symbol, period, interval, collected_at) DO UPDATE SET
    price = EXCLUDED.price,
    volume = EXCLUDED.volume,
    source = EXCLUDED.source,
    source_time = EXCLUDED.source_time,
    latency_ms = EXCLUDED.latency_ms,
    status = EXCLUDED.status,
    previous = EXCLUDED.previous,
    change = EXCLUDED.change,
    change_pct = EXCLUDED.change_pct,
    raw_data = EXCLUDED.raw_data
"""


def _conn():
    cfg = get_operational_db_config()
    return psycopg2.connect(
        host=cfg.get('host') or cfg.get('POSTGRES_HOST'),
        port=int(cfg.get('port') or cfg.get('POSTGRES_PORT', 5434)),
        dbname=cfg.get('dbname') or cfg.get('POSTGRES_DB'),
        user=cfg.get('user') or cfg.get('POSTGRES_USER'),
        password=cfg.get('password') or cfg.get('POSTGRES_PASSWORD'),
    )


def save_market_data(point: Any, period: str = "5d", interval: str = "1d") -> None:
    try:
        conn = _conn()
        cur = conn.cursor()
        cur.execute(INSERT_MARKET_DATA, {
            "symbol": point.symbol,
            "price": point.price,
            "volume": point.volume,
            "collected_at": point.collected_at,
            "source": point.source,
            "source_time": point.source_time,
            "latency_ms": point.latency_ms,
            "status": point.status,
            "previous": point.previous,
            "change": point.change,
            "change_pct": point.change_pct,
            "period": period,
            "interval": interval,
            "raw_data": Json({
                "collected_at": point.collected_at,
                "source": point.source,
                "status": point.status,
            }),
        })
        conn.commit()
        cur.close()
        conn.close()
    except Exception:
        pass


def ensure_table() -> None:
    try:
        conn = _conn()
        cur = conn.cursor()
        cur.execute("""
        CREATE TABLE IF NOT EXISTS realtime_market_data (
            id SERIAL PRIMARY KEY,
            symbol VARCHAR(32) NOT NULL,
            price DOUBLE PRECISION,
            volume BIGINT,
            collected_at TIMESTAMPTZ NOT NULL,
            source VARCHAR(64),
            source_time TIMESTAMPTZ,
            latency_ms INT,
            status VARCHAR(32),
            previous DOUBLE PRECISION,
            change DOUBLE PRECISION,
            change_pct DOUBLE PRECISION,
            period VARCHAR(16),
            interval VARCHAR(16),
            raw_data JSONB,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE (symbol, period, interval, collected_at)
        )
        """)
        cur.execute("CREATE INDEX IF NOT EXISTS idx_realtime_market_data_symbol ON realtime_market_data (symbol)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_realtime_market_data_collected_at ON realtime_market_data (collected_at)")
        conn.commit()
        cur.close()
        conn.close()
    except Exception:
        pass
