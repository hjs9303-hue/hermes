#!/usr/bin/env python3
"""
Performance Tracker — SMC 시그널의 성과를 기록하고 주간 승률 리포트를 생성합니다.

기능:
- 시그널 발생 시점과 타겟 가격 기록
- 실제 도달 여부 확인
- 주간/월간 승률 통계

DB: SQLite (performance.db)
테이블: signals (시그널 이력), results (도달 결과)

사용법:
    python3 performance_tracker.py record NVDA buy 201.77 228.38 199.35
    python3 performance_tracker.py check    # 주간 리포트 생성
    python3 performance_tracker.py list     # 전체 이력 조회
"""

import sys
import os
import sqlite3
import json
from datetime import datetime, timedelta
from pathlib import Path

# ── hermes 경로 등록 ──
_HERMES_ROOT = Path("/home/fred9303/.hermes")
sys.path.insert(0, str(_HERMES_ROOT / "scripts"))
sys.path.insert(0, str(_HERMES_ROOT))

# ── DB 경로 ──
DB_PATH = _HERMES_ROOT / "profiles" / "jiwoo_investing_bot" / "data" / "performance.db"


def _get_db() -> sqlite3.Connection:
    """DB 연결을 반환합니다."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), timeout=15)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """DB 테이블을 초기화합니다."""
    conn = _get_db()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS signals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol TEXT NOT NULL,
            signal_type TEXT NOT NULL,
            price REAL NOT NULL,
            target_high REAL,
            target_low REAL,
            stop_loss REAL,
            timestamp TEXT NOT NULL,
            notes TEXT
        );
        CREATE TABLE IF NOT EXISTS results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            signal_id INTEGER REFERENCES signals(id),
            actual_high REAL,
            actual_low REAL,
            reached_target1 INTEGER DEFAULT 0,
            reached_target2 INTEGER DEFAULT 0,
            hit_stop INTEGER DEFAULT 0,
            checked_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_signals_symbol ON signals(symbol);
        CREATE INDEX IF NOT EXISTS idx_signals_timestamp ON signals(timestamp);
    """)
    conn.commit()
    conn.close()


def record_signal(symbol: str, signal_type: str, price: float,
                  target_high: float = None, target_low: float = None,
                  stop_loss: float = None, notes: str = "") -> int:
    """시그널을 기록합니다."""
    conn = _get_db()
    cursor = conn.execute(
        """INSERT INTO signals (symbol, signal_type, price, target_high, target_low, stop_loss, timestamp, notes)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (symbol, signal_type, price, target_high, target_low, stop_loss,
         datetime.now().isoformat(), notes)
    )
    conn.commit()
    signal_id = cursor.lastrowid
    conn.close()
    print(f"[Performance] 시그널 기록: {symbol} {signal_type} @ ${price} (ID: {signal_id})")
    return signal_id


def check_results():
    """전체 시그널의 도달 결과를 확인합니다."""
    conn = _get_db()
    signals = conn.execute(
        "SELECT * FROM signals WHERE id NOT IN (SELECT signal_id FROM results)"
    ).fetchall()

    if not signals:
        print("[Performance] 확인할 새 시그널 없음")
        conn.close()
        return []

    results = []
    for sig in signals:
        signal_id = sig["id"]
        symbol = sig["symbol"]
        target_high = sig["target_high"]
        target_low = sig["target_low"]
        stop_loss = sig["stop_loss"]

        # 현재가 가져오기
        try:
            from realtime.hub import get_realtime
            price_data = get_realtime(symbol)
            current_price = price_data.get("current_price", 0) if price_data else 0
        except Exception:
            current_price = 0

        reached_t1 = 0
        reached_t2 = 0
        hit_stop = 0

        if target_high and current_price >= target_high:
            reached_t1 = 1
        if target_low and current_price <= target_low:
            reached_t2 = 1
        if stop_loss and current_price < stop_loss:
            hit_stop = 1

        conn.execute(
            """INSERT INTO results (signal_id, actual_high, actual_low, reached_target1, reached_target2, hit_stop, checked_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (signal_id, current_price, current_price, reached_t1, reached_t2, hit_stop,
             datetime.now().isoformat())
        )
        conn.commit()

        status = "✅ 목표 도달" if (reached_t1 or reached_t2) else ("⛔ 손절" if hit_stop else "⏳ 대기 중")
        results.append({
            "signal_id": signal_id,
            "symbol": symbol,
            "type": sig["signal_type"],
            "entry_price": sig["price"],
            "current_price": current_price,
            "status": status,
        })

    conn.close()
    return results


def generate_weekly_report() -> str:
    """주간 성과 리포트를 생성합니다."""
    conn = _get_db()

    # 최근 7일 시그널
    week_ago = (datetime.now() - timedelta(days=7)).isoformat()
    signals = conn.execute(
        """SELECT s.*, r.reached_target1, r.reached_target2, r.hit_stop
           FROM signals s LEFT JOIN results r ON s.id = r.signal_id
           WHERE s.timestamp >= ? ORDER BY s.timestamp DESC""",
        (week_ago,)
    ).fetchall()

    if not signals:
        return "[Performance Tracker] 최근 7일 시그널 없음"

    total = len(signals)
    wins = sum(1 for s in signals if s["reached_target1"] or s["reached_target2"])
    losses = sum(1 for s in signals if s["hit_stop"])
    pending = total - wins - losses

    win_rate = (wins / total * 100) if total > 0 else 0

    report = f"""📊 Performance Tracker — 최근 7일

총 시그널: {total}건
✅ 목표 도달: {wins}건 ({win_rate:.0f}%)
⛔ 손절: {losses}건
⏳ 대기 중: {pending}건

--- 최근 시그널 ---"""

    for sig in signals[:10]:
        status = "✅" if sig["reached_target1"] or sig["reached_target2"] else ("⛔" if sig["hit_stop"] else "⏳")
        report += f"\n{status} {sig['symbol']} {sig['signal_type']} @ ${sig['price']}"

    conn.close()
    return report


def list_history():
    """전체 이력을 조회합니다."""
    conn = _get_db()
    rows = conn.execute(
        "SELECT s.*, r.reached_target1, r.reached_target2, r.hit_stop "
        "FROM signals s LEFT JOIN results r ON s.id = r.signal_id "
        "ORDER BY s.timestamp DESC LIMIT 20"
    ).fetchall()
    conn.close()

    if not rows:
        print("[Performance] 이력 없음")
        return

    print(f"\n{'='*60}")
    print(f"{'Sym':>5} {'Type':>10} {'Entry':>10} {'Status':>10}")
    print(f"{'-'*60}")
    for r in rows:
        status = "✅" if r["reached_target1"] or r["reached_target2"] else ("⛔" if r["hit_stop"] else "⏳")
        print(f"{r['symbol']:>5} {r['signal_type']:>10} ${r['price']:>9.2f} {status:>10}")
    print(f"{'='*60}")


if __name__ == "__main__":
    init_db()

    if len(sys.argv) < 2:
        print("Usage: python3 performance_tracker.py <command> [args...]")
        print("Commands:")
        print("  record <symbol> <type> <price> [target_high] [target_low] [stop_loss] [notes]")
        print("  check          — 도달 결과 확인")
        print("  report         — 주간 리포트 생성")
        print("  list           — 전체 이력 조회")
        sys.exit(1)

    cmd = sys.argv[1]

    if cmd == "record":
        symbol = sys.argv[2]
        sig_type = sys.argv[3]
        price = float(sys.argv[4])
        t_high = float(sys.argv[5]) if len(sys.argv) > 5 and sys.argv[5] != "-" else None
        t_low = float(sys.argv[6]) if len(sys.argv) > 6 and sys.argv[6] != "-" else None
        stop = float(sys.argv[7]) if len(sys.argv) > 7 and sys.argv[7] != "-" else None
        notes = sys.argv[8] if len(sys.argv) > 8 else ""
        record_signal(symbol, sig_type, price, t_high, t_low, stop, notes)

    elif cmd == "check":
        results = check_results()
        for r in results:
            print(f"{r['symbol']}: {r['status']} (현재 ${r['current_price']:.2f})")

    elif cmd == "report":
        print(generate_weekly_report())

    elif cmd == "list":
        list_history()

    else:
        print(f"Unknown command: {cmd}")
        sys.exit(1)