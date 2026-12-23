#!/usr/bin/env python3
"""이상 변동성 경고 — 거래량 급증, 변동성 돌파, 개장 직후 급등락 시 알림."""

import json
import os
import sys
from datetime import datetime

sys.path.insert(0, "/home/fred9303/.hermes/scripts")

VOL_FILE = "/home/fred9303/.hermes/data/investment/volatility.json"
VOL_LOG = "/home/fred9303/.hermes/data/investment/volatility_alerts.log"

DEFAULT_SYM = ["NVDA", "SPY", "QQQ", "TSLA"]
VOLUME_SPIKE = 3.0   # 평소 거래량 대비 300% 이상 급증
VOLATILITY_BREACH = 40.0  # VIX 40 돌파
SUDDEN_DROP = 3.0   # 개장 직후 3% 이상 급락


def load_vol() -> dict:
    if os.path.exists(VOL_FILE):
        with open(VOL_FILE) as f:
            return json.load(f)
    return {}


def log_alert(msg: str):
    os.makedirs(os.path.dirname(VOL_LOG), exist_ok=True)
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(VOL_LOG, "a") as f:
        f.write(f"[{ts}] {msg}\n")


def check_volatility() -> list[str]:
    vol = load_vol()
    alerts = []

    for symbol in DEFAULT_SYM:
        data = vol.get(symbol, {})
        avg_vol = data.get("avg_volume", 1_000_000)
        cur_vol = data.get("current_volume", avg_vol)
        vix = data.get("vix", 20)
        open_move = data.get("open_move_pct", 0)

        if cur_vol > avg_vol * VOLUME_SPIKE:
            msg = f"⚡ 거래량 급증 | {symbol} 현재 {cur_vol:,} (평소 대비 {cur_vol/avg_vol:.0f}배)"
            alerts.append(msg)
            log_alert(msg)

        if vix > VOLATILITY_BREACH:
            msg = f"📈 변동성 돌파 | VIX {vix} (임계 {VOLATILITY_BREACH})"
            alerts.append(msg)
            log_alert(msg)

        if abs(open_move) >= SUDDEN_DROP:
            direction = "급락" if open_move < 0 else "급등"
            msg = f"{'🔻' if open_move < 0 else '🔺'} 개장 {direction} | {symbol} {open_move:+.1f}%"
            alerts.append(msg)
            log_alert(msg)

    return alerts


def main():
    alerts = check_volatility()
    if alerts:
        print("\n".join(alerts))
    else:
        print("이상 변동성 없음")


if __name__ == "__main__":
    main()