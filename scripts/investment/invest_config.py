"""invest_config.py — 투자 시스템 설정/상수 단일 정본.

모든 모듈에서 여기서 DB 경로, 설정, 기본값을 가져옵니다.
하드코딩을 이 파일 한 곳으로 집중시켜 변경 시 수정 포인트가 하나입니다.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

HERMES_HOME = Path(os.environ.get("HERMES_HOME", os.path.expanduser("~/.hermes")))
DATA_DIR = Path(os.environ.get("INVEST_DATA_DIR", str(HERMES_HOME / "data" / "investment")))

# ── PostgreSQL (본문) ──────────────────────────────────────
PG_HOST = os.environ.get("INVEST_PG_HOST", "127.0.0.1")
PG_PORT = int(os.environ.get("INVEST_PG_PORT", "5435"))
PG_DBNAME = os.environ.get("INVEST_PG_DBNAME", "personalos")
PG_USER = os.environ.get("INVEST_PG_USER", "osuser")
PG_PASSWORD = os.environ.get("INVEST_PG_PASSWORD", "")

# ── SQLite (폴백, 로컬 테스트용) ───────────────────────────
PAPER_DB = Path(os.environ.get("INVEST_PAPER_DB", str(DATA_DIR / "paper_portfolio.db")))
MOCK_DB = Path(os.environ.get("INVEST_MOCK_DB", str(DATA_DIR / "mock_portfolio.db")))

import json

SETTINGS_FILE = DATA_DIR / "invest_settings.json"

# ── 기본 설정 ──
DEFAULT_SETTINGS = {
    "auto_trade": False,
    "min_confidence": 65,
    "max_positions": 4,
    "position_size_pct": 10,
    "auto_stop": True,
    "timeout": 30,
}

DEFAULT_CONFIG = {
    "pg_host": PG_HOST,
    "pg_port": PG_PORT,
    "pg_dbname": PG_DBNAME,
    "paper_db": PAPER_DB,
    "data_dir": str(DATA_DIR),
    "timeout": 30,
    **DEFAULT_SETTINGS,
}


def load_invest_settings() -> dict:
    """설정 로드 (파일 → 기본값 머지)."""
    cfg = dict(DEFAULT_SETTINGS)
    cfg["paper_db"] = PAPER_DB
    cfg["data_dir"] = str(DATA_DIR)
    if SETTINGS_FILE.exists():
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
                if isinstance(saved, dict):
                    cfg.update(saved)
        except Exception:
            pass
    return cfg


def save_invest_settings(settings: dict) -> None:
    """설정 저장."""
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        current = load_invest_settings()
        current.update(settings)
        # 경로 객체 등 직렬화 불가 항목 제외
        to_save = {k: v for k, v in current.items() if isinstance(v, (bool, int, float, str, list, dict))}
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(to_save, f, indent=2, ensure_ascii=False)
    except Exception:
        pass