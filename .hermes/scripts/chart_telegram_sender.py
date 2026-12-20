#!/usr/bin/env python3
"""
chart_telegram_sender.py — 기본모듈 차트 엔진 v3를 텔레그램으로 전송
"""
from __future__ import annotations

import os
import sys
import argparse
from pathlib import Path

# 기본모듈 경로 추가
sys.path.insert(0, "/home/fred9303/.hermes/scripts")

from chart.engine_v3 import (
    generate_all,
    candle_ma_volume_with_patterns,
    rsi_chart,
    bollinger_chart,
    macd_chart,
)

try:
    import telebot
except Exception:
    telebot = None


def send_photo(path: str, caption: str) -> bool:
    token = os.getenv("TELEGRAM_BOT_TOKEN") or _load_telegram_token()
    chat_id = (
        os.getenv("TELEGRAM_ALLOWED_USERS")
        or os.getenv("HERMES_HOME_CHAT_ID")
        or "5579592681"
    )
    if not token or not telebot:
        return False
    bot = telebot.TeleBot(token)
    with open(path, "rb") as photo:
        bot.send_photo(chat_id=chat_id, photo=photo, caption=caption)
    return True


def _load_telegram_token() -> str | None:
    """정본 경로에서 텔레그램 봇 토큰 로드 (.env → telegram_tokens.yaml → registry)"""
    try:
        import yaml
    except Exception:
        yaml = None
    
    from pathlib import Path

    # 1) 환경변수
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if token:
        return token

    # 2) .env
    env_path = Path("/home/fred9303/.hermes/.env")
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            line = line.strip()
            if line.startswith("TELEGRAM_BOT_TOKEN="):
                return line.split("=", 1)[1].strip().strip('"')

    # 3) 정본 telegram_tokens.yaml
    if yaml:
        tokens_path = Path("/home/fred9303/.hermes/resources/secrets/telegram/telegram_tokens.yaml")
        if tokens_path.exists():
            try:
                data = yaml.safe_load(tokens_path.read_text())
                profile = os.getenv("HERMES_PROFILE") or "supervisor_bot"
                for bot in (data.get("bots") or {}).values():
                    if bot.get("profile") == profile:
                        secret_file = bot.get("secret_file")
                        if secret_file and Path(secret_file).exists():
                            return Path(secret_file).read_text().strip()
            except Exception:
                pass

    # 4) registry secrets
    profile = os.getenv("HERMES_PROFILE") or "supervisor_bot"
    # 2026-12-13 피클4: 정본은 resources/secrets/telegram/bots 다(canonical_loader 규칙).
    # registry 쪽은 정본을 가리키는 링크로만 남긴다 — 토큰 두 벌이 둘 다 살아 있던 원인.
    registry_path = Path(f"/home/fred9303/.hermes/resources/secrets/telegram/bots/{profile}.secret")
    if registry_path.exists():
        return registry_path.read_text().strip().split(":")[-1]

    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="차트 생성 + 텔레그램 전송")
    parser.add_argument("--ticker", default="AAPL")
    parser.add_argument("--period", default="1y")
    parser.add_argument("--type", choices=["all", "pattern", "rsi", "bollinger", "macd"], default="all")
    parser.add_argument("--send", action="store_true", help="텔레그램으로 전송")
    args = parser.parse_args()

    outdir = "/home/fred9303/.hermes/charts"

    if args.type == "all":
        results = generate_all(args.ticker, args.period, outdir)
        print(f"생성: {len(results)}개 차트")
        for key, path in results.items():
            print(f"  {key}: {path}")
    elif args.type == "pattern":
        path = candle_ma_volume_with_patterns(args.ticker, args.period, outdir)
        print(f"패턴 차트: {path}")
    elif args.type == "rsi":
        path = rsi_chart(args.ticker, args.period, outdir)
        print(f"RSI 차트: {path}")
    elif args.type == "bollinger":
        path = bollinger_chart(args.ticker, args.period, outdir)
        print(f"볼린저밴드: {path}")
    elif args.type == "macd":
        path = macd_chart(args.ticker, args.period, outdir)
        print(f"MACD 차트: {path}")

    if args.send:
        paths = []
        if args.type == "all":
            paths = list(generate_all(args.ticker, args.period, outdir).values())
        elif args.type == "pattern":
            paths = [candle_ma_volume_with_patterns(args.ticker, args.period, outdir)]
        elif args.type == "rsi":
            paths = [rsi_chart(args.ticker, args.period, outdir)]
        elif args.type == "bollinger":
            paths = [bollinger_chart(args.ticker, args.period, outdir)]
        elif args.type == "macd":
            paths = [macd_chart(args.ticker, args.period, outdir)]

        sent = 0
        for path in paths:
            if path and Path(path).exists():
                ok = send_photo(path, f"{args.ticker} {args.type} 차트")
                if ok:
                    print(f"전송: {path}")
                    sent += 1
                else:
                    print(f"전송실패: {path}")
        print(f"전송 {sent}/{len(paths)}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
