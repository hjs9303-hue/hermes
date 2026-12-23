"""생활앱 모듈 1 — 오늘 출석체크·적립금·만료/재로그인 알림.

자료 자리(실측)
- /mnt/nas_10tb/hermes/99_시스템_운영_백업/aptech/state_jiwoo.json  : 출석 17곳·수익·일정 원본
- /mnt/nas_10tb/hermes/99_시스템_운영_백업/aptech/rollup_jiwoo.json : 오늘/이번 달 집계(자정 타이머)
- /mnt/nas_10tb/hermes/99_시스템_운영_백업/aptech/checkin/          : '출첵 실행' 요청 접수함
NAS 가 잠깐 안 붙으면 ~/.hermes/runtime/state/aptech/ 로 폴백한다.
"""
from __future__ import annotations

from datetime import datetime

from . import _base as B

META = {"id": "attendance_money", "title": "오늘 적립·출석", "icon": "💰", "order": 10,
        "desc": "출석체크·적립금·만료/재로그인 알림"}


def _pick(name):
    for d in B.APTECH_DIRS:
        p = d / name
        if p.is_file():
            return p
    return None


def _checkin_requests():
    for d in B.APTECH_DIRS:
        p = d / "checkin"
        if p.is_dir():
            try:
                files = sorted([f for f in p.glob("*.json") if f.is_file()],
                               key=lambda f: f.stat().st_mtime, reverse=True)
            except OSError:
                return None, None, 0
            return p, (files[0] if files else None), len(files)
    return None, None, 0


def collect():
    state_path = _pick("state_jiwoo.json")
    state, state_at = B.read_json(state_path, None)
    if not isinstance(state, dict) or not isinstance(state.get("state"), dict):
        return B.result(
            "unknown", "적립·출석 자료를 찾지 못했어요",
            facts=[B.fact("자료 자리", "NAS aptech/state_jiwoo.json", "unknown")],
            items=[B.item("출석 화면에서 한 번 저장하면 이 카드가 실제 값으로 채워져요.",
                          "unknown", "자료 없음")],
            links=[B.link("적립·출석 화면", "/aptech.html")],
            note="NAS·로컬 폴백 어디에서도 출석 상태 파일을 읽지 못했습니다.",
            source=", ".join(str(d / "state_jiwoo.json") for d in B.APTECH_DIRS))

    st = state["state"]
    checkins = [c for c in (st.get("checkins") or []) if isinstance(c, dict)]
    total = len(checkins)
    today = B.now().strftime("%Y-%m-%d")
    done_today = 0
    for c in checkins:
        did = str(c.get("doneDate") or "")[:10]
        if did == today:
            done_today += 1
        elif not did:
            last = str(c.get("lastDone") or "")[:10]
            if last == today:
                done_today += 1

    roll_path = _pick("rollup_jiwoo.json")
    roll, roll_at = B.read_json(roll_path, None)
    summary = {}
    if isinstance(roll, dict) and isinstance(roll.get("summary"), dict):
        summary = roll["summary"]
    elif isinstance(state.get("summary"), dict):
        summary = state["summary"]
    month_amount = summary.get("month_amount")
    today_amount = summary.get("today_amount")
    money = summary.get("earnings_total")

    money_text = "기록 없음" if month_amount in (None, "") else ("%s원" % format(int(month_amount), ","))
    today_text = "기록 없음" if today_amount in (None, "") else ("%s원" % format(int(today_amount), ","))

    def amount_state(v):
        if v in (None, ""):
            return "unknown"
        return "ok" if int(v) > 0 else "warn"

    saved_at = state_at or B.parse_dt(state.get("saved_at")) or B.parse_dt(state.get("updated_at"))
    stale_days = None
    if saved_at is not None:
        stale_days = (B.now().date() - saved_at.date()).days

    facts = [
        B.fact("오늘 출석", "%d/%d" % (done_today, total),
               "ok" if total and done_today >= total else "warn", "출석체크 %d곳" % total),
        B.fact("오늘 적립", today_text, amount_state(today_amount), "집계 파일 기준"),
        B.fact("이번 달 적립", money_text, amount_state(month_amount), "12월 누계"),
        B.fact("마지막 저장", ("%s · %s" % (saved_at.strftime("%m-%d %H:%M"), B.ago(saved_at))) if saved_at else "시각 모름",
               "ok" if (stale_days is not None and stale_days <= 1) else "warn"),
    ]

    items = []
    if done_today < total:
        left = [str(c.get("site") or c.get("id") or "?") for c in checkins
                if str(c.get("doneDate") or c.get("lastDone") or "")[:10] != today]
        items.append(B.item("아직 안 한 출석 %d곳: %s" % (len(left), ", ".join(left[:6]) + (" 외" if len(left) > 6 else "")),
                            "warn", "화면에서 한 번에 실행 요청 가능"))
    if stale_days is not None and stale_days >= 2:
        items.append(B.item("출석 기록이 %d일째 그대로예요 — 폰에서 적립 화면을 한 번 열어 저장하면 지금 값으로 맞춰져요." % stale_days,
                            "warn", "자료 갱신 필요"))
    items.append(B.item("네이버(m.naver.com) 다시 로그인 안내 — 지우님 지시(#37070) 기준, 계정에서 직접 확인이 필요해요.",
                        "warn", "계정 상태는 서버에 없음"))
    items.append(B.item("적립금 만료일 자료가 없어요 — 만료일은 사이트마다 달라 직접 확인해야 해요.",
                        "unknown", "만료 자료 미연동"))

    cdir, latest_req, req_count = _checkin_requests()
    if latest_req is not None:
        try:
            at = datetime.fromtimestamp(latest_req.stat().st_mtime, B.KST)
        except OSError:
            at = None
        if at is not None and at.date() == B.now().date():
            items.append(B.item("오늘 출첵 실행 요청이 접수돼 있어요 (%s)." % at.strftime("%H:%M"), "ok", "실행은 에이전트가 처리"))
    else:
        items.append(B.item("오늘 출첵 실행 요청은 아직 없어요.", "", "요청 접수함 비어 있음"))

    note_bits = []
    if saved_at is not None:
        note_bits.append("출석 자료 마지막 저장 %s(%s)" % (saved_at.strftime("%Y-%m-%d %H:%M"), B.ago(saved_at)))
    if roll_at is not None:
        note_bits.append("집계 %s" % roll_at.strftime("%m-%d %H:%M"))
    note_bits.append("만료·재로그인은 계정 상태라 서버에서 확인 불가")
    state_kind = "ok" if (total and done_today >= total) else "warn"

    return B.result(
        state_kind,
        "오늘 출석 %d/%d · 이번 달 %s" % (done_today, total, money_text),
        facts=facts, items=items,
        links=[B.link("적립·출석 화면", "/aptech.html", "버튼 하나로 출첵 실행 요청")],
        note=" · ".join(note_bits),
        source=str(state_path) if state_path else "",
        data_at=B.iso(saved_at) if saved_at else "")
