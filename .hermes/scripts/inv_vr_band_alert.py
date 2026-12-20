#!/usr/bin/env python3
"""261212-115: VR 5.0 상하단 밴드 접근·이탈 일일 점검 → 리밸런싱 대기 알림.

무엇을 하나
  실제 수집한 TQQQ 일봉 종가와 infinite_state.json 에 적힌 VR 상태(V·P·G·보유수량)로
  VR 5.0 밴드(상단 V_next x 1.15 / 하단 V_next x 0.85) 대비 현재 평가금 위치를 매일 계산해
    - 밴드 이탈   → '리밸런싱 필요' 알림 (매도/매수 수량까지)
    - 밴드 접근   → '리밸런싱 대기' 알림 (밴드까지 남은 금액·%)
  를 만든다.

원칙
  - 보유 상태가 입력되지 않았으면 수치를 지어내지 않고 status=STATE_MISSING 만 남긴다.
  - 가격은 실제 수집 일봉 종가만 쓴다.
  - 같은 상태가 이어지는 동안에는 하루 1회까지만 알림을 낸다(도배 방지).

산출물
  ~/.hermes/data/investment/vr_band_alert.json        현재 점검 결과(대시보드/에이전트 조회용)
  ~/.hermes/data/investment/vr_band_alert_state.json  중복 알림 방지 상태
  ~/.hermes/data/investment/vr_band_alerts.log        알림 이력(알림이 난 날만 기록)

사용
  python3 inv_vr_band_alert.py [--notify] [--print] [--dry-run] [--symbol TQQQ]
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
HERMES = os.path.expanduser("~/.hermes")
DASHBOARD = os.path.join(HERMES, "services", "runtime", "dashboard")
DATA = os.path.join(HERMES, "data", "investment")
DEFAULT_STATE_FILE = os.path.join(DATA, "infinite_state.json")
DEFAULT_OUT = os.path.join(DATA, "vr_band_alert.json")
MIRROR_OUT = os.path.join(HERMES, "services", "runtime", "dashboard", "data", "vr_band_alert.json")
DEFAULT_ALERT_STATE = os.path.join(DATA, "vr_band_alert_state.json")
DEFAULT_LOG = os.path.join(DATA, "vr_band_alerts.log")
TG_SCRIPT = os.path.join(HERMES, "scripts", "send_telegram_alert.py")

for _p in (HERMES, DASHBOARD):
    if _p not in sys.path:
        sys.path.insert(0, _p)

STATUS_TEXT = {
    "CROSSED_UPPER": "상단밴드 이탈 — 매도(리밸런싱) 필요",
    "CROSSED_LOWER": "하단밴드 이탈 — 매수(리밸런싱) 필요",
    "APPROACH_UPPER": "상단밴드 접근 — 매도 대기",
    "APPROACH_LOWER": "하단밴드 접근 — 매수 대기",
    "IN_BAND": "밴드 안 — 유지",
    "STATE_MISSING": "보유 상태 미입력 — 점검 보류",
}


def _read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _write_json(path, data):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _write_mirror(path, payload):
    """대시보드 정적 폴더에도 사본을 둬서 앱이 /data/vr_band_alert.json 으로 읽을 수 있게 한다."""
    if not path:
        return
    try:
        _write_json(path, payload)
    except OSError:
        pass


def _num(value, default=None):
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def load_close(symbol="TQQQ"):
    """실제 일봉 종가. 실패하면 (None, None, 이유)."""
    try:
        from analysis.technical.data_fetcher import fetch_ohlcv
    except Exception as exc:  # noqa: BLE001
        return None, "가격 수집 모듈을 불러오지 못했습니다: %s" % str(exc)[:120]
    try:
        frame = fetch_ohlcv(symbol, "1d", 40)
    except Exception as exc:  # noqa: BLE001
        return None, "일봉 요청 실패: %s" % str(exc)[:120]
    if frame is None or len(frame) < 2:
        return None, "일봉을 받지 못했습니다"
    closes = [float(x) for x in frame["close"].dropna().tolist()]
    close = closes[-1]
    prev = closes[-2]
    return {
        "close": round(close, 4),
        "prev_close": round(prev, 4),
        "change_pct": round((close - prev) / prev * 100, 2) if prev else None,
        "data_as_of": str(frame.index[-1])[:10],
    }, None


def classify(current_value, upper, lower, watch_pct):
    """밴드 대비 위치 → status. 접근 판정은 밴드값 기준 비율."""
    if current_value > upper:
        return "CROSSED_UPPER"
    if current_value < lower:
        return "CROSSED_LOWER"
    gap_upper = (upper - current_value) / upper * 100 if upper else 0.0
    gap_lower = (current_value - lower) / lower * 100 if lower else 0.0
    if gap_upper <= watch_pct * 100:
        return "APPROACH_UPPER"
    if gap_lower <= watch_pct * 100:
        return "APPROACH_LOWER"
    return "IN_BAND"


def evaluate(state, price, watch_pct):
    """VR5 엔진으로 밴드·평가금·매매 수량을 계산해 점검 결과를 만든다."""
    from decimal import Decimal

    from libs.engines.value_rebalancing_v5 import (
        VR5Config,
        VR5Engine,
        VR5MarketData,
        VR5Mode,
        VR5State,
    )

    if not state.get("vr_filled"):
        return None, "보유 상태 미입력 — infinite_state.json 에 vr_filled=true 와 vr_V · vr_P · vr_shares 를 적어 주세요"
    v = _num(state.get("vr_V"))
    p = _num(state.get("vr_P"))
    shares = _num(state.get("vr_shares"))
    if v is None or p is None:
        return None, "VR 상태 값 누락 — vr_V(밸류) · vr_P(풀) 를 확인해 주세요"
    if not shares:
        return None, "보유 수량(vr_shares)이 0 — 실제 보유 TQQQ 수량을 적어 주세요"
    g = int(_num(state.get("vr_G"), 10) or 10)
    band = _num(state.get("vr_band_pct"), 0.15) or 0.15
    deposit = _num(state.get("vr_deposit"), 0.0) or 0.0
    mode_label = str(state.get("vr_mode") or "적립식")
    mode = VR5Mode.ACCUMULATION if mode_label == "적립식" else (
        VR5Mode.LUMP_SUM if mode_label == "거치식" else VR5Mode.WITHDRAWAL)

    config = VR5Config(G=g, band_pct=Decimal(str(band)))
    st = VR5State(V=Decimal(str(v)), P=Decimal(str(p)), tqqq_shares=Decimal(str(shares)),
                  mode=mode, deposit_per_cycle=Decimal(str(deposit)))
    sig = VR5Engine(config=config).compute_signal(st, VR5MarketData(tqqq_price=Decimal(str(price["close"]))))

    current_value = float(sig.current_value)
    upper = float(sig.upper)
    lower = float(sig.lower)
    status = classify(current_value, upper, lower, watch_pct)
    gap_upper = (upper - current_value) / upper * 100 if upper else 0.0
    gap_lower = (current_value - lower) / lower * 100 if lower else 0.0

    vr = {
        "mode": mode_label,
        "V": round(float(sig.V), 2),
        "P": round(p, 2),
        "G": g,
        "band_pct": round(band * 100, 1),
        "upper": round(upper, 2),
        "lower": round(lower, 2),
        "current_value": round(current_value, 2),
        "shares_held": round(shares, 4),
        "action": sig.action.value,
        "shares_to_trade": float(sig.shares_to_trade),
        "trade_value": round(float(sig.trade_value), 2),
        "pool_limit_pct": round(float(sig.pool_limit_pct) * 100, 1),
        "gap_to_upper_pct": round(gap_upper, 2),
        "gap_to_lower_pct": round(gap_lower, 2),
        "gap_to_upper_value": round(upper - current_value, 2),
        "gap_to_lower_value": round(current_value - lower, 2),
        "reason": sig.reason,
    }
    return vr, None


def build_message(status, price, vr, symbol):
    cv = vr["current_value"]
    if status == "CROSSED_UPPER":
        return ("⚖️ VR 5.0 리밸런싱 필요 | %s 평가금 $%s > 상단밴드 $%s — 평가금이 V($%s)보다 %s 높습니다. "
                "매도 %s주(약 $%s)로 밴드 안 복귀, 풀 $%s." % (
                    symbol, f"{cv:,.0f}", f"{vr['upper']:,.0f}", f"{vr['V']:,.0f}",
                    f"{vr['gap_to_upper_value']:,.0f}", f"{vr['shares_to_trade']:,.0f}",
                    f"{vr['trade_value']:,.0f}", f"{vr['P']:,.0f}"))
    if status == "CROSSED_LOWER":
        return ("⚖️ VR 5.0 리밸런싱 필요 | %s 평가금 $%s < 하단밴드 $%s — 매수 %s주(약 $%s)로 밴드 안 복귀, 풀 잔액 $%s." % (
            symbol, f"{cv:,.0f}", f"{vr['lower']:,.0f}", f"{vr['shares_to_trade']:,.0f}",
            f"{vr['trade_value']:,.0f}", f"{vr['P']:,.0f}"))
    if status == "APPROACH_UPPER":
        return ("⏳ VR 5.0 리밸런싱 대기 | %s 평가금 $%s, 상단밴드 $%s까지 $%s(%.2f%%) 남았습니다. 매도 준비 구간." % (
            symbol, f"{cv:,.0f}", f"{vr['upper']:,.0f}", f"{vr['gap_to_upper_value']:,.0f}", vr["gap_to_upper_pct"]))
    if status == "APPROACH_LOWER":
        return ("⏳ VR 5.0 리밸런싱 대기 | %s 평가금 $%s, 하단밴드 $%s까지 $%s(%.2f%%) 남았습니다. 매수 준비 구간." % (
            symbol, f"{cv:,.0f}", f"{vr['lower']:,.0f}", f"{vr['gap_to_lower_value']:,.0f}", vr["gap_to_lower_pct"]))
    return "VR 5.0 밴드 안 | %s 평가금 $%s, 밴드 $%s ~ $%s (상단까지 %.2f%%, 하단까지 %.2f%%)." % (
        symbol, f"{cv:,.0f}", f"{vr['lower']:,.0f}", f"{vr['upper']:,.0f}",
        vr["gap_to_upper_pct"], vr["gap_to_lower_pct"])


def append_log(path, line):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(line.rstrip("\n") + "\n")


def send_telegram(message):
    if not os.path.exists(TG_SCRIPT):
        return False, "발송 스크립트 없음: %s" % TG_SCRIPT
    try:
        res = subprocess.run([sys.executable, TG_SCRIPT, message], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, "발송 실패: %s" % str(exc)[:120]
    if res.returncode != 0:
        return False, (res.stderr or res.stdout or "").strip()[:200] or "returncode=%s" % res.returncode
    return True, (res.stdout or "").strip()[:200]


def run(symbol="TQQQ", state_file=DEFAULT_STATE_FILE, out=DEFAULT_OUT,
        alert_state_path=DEFAULT_ALERT_STATE, log_path=DEFAULT_LOG,
        notify=False, dry_run=False, mirror=MIRROR_OUT):
    now = datetime.now(KST)
    today = now.strftime("%Y-%m-%d")
    state = _read_json(state_file, {}) or {}
    watch_pct = _num(state.get("vr_watch_pct"), 0.03) or 0.03

    price, err = load_close(symbol)
    payload = {
        "ok": False,
        "generated_at": now.isoformat(timespec="seconds"),
        "symbol": symbol,
        "watch_pct": round(watch_pct * 100, 2),
        "state_file": state_file,
        "source": "yfinance 일봉 종가 · libs/engines/value_rebalancing_v5",
    }
    if price is None:
        payload.update({"status": "PRICE_UNAVAILABLE", "status_text": "종가 수집 실패 — 점검 보류",
                        "error": err, "alert": {"should_alert": False}})
        if not dry_run:
            _write_json(out, payload)
            _write_mirror(mirror, payload)
        return payload, 1

    payload.update({"close": price["close"], "prev_close": price["prev_close"],
                    "change_pct": price["change_pct"], "data_as_of": price["data_as_of"]})

    vr, why = evaluate(state, price, watch_pct)
    if vr is None:
        payload.update({"status": "STATE_MISSING", "status_text": STATUS_TEXT["STATE_MISSING"],
                        "next_step": why, "alert": {"should_alert": False, "reason": "상태 미입력 — 수치를 만들지 않음"}})
        prev_alert = _read_json(alert_state_path, {}) or {}
        alert_state = dict(prev_alert)
        alert_state.update({"last_status": "STATE_MISSING", "last_level": "none",
                            "last_checked_at": payload["generated_at"], "last_checked_date": today})
        if not dry_run:
            _write_json(out, payload)
            _write_json(alert_state_path, alert_state)
            _write_mirror(mirror, payload)
        return payload, 0

    status = classify(vr["current_value"], vr["upper"], vr["lower"], watch_pct)
    level = "action" if status.startswith("CROSSED") else ("watch" if status.startswith("APPROACH") else "none")
    message = build_message(status, price, vr, symbol)
    payload.update({"ok": True, "status": status, "status_text": STATUS_TEXT[status],
                    "level": level, "need_rebalance": status.startswith("CROSSED"), "vr": vr})

    prev = _read_json(alert_state_path, {}) or {}
    prev_status = prev.get("last_status")
    prev_level = prev.get("last_level")
    same_day_alerted = prev.get("last_alert_date") == today and prev.get("last_alert_level") == level and prev.get("last_alert_status") == status
    should_alert = level != "none" and not same_day_alerted
    reason = ""
    if level == "none":
        reason = "밴드 안 — 알림 없음"
    elif same_day_alerted:
        reason = "오늘 같은 상태로 이미 알림 — 중복 생략"
    elif prev_status and prev_status != status:
        reason = "상태 변화(%s → %s)" % (prev_status, status)
    elif level == "action":
        reason = "리밸런싱 필요 상태 — 일일 알림"
    else:
        reason = "밴드 접근 상태 — 일일 알림"

    payload["alert"] = {"should_alert": should_alert, "reason": reason, "message": message}
    alert_state = dict(prev)
    alert_state.update({"last_status": status, "last_level": level,
                        "last_checked_at": payload["generated_at"], "last_checked_date": today,
                        "last_value": vr["current_value"], "last_upper": vr["upper"], "last_lower": vr["lower"]})
    notified = None
    if should_alert:
        if dry_run:
            notified = {"sent": False, "error": "dry-run"}
        elif notify:
            ok, detail = send_telegram(message)
            notified = {"sent": ok, "detail": detail}
        else:
            notified = {"sent": False, "error": "notify 미지정"}
        alert_state.update({"last_alert_date": today, "last_alert_at": payload["generated_at"],
                            "last_alert_status": status, "last_alert_level": level,
                            "last_alert_message": message})
        if not dry_run:
            append_log(log_path, "[%s] %s" % (now.strftime("%Y-%m-%d %H:%M:%S"), message))
    elif level == "none" and prev_level in ("watch", "action"):
        alert_state.update({"resolved_at": payload["generated_at"]})
        if not dry_run:
            append_log(log_path, "[%s] ✅ VR 밴드 복귀 | %s 상태 해소 — %s" % (
                now.strftime("%Y-%m-%d %H:%M:%S"), STATUS_TEXT.get(prev_status, prev_status), message))
    payload["notify"] = notified

    if not dry_run:
        _write_json(out, payload)
        _write_json(alert_state_path, alert_state)
        _write_mirror(mirror, payload)
    return payload, 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="VR 5.0 밴드 접근·이탈 일일 점검 알림")
    ap.add_argument("--symbol", default="TQQQ")
    ap.add_argument("--state-file", default=DEFAULT_STATE_FILE)
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--alert-state", default=DEFAULT_ALERT_STATE)
    ap.add_argument("--log", default=DEFAULT_LOG)
    ap.add_argument("--mirror", default=MIRROR_OUT, help="대시보드 정적 사본 경로(빈 값이면 생략)")
    ap.add_argument("--notify", action="store_true", help="알림이 필요하면 텔레그램으로 발송")
    ap.add_argument("--dry-run", action="store_true", help="파일·로그·발송 없이 계산만")
    ap.add_argument("--print", dest="do_print", action="store_true")
    a = ap.parse_args(argv)
    payload, code = run(a.symbol, a.state_file, a.out, a.alert_state, a.log, a.notify, a.dry_run, a.mirror)
    if a.do_print or a.dry_run:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        vr = payload.get("vr") or {}
        print("STATUS=%s value=%s band=[%s~%s] alert=%s" % (
            payload.get("status"), vr.get("current_value"), vr.get("lower"), vr.get("upper"),
            (payload.get("alert") or {}).get("should_alert")))
    return code


if __name__ == "__main__":
    sys.exit(main())
