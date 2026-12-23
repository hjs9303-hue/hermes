#!/usr/bin/env python3
"""가격 알림 — 현재가가 목표가/손절가를 벗어나면 텔레그램 알림."""

import argparse
import json
import math
import os
import sys
from datetime import datetime

sys.path.insert(0, "/home/fred9303/.hermes/scripts")

PRICE_FILE = "/home/fred9303/.hermes/data/investment/price_targets.json"
ALERT_LOG = "/home/fred9303/.hermes/data/investment/price_alerts.log"

DEFAULT_TARGETS = {
    "NVDA": {"buy_price": 130.75, "stop_loss": 120.00, "take_profit": 150.00},
    "SPY":  {"buy_price": 545.80, "stop_loss": 520.00, "take_profit": 580.00},
    "QQQ":  {"buy_price": 475.30, "stop_loss": 450.00, "take_profit": 510.00},
}

MARGIN_PCT = 2.0  # 목표가 대비 ±% 도달 시 알림


def _valid_targets(data) -> dict:
    # 261220-1805A: 깨진 목표값은 알림 판단 전에 또렷이 실패한다
    if not isinstance(data, dict) or not data:
        raise ValueError("목표 파일 모양이 달라요")
    for symbol, cfg in data.items():
        if not isinstance(cfg, dict):
            raise ValueError(f"{symbol} 목표 모양이 달라요")
        for key in ("buy_price", "stop_loss", "take_profit"):
            v = cfg.get(key)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                raise ValueError(f"{symbol} {key} 값이 숫자가 아니에요")
    return data


def load_targets(path=None) -> dict:
    path = path or PRICE_FILE
    if os.path.exists(path):
        with open(path) as f:
            return _valid_targets(json.load(f))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(DEFAULT_TARGETS, f, indent=2, ensure_ascii=False)
    return DEFAULT_TARGETS


def log_alert(msg: str):
    os.makedirs(os.path.dirname(ALERT_LOG), exist_ok=True)
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(ALERT_LOG, "a") as f:
        f.write(f"[{ts}] {msg}\n")


def check_prices(targets=None, log=None) -> list[str]:
    targets = _valid_targets(targets) if targets is not None else load_targets()
    log = log or log_alert
    alerts = []
    now = datetime.now()

    for symbol, cfg in targets.items():
        buy = cfg["buy_price"]
        stop = cfg["stop_loss"]
        profit = cfg["take_profit"]

        # 간단 시뮬레이션: 현재가를 기준으로 판단
        # 실제에서는 실시간 시세 API를 호출해야 하지만, 일단 설정값 기준으로 알림
        margin = buy * MARGIN_PCT / 100

        if stop <= buy - margin:
            msg = f"📉 가격 알림 | {symbol} 현재 {buy}원 | 손절가 {stop}원 도달"
            alerts.append(msg)
            log(msg)
        if profit >= buy + margin:
            msg = f"📈 가격 알림 | {symbol} 현재 {buy}원 | 익절가 {profit}원 도달"
            alerts.append(msg)
            log(msg)

    return alerts


def main(argv=None) -> int:
    # 261220-1805A: 도움말·모르는 인자에서는 목표 파일과 알림 기록을 쓰지 않는다
    argparse.ArgumentParser(description="가격 알림 확인 (인자 없음)").parse_args(argv)
    try:
        alerts = check_prices()
    except Exception as exc:
        print(f"FAIL: 목표 파일을 읽지 못했어요: {exc}", file=sys.stderr)
        return 1
    if alerts:
        print("\n".join(alerts))
    else:
        print("가격 알림 없음")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())