"""생활앱 모듈 3 — 운동·건강 루틴 (근무표 맞춤).

자료 자리(실측)
- dashboard/data/shift_morning.json : 교번 근무표(오늘 근무·다음 출근·출퇴근 시각)
- 운동 기록 DB(Postgres, db5434.env) : 프로그램 5×5·지난 세션·다음 루틴·체중·공복·유산소
  → 서버가 이미 들고 있는 연결 도우미(_fitness_connection)를 그대로 쓴다.
- 폰 걸음수는 서버에서 읽을 수 없다 → '미연동'으로 정직하게 적는다.
"""
from __future__ import annotations

import sys

from . import _base as B

META = {"id": "fitness_health", "title": "운동·건강 루틴", "icon": "🏃", "order": 30,
        "desc": "근무표 맞춤 루틴 · 운동 기록 · 체중"}

SHIFT_FILE = B.DASH / "data" / "shift_morning.json"
OFFICE = "gwangan"          # 지우님 기본 근무소(광안)
WORK_KR = {"day": "주간", "evening": "오후", "night": "야간", "off": "휴무"}


def _shift():
    data, at = B.read_json(SHIFT_FILE, None)
    if not isinstance(data, dict):
        return None, None
    offices = data.get("offices") or {}
    office = offices.get(OFFICE) or (next(iter(offices.values())) if offices else None)
    if not isinstance(office, dict):
        return None, at
    today = office.get("today") or {}
    # 저장된 근무표가 오늘 것인지 확인(다른 날 자료면 오늘 항목이 비어 있다)
    if str(today.get("date") or "")[:10] != B.now().strftime("%Y-%m-%d"):
        days = office.get("days") or {}
        today = days.get(B.now().strftime("%Y-%m-%d")) or {}
    nxt = dict(office.get("next_work") or {})
    # next_work 요약에는 출발 시각이 없어서, 같은 날짜의 상세 기록에서 채운다
    if nxt.get("date"):
        detail = (office.get("days") or {}).get(str(nxt.get("date"))[:10]) or {}
        for key in ("leave_home", "board", "start", "end", "home"):
            if not nxt.get(key) and detail.get(key):
                nxt[key] = detail[key]
    return {"name": office.get("name") or OFFICE, "today": today,
            "next_work": nxt}, at


def _fitness():
    """서버 프로세스가 이미 들고 있는 연결 도우미를 재사용한다(중복 import 없음)."""
    srv = sys.modules.get("__main__")
    if srv is None or not hasattr(srv, "_fitness_connection"):
        srv = sys.modules.get("server")
    if srv is None or not hasattr(srv, "_fitness_connection"):
        return None, "운동 기록 연결 도우미를 찾지 못했어요"
    conn = None
    try:
        conn = srv._fitness_connection()
        from services.runtime.dashboard import fitness as fit  # noqa
        return fit.get_dashboard(conn), None
    except Exception as e:  # noqa: BLE001
        return None, str(e).strip().splitlines()[0][:120]
    finally:
        try:
            if conn is not None:
                conn.close()
        except Exception:  # noqa: BLE001
            pass


def _routine(today):
    t = str(today.get("type") or "")
    label = str(today.get("label") or "")
    if t == "off":
        return ("휴무 — 근력 5×5 A(스쿼트·벤치·바벨로우) 또는 40분 걷기",
                "휴무날은 근력 운동을 넣기 좋아요")
    if t == "day":
        return ("주간 출근 — 퇴근 후 스트레칭 15분, 근력은 휴무날로",
                "출근 %s · 퇴근 %s" % (today.get("start") or "?", today.get("end") or "?"))
    if t == "evening":
        return ("오후 출근 — 출근 전 가벼운 걷기 20분", label or "오후 근무")
    if t == "night":
        return ("야간 출근 — 잠자기 전 스트레칭 10분, 무리한 근력은 피하기", label or "야간 근무")
    return ("오늘 근무 형태를 근무표에서 읽지 못했어요", label or "근무표 확인 필요")


def collect():
    shift, shift_at = _shift()
    fit, fit_err = _fitness()

    facts = []
    items = []

    if shift:
        today = shift.get("today") or {}
        nxt = shift.get("next_work") or {}
        facts.append(B.fact("오늘 근무", str(today.get("label") or today.get("badge") or "확인 필요"),
                            "ok" if today.get("type") else "unknown",
                            str(shift.get("name")) + " 근무소"))
        if nxt.get("date"):
            facts.append(B.fact("다음 출근", "%s %s" % (str(nxt.get("date"))[5:], str(nxt.get("label") or "")),
                                "", "출발 %s" % (nxt.get("leave_home") or "?")))
        routine, hint = _routine(today)
        items.append(B.item("오늘 루틴 · " + routine, "ok", hint))
    else:
        facts.append(B.fact("오늘 근무", "근무표 자료 없음", "unknown"))
        items.append(B.item("근무표 자료를 읽지 못해 루틴을 정하지 못했어요.", "unknown", str(SHIFT_FILE.name)))

    if fit:
        prog = (fit.get("program") or {}).get("name") or "프로그램 없음"
        recent = [s for s in (fit.get("recent_sessions") or []) if isinstance(s, dict)]
        done = [s for s in recent if str(s.get("status")) == "completed"]
        last = done[0] if done else (recent[0] if recent else None)
        last_txt, last_state = "기록 없음", "unknown"
        if last:
            when = last.get("completed_at") or last.get("started_at")
            left = B.ago(when)
            last_txt = "%s (%s)" % (left, str(when)[:10])
            days = B.dday(str(when)[:10]) if B.parse_dt(when) else None
            last_state = "ok" if (days is not None and abs(days) <= 7) else "warn"
        facts.append(B.fact("마지막 운동", last_txt, last_state, prog))
        upcoming = fit.get("upcoming") or {}
        if upcoming.get("routine_name"):
            ex = [str(e.get("exercise_name") or "") for e in (upcoming.get("exercises") or []) if isinstance(e, dict)]
            items.append(B.item("다음 루틴 · %s (%d종목)" % (upcoming.get("routine_name"), len(ex)),
                                "ok", ", ".join(ex[:4])))
        bm = fit.get("body_metrics") or {}
        latest = bm.get("latest") or {}
        if latest.get("weight_kg"):
            facts.append(B.fact("체중", "%s kg" % latest.get("weight_kg"), "", "최근 기록"))
        fast = fit.get("fasting") or {}
        if fast.get("active") or fast.get("started_at"):
            facts.append(B.fact("공복", "진행 중" if fast.get("active") else "기록 있음", "ok",
                                "시작 %s" % str(fast.get("started_at"))[:16]))
        active = fit.get("active_session")
        if isinstance(active, dict) and active.get("routine_name"):
            items.append(B.item("진행 중인 운동이 있어요 · %s" % active.get("routine_name"), "warn",
                                "이어서 하거나 정리해 주세요"))
    else:
        facts.append(B.fact("운동 기록", "연결 안 됨", "unknown", fit_err or ""))
        items.append(B.item("운동 기록 저장소에 연결하지 못했어요 — 근무표 루틴만 보여드려요.", "unknown", fit_err or ""))

    items.append(B.item("폰 걸음수는 서버에서 못 읽어요 — 폰 연동 전이라 걸음 목표는 직접 확인이 필요해요.",
                        "unknown", "미연동"))

    head_bits = []
    if shift:
        head_bits.append(str((shift.get("today") or {}).get("label") or "근무표 확인 필요"))
    if fit and (fit.get("upcoming") or {}).get("routine_name"):
        head_bits.append("다음 " + str((fit.get("upcoming") or {}).get("routine_name")))
    headline = " · ".join(head_bits) or "운동·건강 자료를 읽지 못했어요"

    note_bits = []
    if shift_at:
        note_bits.append("근무표 %s" % shift_at.strftime("%m-%d %H:%M"))
    note_bits.append("운동 기록은 서버 DB에서 직접 읽음" if fit else "운동 기록 DB 연결 실패")
    note_bits.append("걸음수는 미연동")

    return B.result("ok" if fit else "warn", headline,
                    facts=facts, items=items,
                    links=[B.link("운동 기록 열기", "/#tab-fitness", "대시보드 운동 탭"),
                           B.link("교번표 열기", "/shift.html")],
                    note=" · ".join(note_bits),
                    source="%s + fitness DB" % SHIFT_FILE.name,
                    data_at=B.iso(shift_at) if shift_at else "")
