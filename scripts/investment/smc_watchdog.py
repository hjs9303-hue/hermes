#!/usr/bin/env python3
"""
SMC Watchdog — SMC 시그널 변화를 감지하여 텔레그램으로 실시간 알림을 보냅니다.

진입 조건:
- SMC 시그널이 OTE/IBS/FVG 등 진입 신호일 때
- 신뢰도(confluence) >= 80 일 때
- 이전 상태와 달라질 때 (변화 감지)

알림 내용:
- 종목, SMC 시그널 타입, 신뢰도
- 실전 매매 체계 (진입/매도/손절/목표)
- 핵심 이유 (엔진 분석 근거)

사용법:
    python3 smc_watchdog.py [--test] [--symbols NVDA SPY QQQ]
"""

import sys
import os
import json
import time
from datetime import datetime, timedelta
from pathlib import Path

# ── hermes 경로 등록 ──
_HERMES_ROOT = Path("/home/fred9303/.hermes")
sys.path.insert(0, str(_HERMES_ROOT / "scripts"))
sys.path.insert(0, str(_HERMES_ROOT))

from realtime.hub import get_realtime
from scripts.investment.morning_investment_report import collect_market_data

# ── 상태 저장 파일 ──
STATE_FILE = _HERMES_ROOT / "profiles" / "jiwoo_investing_bot" / "data" / "smc_watchdog_state.json"
ALERT_LOG_FILE = _HERMES_ROOT / "profiles" / "jiwoo_investing_bot" / "data" / "smc_alert_log.jsonl"

# ── 알림 임계값 ──
MIN_CONFIDENCE = 80          # 신뢰도 임계값
CHECK_INTERVAL_SEC = 1800    # 30분 간격

# ── 모니터링 종목 ──
WATCH_SYMBOLS = ["NVDA", "SPY", "QQQ", "TSLA", "BTC-USD", "^IXIC", "^GSPC"]


def _load_state() -> dict:
    """이전 상태를 로드합니다."""
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def _save_state(state: dict):
    """상태를 저장합니다."""
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def _log_alert(symbol: str, signal: str, confidence: int, action: str, price_range: str):
    """알림 이력을 JSONL 로그로 저장합니다."""
    ALERT_LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "timestamp": datetime.now().isoformat(),
        "symbol": symbol,
        "signal": signal,
        "confidence": confidence,
        "action": action,
        "price_range": price_range,
    }
    with open(ALERT_LOG_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _parse_smc(smc_data: dict) -> dict:
    """SMC 데이터에서 시그널 유형과 신뢰도를 추출합니다."""
    result = {"type": None, "confidence": 0, "desc": ""}
    if not smc_data:
        return result

    # 방향성 신호 우선 추출
    for key in ["ICT_BULLISH_REVERSAL", "ICT_BEARISH_REVERSAL_OTE", "ICT_BULLISH_FVG",
                "ICT_BEARISH_FVG", "ICT_BULLISH_OTE", "ICT_BEARISH_OTE",
                "BULLISH_REVERSAL", "BEARISH_REVERSAL"]:
        if key in smc_data and smc_data[key]:
            result["type"] = key
            result["confidence"] = smc_data[key].get("confluence", 0)
            break

    if not result["type"]:
        result["type"] = "OBSERVATION"
        result["confidence"] = smc_data.get("confluence", 50)

    # 신뢰도 결정: confluence 90+ = High, 80-89 = Medium, else Low
    if result["confidence"] >= 90:
        result["desc"] = "🔴 높음 (High Confidence)"
    elif result["confidence"] >= 80:
        result["desc"] = "🟡 중간 (Medium Confidence)"
    else:
        result["desc"] = "🟢 낮음 (Low Confidence)"

    return result


def _build_signal_summary(symbol: str, market_data: dict, engine_result: dict) -> str:
    """알림에 포함할 시그널 요약을 만듭니다."""
    lines = []
    lines.append(f"📊 **{symbol} 시그널 감지**")
    lines.append(f"시간: {datetime.now().strftime('%m/%d %H:%M')}")

    smc = market_data.get("smc_signals", {})
    parsed = _parse_smc(smc)
    lines.append(f"시그널: {parsed['type']} | 신뢰도: {parsed['confidence']}% {parsed['desc']}")

    # 엔진 점수
    score = engine_result.get("total_score", 0) if engine_result else 0
    lines.append(f"엔진 종합: {score}점")

    # 실시간 가격
    rt = market_data.get("realtime", {})
    if rt:
        price = rt.get("current_price") or rt.get("price", "N/A")
        change = rt.get("change_percent", "")
        lines.append(f"현재가: ${price} ({change}%)")

    lines.append("")
    lines.append("📋 실전 매매 체계:")

    # 매수/매도 구간
    if engine_result:
        for key, label in [("buy_zone", "🟢 매수"), ("sell_zone", "🔴 매도"), ("stop_loss", "⛔ 손절")]:
            zone = engine_result.get(key, "")
            if zone:
                lines.append(f"  {label}: {zone}")

        targets = engine_result.get("targets", [])
        if targets:
            lines.append(f"  🎯 목표: {', '.join(targets)}")

        rr = engine_result.get("risk_reward", "")
        if rr:
            lines.append(f"  📐 손익비: {rr}")

    lines.append("")
    lines.append("💡 핵심 이유:")
    reasons = engine_result.get("reason", "") if engine_result else ""
    if reasons:
        for r in reasons[:3]:
            lines.append(f"  • {r}")
    else:
        lines.append("  • SMC 관점에서 진입 조건 충족")

    return "\n".join(lines)


def _is_signal_change(symbol: str, old_signal: str, new_signal: str) -> bool:
    """시그널 상태 변화 여부를 판단합니다."""
    if old_signal == new_signal:
        return False
    # 관망 -> 진입 전환만 알림
    transition_map = {
        "OBSERVATION": ["ICT_BULLISH_REVERSAL", "ICT_BEARISH_REVERSAL_OTE",
                        "ICT_BULLISH_FVG", "ICT_BEARISH_FVG",
                        "ICT_BULLISH_OTE", "ICT_BEARISH_OTE",
                        "BULLISH_REVERSAL", "BEARISH_REVERSAL"],
    }
    old_base = old_signal.split("_")[0] if "_" in old_signal else old_signal
    new_base = new_signal.split("_")[0] if "_" in new_signal else new_signal
    return new_base in transition_map.get(old_base, []) or old_base != new_base


def check_signals() -> list[dict]:
    """전체 종목의 SMC 시그널을 확인하고 변화된 항목을 반환합니다."""
    alerts = []
    state = _load_state()
    market_data = collect_market_data()

    for symbol in WATCH_SYMBOLS:
        try:
            # 실시간 데이터 가져오기
            rt_data = get_realtime(symbol)
            if not rt_data:
                continue

            # SMC 시그널 파싱
            smc_data = rt_data.get("smc_signals", {})
            if not smc_data:
                smc_data = market_data.get("smc_signals", {})

            parsed = _parse_smc(smc_data)
            if parsed["confidence"] < MIN_CONFIDENCE:
                continue

            # 이전 상태와 비교
            prev = state.get(symbol, {})
            prev_signal = prev.get("signal_type", "")
            prev_conf = prev.get("confidence", 0)

            # 신호 변화 감지
            is_new = not prev_signal or prev_signal != parsed["type"] or abs(parsed["confidence"] - prev_conf) >= 10

            if is_new:
                # 엔진 분석 결과
                engine = None
                try:
                    from scripts.investment.morning_investment_report import EngineAnalyzer
                    analyzer = EngineAnalyzer()
                    engine = analyzer.analyze(symbol, rt_data)
                except Exception:
                    pass

                alert = {
                    "symbol": symbol,
                    "signal": parsed["type"],
                    "confidence": parsed["confidence"],
                    "prev_signal": prev_signal,
                    "is_new": is_new,
                    "market_data": market_data,
                    "engine_result": engine,
                }
                alerts.append(alert)

                # 상태 업데이트
                state[symbol] = {
                    "signal_type": parsed["type"],
                    "confidence": parsed["confidence"],
                    "updated": datetime.now().isoformat(),
                }

                # 로그 기록
                price_range = ""
                if engine:
                    buy = engine.get("buy_zone", "")
                    sell = engine.get("sell_zone", "")
                    price_range = f"{buy} ~ {sell}" if buy and sell else price_range
                _log_alert(symbol, parsed["type"], parsed["confidence"], "NEW_SIGNAL", price_range)

        except Exception as e:
            print(f"[{symbol}] 감시 중 오류: {e}", file=sys.stderr)

    _save_state(state)
    return alerts


def format_telegram_message(alert: dict) -> str:
    """텔레그램 메시지 형식으로 변환합니다."""
    symbol = alert["symbol"]
    signal = alert["signal"]
    confidence = alert["confidence"]
    engine = alert.get("engine_result")

    # 시그널 한글명 매핑
    signal_kr = {
        "ICT_BULLISH_REVERSAL": "상승 반전",
        "ICT_BEARISH_REVERSAL_OTE": "하락 반전 OTE",
        "ICT_BULLISH_FVG": "상승 FVG",
        "ICT_BEARISH_FVG": "하락 FVG",
        "ICT_BULLISH_OTE": "상승 OTE",
        "ICT_BEARISH_OTE": "하락 OTE",
        "BULLISH_REVERSAL": "상승 반전",
        "BEARISH_REVERSAL": "하락 반전",
        "OBSERVATION": "관망",
    }.get(signal, signal)

    msg = f"🚨 **{symbol} SMC 시그널 변경**\n\n"
    msg += f"📌 시그널: {signal_kr} ({signal})\n"
    msg += f"📊 신뢰도: {confidence}%\n"
    msg += f"⏰ 감지: {datetime.now().strftime('%m/%d %H:%M')}\n"

    if engine:
        msg += "\n📋 **실전 매매 체계**\n"
        for key, label in [("buy_zone", "🟢 매수"), ("sell_zone", "🔴 매도"), ("stop_loss", "⛔ 손절")]:
            zone = engine.get(key, "")
            if zone:
                msg += f"  {label}: `{zone}`\n"

        targets = engine.get("targets", [])
        if targets:
            msg += f"  🎯 목표: {', '.join(targets)}\n"

        rr = engine.get("risk_reward", "")
        if rr:
            msg += f"  📐 손익비: {rr}\n"

        reasons = engine.get("reason", [])
        if reasons:
            msg += "\n💡 **핵심 이유**\n"
            for r in reasons[:3]:
                msg += f"  • {r}\n"

    msg += "\n⚠️ 이 알림은 자동 감지 시스템입니다. 최종 판단은 본인이 하십시오."
    return msg


def run_watchdog(one_shot: bool = False) -> int:
    """Watchdog 루프를 실행합니다."""
    print(f"[SMC Watchdog] 시작 — 심볼: {', '.join(WATCH_SYMBOLS)}")
    print(f"[SMC Watchdog] 간격: {CHECK_INTERVAL_SEC//60}분 | 임계값: {MIN_CONFIDENCE}% 이상")

    alert_count = 0
    while True:
        try:
            alerts = check_signals()
            if alerts:
                print(f"[SMC Watchdog] {len(alerts)}개 시그널 변화 감지!")
                for alert in alerts:
                    msg = format_telegram_message(alert)
                    print(f"\n{'='*50}")
                    print(msg)
                    print(f"{'='*50}\n")
                    alert_count += 1

                    # 텔레그램으로 전송 (cron 또는 external caller가 처리)
                    # 여기서는 stdout에 출력만 — 실제 전송은 외부에서 실행
            else:
                print(f"[SMC Watchdog] {datetime.now().strftime('%H:%M:%S')} — 변화 없음")

            if one_shot:
                break

            time.sleep(CHECK_INTERVAL_SEC)

        except KeyboardInterrupt:
            print("\n[SMC Watchdog] 중단됨")
            break
        except Exception as e:
            print(f"[SMC Watchdog] 오류: {e}", file=sys.stderr)
            if one_shot:
                break
            time.sleep(60)

    return alert_count


if __name__ == "__main__":
    one_shot = "--test" in sys.argv or "-t" in sys.argv
    symbols_arg = sys.argv[1:] if len(sys.argv) > 1 and sys.argv[1] != "--test" else None
    if symbols_arg:
        WATCH_SYMBOLS = symbols_arg

    count = run_watchdog(one_shot=one_shot)
    print(f"\n[SMC Watchdog] 종료 — 총 {count}개 시그널 알림 발생")