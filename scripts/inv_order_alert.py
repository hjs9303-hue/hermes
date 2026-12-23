#!/usr/bin/env python3
"""261217-IB17: 오늘 주문 카드 알림 — 장 시작 전 진행 중 사이클 주문표 한줄 요약 (하루 1회).

규칙:
  - 사이클 status == "진행중" 인 항목만 요약한다.
  - 계산은 IB01 정본 검증 엔진(routes.investment._calc_infinite_payload)을 따른다.
  - 소진(T >= 분할수)·리버스모드·쿼터모드 경고를 쉬운 우리말로 함께 붙인다.
  - 사라·팔라 판단 및 자동주문 문구는 넣지 않는다.
  - notify_dedup + 일일 상태 파일로 하루 1회만 발송하고 같은 날 반복 요청은 차단한다.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
HERMES = os.environ.get("HERMES_HOME") or (
    os.path.expanduser("~/.hermes")
    if os.path.isdir(os.path.expanduser("~/.hermes/services"))
    else "/home/fred9303/.hermes"
)
DASHBOARD = os.path.join(HERMES, "services", "runtime", "dashboard")
DATA_DIR = os.path.join(HERMES, "data", "investment")
STATE_FILE = os.path.join(DATA_DIR, "order_alert_state.json")
LOG_FILE = os.path.join(DATA_DIR, "order_alerts.log")
VR_ALERT_FILE = os.path.join(DATA_DIR, "vr_band_alert.json")
BACKUP_LOCAL = os.path.join(HERMES, "data", "invest_backup", "default", "latest.json")
BACKUP_NAS = "/mnt/nas_10tb/hermes/99_시스템_운영_백업/invest/default/latest.json"
N100_NOTIFY = os.path.join(HERMES, "bin", "n100-notify")

for _p in (HERMES, os.path.join(HERMES, "scripts"), DASHBOARD):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _today_kst() -> str:
    return datetime.now(KST).strftime("%Y-%m-%d")


def _now_kst_iso() -> str:
    return datetime.now(KST).isoformat(timespec="seconds")


def _read_json(path: str, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _read_state():
    # 261220-1733A: 깨진 상태파일을 빈 값으로 보거나 목록에 .get으로 죽지 않는다
    if not os.path.exists(STATE_FILE):
        return {}, ""
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            st = json.load(f)
    except (OSError, ValueError) as exc:
        return {}, f"상태파일을 읽을 수 없어요: {exc}"
    if not isinstance(st, dict):
        return {}, "상태파일이 객체가 아니에요"
    return st, ""


def _safe_int(v) -> int:
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def _write_json(path: str, data) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _append_log(line: str) -> None:
    try:
        os.makedirs(os.path.dirname(LOG_FILE) or ".", exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line.rstrip() + "\n")
    except OSError:
        pass


def load_cycles_from_backup() -> list[dict]:
    """최근 백업(로컬 미러 우선, 없으면 NAS)에서 mw_invest_v1.cycles 를 읽는다."""
    for path in (BACKUP_LOCAL, BACKUP_NAS):
        snap = _read_json(path, None)
        if not isinstance(snap, dict):
            continue
        keys = snap.get("keys") if isinstance(snap.get("keys"), dict) else {}
        raw = keys.get("mw_invest_v1")
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except ValueError:
                raw = None
        if isinstance(raw, dict) and isinstance(raw.get("cycles"), list):
            return raw["cycles"]
    return []


def _to_query(cycle: dict) -> dict[str, list[str]]:
    ver = str(cycle.get("ver") or "V4.0").strip().upper()
    if ver not in ("V2.2", "V3.0", "V4.0"):
        ver = "V4.0"
    ticker = str(cycle.get("ticker") or "TQQQ").strip().upper() or "TQQQ"
    seed = cycle.get("seed", cycle.get("capital", 4000))
    split = cycle.get("split", 20 if ver == "V3.0" else 40)
    qty = cycle.get("qty", 0)
    invested = cycle.get("invested", 0)
    price = cycle.get("price", 0)
    avg_ov = cycle.get("avgOverride", cycle.get("avg_price", 0))
    q = {
        "ver": [ver],
        "ticker": [ticker],
        "capital": [str(seed)],
        "split": [str(split)],
        "qty": [str(qty)],
        "invested": [str(invested)],
        "price": [str(price)],
        "avg_price": [str(avg_ov)],
    }
    t_ov = cycle.get("tOverride", "")
    if t_ov != "" and t_ov is not None:
        q["t"] = [str(t_ov)]
    return q


def summarize_cycle(cycle: dict, calc_fn=None) -> dict:
    """진행 중 사이클 1건을 한줄 주문표 요약과 경고 상태로 바꾼다."""
    if calc_fn is None:
        from routes.investment import _calc_infinite_payload
        calc_fn = _calc_infinite_payload

    calc = calc_fn(_to_query(cycle))
    ticker = calc.get("ticker") or str(cycle.get("ticker") or "TQQQ").upper()
    ver = calc.get("ver") or str(cycle.get("ver") or "V4.0")
    t_val = float(calc.get("T") or 0)
    split = int(calc.get("split") or 40)
    phase = str(calc.get("phase") or "")
    rev = calc.get("reverse") if isinstance(calc.get("reverse"), dict) else None
    is_reverse = bool(rev and rev.get("active")) or phase == "리버스모드"
    is_exhausted = phase == "사이클 소진" or (split > 0 and t_val >= split)
    is_quarter = phase in ("쿼터모드", "쿼터손절")

    warn_tag = ""
    warn_code = "NORMAL"
    if is_exhausted:
        warn_code = "EXHAUSTED"
        warn_tag = "소진 경고"
    elif is_reverse:
        warn_code = "REVERSE"
        warn_tag = "리버스 경고"
    elif is_quarter:
        warn_code = "QUARTER"
        warn_tag = "쿼터 경고"

    buy_orders = calc.get("buy_orders") or []
    sell_orders = calc.get("sell_orders") or []

    buy_part = ""
    if buy_orders:
        b0 = buy_orders[0]
        bp = float(b0.get("price") or 0)
        bq = int(b0.get("qty") or 0)
        buy_part = f"매수 ${bp:.2f}" + (f"×{bq}주" if bq > 0 else "")
        if len(buy_orders) > 1:
            b1 = buy_orders[1]
            bp1 = float(b1.get("price") or 0)
            if bp1 > 0:
                buy_part += f"·${bp1:.2f}"
    elif is_reverse and rev and float(rev.get("star_level") or 0) > 0:
        buy_part = f"5일평균 별지점 ${float(rev['star_level']):.2f}"
    elif is_exhausted:
        buy_part = "분할 한도 도달(연장·정산 확인)"
    else:
        star_p = float(calc.get("star_price") or 0)
        buy_part = f"별지점 ${star_p:.2f}" if star_p > 0 else "단가 입력 필요"

    sell_part = ""
    if sell_orders:
        s_last = sell_orders[-1]
        sp = float(s_last.get("price") or 0)
        sq = int(s_last.get("qty") or 0)
        if sp > 0:
            sell_part = f"매도 ${sp:.2f}" + (f"×{sq}주" if sq > 0 else "")

    parts = [p for p in (buy_part, sell_part) if p]
    prefix = f"⚠️ {warn_tag}: " if warn_tag else ""
    line = f"{prefix}{ticker} ({ver} · {t_val:g}/{split}회) · " + " / ".join(parts)

    return {
        "id": cycle.get("id") or "",
        "name": cycle.get("name") or ticker,
        "ticker": ticker,
        "ver": ver,
        "T": t_val,
        "split": split,
        "phase": phase,
        "warn_code": warn_code,
        "warn_tag": warn_tag,
        "line": line,
    }


def _load_vr_extra_line() -> str:
    """AX32/VR 일일 점검 결과가 경고 상태면 1줄 함께 묶는다."""
    vr = _read_json(VR_ALERT_FILE, None)
    if not isinstance(vr, dict):
        return ""
    st = str(vr.get("status") or "")
    if st in ("CROSSED_UPPER", "CROSSED_LOWER", "APPROACH_UPPER", "APPROACH_LOWER"):
        msg = str(vr.get("status_text") or st)
        sym = str(vr.get("symbol") or "TQQQ")
        return f"VR참고({sym}): {msg}"
    return ""


def build_order_alert(cycles: list[dict] | None = None, calc_fn=None) -> dict:
    """진행 중 사이클만 골라 오늘 주문 카드 한줄 요약을 만든다."""
    if cycles is not None and not isinstance(cycles, list):
        return {"ok": False, "has_active": False, "active_count": 0, "items": [],
                "warnings": [], "title": "오늘 주문 카드 요약", "message": "",
                "reason": "사이클 자료가 목록이 아니에요."}
    raw_cycles = cycles if isinstance(cycles, list) else load_cycles_from_backup()
    active = [c for c in raw_cycles if isinstance(c, dict) and str(c.get("status") or "진행중") == "진행중"]
    if not active:
        return {
            "ok": True,
            "has_active": False,
            "active_count": 0,
            "items": [],
            "warnings": [],
            "title": "오늘 주문 카드 요약",
            "message": "",
            "reason": "진행 중인 사이클이 없어 알림을 보내지 않아요.",
        }

    items = [summarize_cycle(c, calc_fn=calc_fn) for c in active]
    warnings = [it for it in items if it["warn_code"] != "NORMAL"]
    lines = [it["line"] for it in items]
    vr_line = _load_vr_extra_line()
    if vr_line:
        lines.append(vr_line)

    title = "장 시작 전 오늘 주문 카드"
    if warnings:
        title = f"장 시작 전 주문 카드 ({warnings[0]['warn_tag']})"
    message = "\n".join(lines) + "\n※ 참고용 주문표 요약이며 매수·매도 추천이나 자동주문은 하지 않아요."

    return {
        "ok": True,
        "has_active": True,
        "active_count": len(items),
        "items": items,
        "warnings": [it["warn_tag"] for it in warnings],
        "title": title,
        "message": message,
        "reason": "",
    }


def get_alert_status() -> dict:
    st, err = _read_state()
    if err:
        return {"ok": False, "error": err, "today_kst": _today_kst(),
                "sent_today": False, "last_sent_at": "", "last_title": "",
                "last_message": "", "blocked_today": 0}
    today = _today_kst()
    sent_today = (st.get("last_date_kst") == today)
    return {
        "ok": True,
        "today_kst": today,
        "sent_today": sent_today,
        "last_sent_at": st.get("last_sent_at") or "",
        "last_title": st.get("last_title") or "",
        "last_message": st.get("last_message") or "",
        "blocked_today": _safe_int(st.get("blocked_today")) if sent_today else 0,
    }


def _send_via_n100(title: str, message: str) -> tuple[bool, str]:
    if not os.path.isfile(N100_NOTIFY):
        return False, "n100-notify 도구를 찾지 못했어요"
    try:
        proc = subprocess.run(
            [N100_NOTIFY, title, message],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        out = (proc.stdout or proc.stderr or "").strip()
        if proc.returncode == 0:
            return True, out or "SENT"
        return False, f"발송 실패(rc={proc.returncode}): {out[:120]}"
    except Exception as exc:  # noqa: BLE001
        return False, f"발송 오류: {str(exc)[:120]}"


def run_order_alert(cycles: list[dict] | None = None, send: bool = False, calc_fn=None) -> dict:
    """요약 생성 후 send=True 이면 하루 1회 중복 차단 검사를 거쳐 n100-notify 로 발송한다."""
    summary = build_order_alert(cycles=cycles, calc_fn=calc_fn)
    today = _today_kst()
    st, state_err = _read_state()
    if state_err or not summary.get("ok", True):
        reason = state_err or summary.get("reason") or "주문 카드 요약을 만들 수 없어요."
        return ObjectDict(summary, ok=False, sent=False, blocked=False,
                          reason=reason, status=get_alert_status())
    if st.get("last_date_kst") != today:
        st["blocked_today"] = 0

    if not summary["has_active"]:
        return ObjectDict(summary, sent=False, blocked=False, status=get_alert_status())

    if not send:
        return ObjectDict(summary, sent=False, blocked=False, status=get_alert_status())

    # 1차 차단: 일일 상태 파일 기준 같은 날 반복 발송 차단
    if st.get("last_date_kst") == today:
        st["blocked_today"] = _safe_int(st.get("blocked_today")) + 1
        st["last_blocked_at"] = _now_kst_iso()
        _write_json(STATE_FILE, st)
        reason = f"오늘({today}) 이미 발송해 반복 알림을 차단했어요 ({st['blocked_today']}번째 차단)"
        _append_log(f"[{_now_kst_iso()}] BLOCKED(daily): {reason}")
        return ObjectDict(summary, sent=False, blocked=True, reason=reason, status=get_alert_status())

    # 2차 차단: 공용 notify_dedup(261213-48) 하루(1440분) 중복 억제
    try:
        from notify_dedup import should_send
        allow, dedup_note = should_send(
            "inv_order_alert",
            "jiwoo",
            summary["title"],
            summary["message"],
            gap_min=1440,
            again_hours=24,
            key=f"inv_order_alert:{today}",
        )
    except Exception as exc:  # noqa: BLE001
        allow, dedup_note = True, f"dedup 건너뜀: {str(exc)[:60]}"

    if not allow:
        st["blocked_today"] = _safe_int(st.get("blocked_today")) + 1
        st["last_blocked_at"] = _now_kst_iso()
        _write_json(STATE_FILE, st)
        reason = f"중복 알림 차단: {dedup_note}"
        _append_log(f"[{_now_kst_iso()}] BLOCKED(dedup): {reason}")
        return ObjectDict(summary, sent=False, blocked=True, reason=reason, status=get_alert_status())

    ok, detail = _send_via_n100(summary["title"], summary["message"])
    if not ok:
        return ObjectDict(summary, ok=False, sent=False, blocked=False, reason=detail, status=get_alert_status())

    st["last_date_kst"] = today
    st["last_sent_at"] = _now_kst_iso()
    st["last_title"] = summary["title"]
    st["last_message"] = summary["message"]
    st["blocked_today"] = 0
    _write_json(STATE_FILE, st)
    _append_log(f"[{_now_kst_iso()}] SENT: {summary['title']} | {detail}")
    return ObjectDict(summary, sent=True, blocked=False, notify_detail=detail, status=get_alert_status())


def ObjectDict(base: dict, **extra) -> dict:
    out = dict(base)
    out.update(extra)
    return out


def main():
    ap = argparse.ArgumentParser(description="오늘 주문 카드 한줄 요약 알림 (261217-IB17)")
    ap.add_argument("--send", action="store_true", help="실제 n100-notify 발송 (하루 1회 제한)")
    ap.add_argument("--cycles-json", default="", help="직접 전달할 cycles JSON 파일 경로")
    args = ap.parse_args()

    cycles = None
    if args.cycles_json:
        # 261220-1733A: 깨진/없는 cycles 파일을 빈 목록 성공으로 숨기지 않는다
        try:
            with open(args.cycles_json, encoding="utf-8") as f:
                cycles = json.load(f)
        except (OSError, ValueError) as exc:
            print(json.dumps({"ok": False, "sent": False,
                              "reason": f"cycles 파일을 읽을 수 없어요: {exc}"},
                             ensure_ascii=False, indent=2))
            return 1
        if not isinstance(cycles, list):
            print(json.dumps({"ok": False, "sent": False,
                              "reason": "cycles 파일이 목록이 아니에요."},
                             ensure_ascii=False, indent=2))
            return 1
    res = run_order_alert(cycles=cycles, send=args.send)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    raise SystemExit(main())
