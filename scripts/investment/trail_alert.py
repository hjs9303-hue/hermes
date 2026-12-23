#!/usr/bin/env python3
"""손절/익절 도달 즉시 알림 — 보유 종목 가격이 손절/익절 구간에 도달 시 알림."""

import json
import os
import sys
from datetime import datetime

sys.path.insert(0, "/home/fred9303/.hermes/scripts")

TRAIL_FILE = "/home/fred9303/.hermes/data/investment/trail_stops.json"
TRAIL_LOG = "/home/fred9303/.hermes/data/investment/trail_alerts.log"

DEFAULT_TRAIL = {
    "NVDA": {"buy_price": 201.77, "stop_loss": 191.68, "take_profit": 221.95},
    "SPY":  {"buy_price": 764.68, "stop_loss": 726.45, "take_profit": 802.91},
    "QQQ":  {"buy_price": 475.30, "stop_loss": 451.54, "take_profit": 504.07},
}

STOP_MARGIN = 2.0  # 손절/익절 도달 임계 (%)


def load_trail() -> dict:
    if os.path.exists(TRAIL_FILE):
        with open(TRAIL_FILE) as f:
            return json.load(f)
    os.makedirs(os.path.dirname(TRAIL_FILE), exist_ok=True)
    with open(TRAIL_FILE, "w") as f:
        json.dump(DEFAULT_TRAIL, f, indent=2, ensure_ascii=False)
    return DEFAULT_TRAIL


def log_alert(msg: str):
    os.makedirs(os.path.dirname(TRAIL_LOG), exist_ok=True)
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(TRAIL_LOG, "a") as f:
        f.write(f"[{ts}] {msg}\n")


def check_trail() -> list[str]:
    trail = load_trail()
    alerts = []

    for symbol, cfg in trail.items():
        buy = cfg["buy_price"]
        stop = cfg["stop_loss"]
        profit = cfg["take_profit"]
        margin_stop = buy * (1 - STOP_MARGIN / 100)
        margin_profit = buy * (1 + STOP_MARGIN / 100)

        if stop <= margin_stop:
            msg = f"⛔ 손절 도달 | {symbol} 현재 {stop} → 손절가 {buy} ({-STOP_MARGIN}%)"
            alerts.append(msg)
            log_alert(msg)
        if profit >= margin_profit:
            msg = f"✅ 익절 도달 | {symbol} 현재 {profit} → 익절가 {buy} ({STOP_MARGIN}%)"
            alerts.append(msg)
            log_alert(msg)

    return alerts


def main():
    alerts = check_trail()
    if alerts:
        print("\n".join(alerts))
    else:
        print("손절/익절 구간 내 변동 없음")


if __name__ == "__main__":
    main()