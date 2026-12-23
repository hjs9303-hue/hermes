#!/usr/bin/env python3
"""포트폴리오 리밸런싱 알림 — 보유 종목 비중이 설정값을 초과할 때 텔레그램 알림."""

import json
import os
import sys
import tempfile
from datetime import datetime

sys.path.insert(0, "/home/fred9303/.hermes/scripts")

TARGET_FILE = "/home/fred9303/.hermes/data/investment/portfolio_targets.json"
STATE_FILE = "/home/fred9303/.hermes/data/investment/portfolio_state.json"
ALERT_LOG = "/home/fred9303/.hermes/data/investment/rebalance_alerts.log"

DEFAULT_TARGETS = {
    "NVDA": {"target_pct": 25, "current_pct": 30.5, "price": 130.75},
    "SPY":  {"target_pct": 30, "current_pct": 28.2, "price": 545.80},
    "QQQ":  {"target_pct": 20, "current_pct": 19.8, "price": 475.30},
    "TSLA": {"target_pct": 10, "current_pct": 8.5,  "price": 260.40},
    "BTC":  {"target_pct": 15, "current_pct": 13.0, "price": 112500},
}

DEVIATION_THRESHOLD = 5.0  # 목표 대비 ±5%p 이상 벗어나면 알림


def load_targets() -> dict:
    if os.path.exists(TARGET_FILE):
        with open(TARGET_FILE) as f:
            return json.load(f)
    os.makedirs(os.path.dirname(TARGET_FILE), exist_ok=True)
    with open(TARGET_FILE, "w") as f:
        json.dump(DEFAULT_TARGETS, f, indent=2, ensure_ascii=False)
    return DEFAULT_TARGETS


def load_state() -> dict:
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE) as f:
            return json.load(f)
    return {}


def save_state(state: dict):
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="portfolio_state.", dir=os.path.dirname(STATE_FILE))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, STATE_FILE)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def log_alert(msg: str):
    os.makedirs(os.path.dirname(ALERT_LOG), exist_ok=True)
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(ALERT_LOG, "a") as f:
        f.write(f"[{ts}] {msg}\n")


def check_rebalance() -> list[str]:
    targets = load_targets()
    state = load_state()
    alerts = []

    for symbol, cfg in targets.items():
        target = cfg["target_pct"]
        current = cfg.get("current_pct", target)
        diff = current - target

        if abs(diff) >= DEVIATION_THRESHOLD:
            direction = "초과" if diff > 0 else "미달"
            msg = f"⚖️ 리밸런싱 알림 | {symbol} 비중 {current}% (목표 {target}%) — {abs(diff):.1f}%p {direction}"
            alerts.append(msg)
            log_alert(msg)
            state[symbol] = {"last_alert": datetime.now().isoformat(), "diff_pct": round(diff, 1)}
        else:
            state[symbol] = {"last_check": datetime.now().isoformat()}

    save_state(state)
    return alerts


def main():
    alerts = check_rebalance()
    if alerts:
        print("\n".join(alerts))


if __name__ == "__main__":
    main()
