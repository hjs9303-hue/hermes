#!/usr/bin/env python3
"""pickle1_wake_gate.py — 피클1(pickle)을 깨워도 되는지 한 곳에서 판정한다 (261217-59).

지우님 승인 #36357 (2026-12-17 08:36, 피클1→총괄팀):
  피클1 협업 감시는 30분 주기 + '지우님 결재/진짜 비상' 전용으로 전환.
  퇴역 이름 회수·로그 합류·상황판 검토 같은 내부 교통정리는 피클1을 깨우지 말고
  총괄팀(muse/제미나이) 선에서 자체 완결한다.

규칙
  allow=True  — '지우님 결재/승인/지시' 문구가 있거나 '진짜 비상'(장애·중단·복구) 신호가 있을 때만.
  allow=False — 그 밖의 모든 이벤트(반납·격리·가짜 완료·검증 실패·착수·검토·공지 등).
                내부 교통정리 성격이면 route="muse" 로 총괄팀에게 넘긴다.
"""
import re

PICKLE1_NAMES = {"pickle", "pickle_1", "피클", "피클1"}

# '지우님 결재/승인/지시' — 피클1을 깨울 수 있는 유일한 결재 신호
APPROVAL_RE = re.compile(
    r"지우(?:님|꼬리|님\s*김유경)?\s*(?:결재|승인|지시)"
    r"|(?:결재|승인)\s*(?:요청|대기|필요)\s*[·:\-]?\s*(?:지우|사장)"
    r"|지우님\s*(?:확인|판단)\s*(?:요청|필요)"
)
# '진짜 비상' — 실제 장애·중단·복구 신호만 (느슨한 '긴급' 단어는 금지)
EMERGENCY_RE = re.compile(
    r"진짜\s*비상|비상\s*복구|긴급\s*복구|서비스\s*(?:중단|다운|장애)"
    r"|브리지\s*(?:중단|다운|장애)|전체\s*(?:중단|정지|다운)|데이터\s*손실"
    r"|보안\s*사고(?:\s*발생)?|사고\s*발생|복구\s*필요"
)
# 내부 교통정리 성격 — 깨우지 않고 총괄팀(muse)에게 넘길 신호
INTERNAL_RE = re.compile(
    r"퇴역|회수|로그\s*합류|상황판|검토|반납|격리|가짜\s*완료|검증\s*실패|검증\s*명령"
    r"|착수|보류|재배정|배정|동기화|점검|고갈|다시\s*알림|무응답|중복\s*번호"
    r"|거름망|완료\s*보고|진행\s*기록"
)
INTERNAL_SOURCES = {
    "queue_board", "queue_auto_verify", "queue_board_verify", "queue_gate_helpers",
    "queue_renotify", "prepare_ahead", "self_take", "team_board", "coordinator_watch",
    "factory_supervisor", "supervisor_lanes", "worker_status_watcher", "state_wake",
    "ticket_wake", "queue_watcher", "timer_guard", "timer_survival",
    "muse", "muse_2", "muse_3", "pickle_2", "pickle_3", "pickle_4",
    "gemini_agent", "keyring", "keyring_2", "keyring_3", "keyring_4", "keyring_5",
    "queing", "queing_2", "queuing_3", "hermes_2",
}


def is_pickle1(name):
    return str(name or "").strip().lstrip("@").lower() in PICKLE1_NAMES


def _text(rec):
    parts = []
    for k in ("title", "task", "summary", "reason", "text", "body", "detail", "why"):
        v = (rec or {}).get(k)
        if isinstance(v, (list, tuple)):
            v = " ".join(str(x) for x in v)
        if v:
            parts.append(str(v))
    return " ".join(parts)


def is_approval_or_emergency(rec):
    """(True, 이유) — 지우님 결재/승인/지시 또는 진짜 비상만."""
    t = _text(rec)
    if APPROVAL_RE.search(t):
        return True, "지우님 결재/승인/지시"
    if EMERGENCY_RE.search(t):
        return True, "진짜 비상"
    return False, ""


def decide_wake(rec, name="pickle"):
    """피클1 깨우기 판정. {"allow": bool, "reason": str, "route": "muse"|None}"""
    if not is_pickle1(name):
        return {"allow": True, "reason": "피클1 아님", "route": None}
    rec = rec or {}
    ok, why = is_approval_or_emergency(rec)
    if ok:
        return {"allow": True, "reason": why, "route": None}
    t = _text(rec)
    src = str(rec.get("source") or "").strip().lower()
    internal = bool(INTERNAL_RE.search(t)) or src in INTERNAL_SOURCES
    return {"allow": False,
            "reason": ("내부 교통정리 → 총괄팀(muse)" if internal else "결재·비상 아님(깨우지 않음)"),
            "route": "muse" if internal else None}


def ticket_allows_pickle1(text):
    """티켓 제목·본문 발췌가 '지우님 결재/진짜 비상'인가 (ticket_wake 용)."""
    return bool(APPROVAL_RE.search(text or "") or EMERGENCY_RE.search(text or ""))
