"""invest_db.py — DB 연결 단일 정본.

SQLite(폴백) → PostgreSQL(우선) 순서로 연결을 시도합니다.
본문은 PostgreSQL 5435 personalos DB를 사용합니다.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from typing import Generator, Optional

from invest_config import PAPER_DB, PG_HOST, PG_PORT, PG_DBNAME, PG_USER, PG_PASSWORD


# ── SQLite (폴백) ──────────────────────────────────

@contextmanager
def _sqlite_conn(db_path: str) -> Generator[sqlite3.Connection, None, None]:
    conn = sqlite3.connect(str(db_path), timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def get_db(db_path=None):
    """SQLite 연결 반환 (폴백)."""
    return _sqlite_conn(db_path or PAPER_DB)


# ── PostgreSQL (우선) ───────────────────────────────

def _pg_conn():
    import psycopg2
    from libs.core.db_config import get_knowledge_db_config
    cfg = get_knowledge_db_config()
    return psycopg2.connect(
        host=cfg['host'], port=cfg['port'], dbname=cfg['dbname'],
        user=cfg['user'], password=cfg['password'],
        connect_timeout=5,
    )


@contextmanager
def get_pg_db() -> Generator:
    """PostgreSQL 연결 반환 (context manager)."""
    conn = _pg_conn()
    try:
        yield conn
    finally:
        conn.close()


def get_db_direct(db_path=None):
    """직접 연결이 필요한 경우용 (레거시 호환)."""
    from invest_config import PAPER_DB
    path = db_path or PAPER_DB
    conn = sqlite3.connect(str(path), timeout=15)
    conn.row_factory = sqlite3.Row
    return conn


def get_lessons_db():
    """5435 교훈 DB 연결 반환 (PostgreSQL context manager)."""
    from contextlib import contextmanager

    @contextmanager
    def _pg_lessons():
        conn = _pg_conn()
        try:
            yield conn
        finally:
            conn.close()

    return _pg_lessons()