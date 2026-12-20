#!/usr/bin/env python3
"""worker_verdict.py — 일꾼 상태 판정 (261217-119, 지우님 지시 2026-12-17 12:46).

상태 파일 글자만 믿지 않고, 마지막 활동 · 지우님 지시(휴먼처리·복귀) · 충전 시간 ·
들고 있는 티켓을 조건으로 판정한다. 감독관·협업관제가 같은 판정을 쓴다.

판정 순서 (위에서 먼저 맞는 것)
  0) 마지막 활동이 30분 안 → 티켓을 들고 있으면 working, 없으면 idle(빈손, 배정 후보).
     지우님 휴먼 지시가 있어도 최근 활동이 우선한다.
  1) 지우님 휴먼 지시가 있고 충전 시간이 아직 안 지났으면 human.
     충전 시간이 지났으면 human 이 아니라 idle(빈손)로 자동 전환.
  2) 티켓을 들고 있는데 마지막 활동이 30분을 넘으면 suspect_no_record (회수 후보).
  3) 티켓이 없고 마지막 활동이 30분을 넘고 충전 시간이 안 지났으면 resting(쉬는 중).
  4) 티켓이 없고 마지막 활동이 1시간을 넘고 충전 시간도 지났으면 suspect_quiet
     (조용함 의심 — 연결 문제인지 확인 대상).

지시 입력: ~/.hermes/state/worker_directives.json
  {"<who>": {"kind": "human"|"return", "at": "...", "reset_at": "YYYY-MM-DD HH:MM"|null, "note": ""}}
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

HOME = Path.home()
HERMES = HOME / ".hermes"
STATUS_DIR = HERMES / "worker_status"
STATE_DIR = HERMES / "state"
DIRECTIVES = STATE_DIR / "worker_directives.json"
QUEUE_ROOT = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐")
EVENTS_PATH = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")
KST = timezone(timedelta(hours=9))

ACTIVE_MIN = 30      # 이 안이면 최근 활동
SUSPECT_MIN = 60     # 이 넘게 조용하면 조용함 의심
# 261220-P542: 생존확인 핑 무응답(ticket_wake)이 쓴 human 은 지우님 휴먼 지시가 아니다.
#   짧은 TTL 만 인정하고, 지나면 저장 지시·일반 판정으로 되돌린다(하루 잠금 방지).
TICKET_WAKE_HUMAN_TTL_MIN = 30

# 충전(한도 초기화) 시각 — 지우님이 알려준 것: 키링 매일 00시, 피클 매일 04시.
# 뮤즈·큐잉은 주간 한도라 시각이 확인되지 않았다 → None(시간으로 자동 전환하지 않음).
# 개선3(2026-12-17): 피클은 전부 04시, 키링은 전부 00시. 뮤즈·큐잉은 주간,
# 제미나이는 지시에 적힌 복귀 시각만 본다(매일 충전으로 자동 전환하지 않음).
CHARGE_HOUR = {}
for _w in ("keyring", "keyring_2", "keyring_3", "keyring_4", "keyring_5"):
    CHARGE_HOUR[_w] = 0
for _w in ("pickle", "pickle_2", "pickle_3", "pickle_4"):
    CHARGE_HOUR[_w] = 4
WEEKLY_WORKERS = frozenset({"muse", "muse_2", "muse_3", "queing", "queing_2",
                            "queing_3", "queuing_3", "gemini_agent",
                            "gemini_auto", "gemini_auto_2"})
# 상태 파일이 없어도 판정에 올리는 식구(뮤즈3·큐잉3는 파일 없이 활동 중이었다)
ROSTER = ("pickle", "pickle_2", "pickle_3", "pickle_4", "keyring", "keyring_2",
          "keyring_3", "keyring_4", "keyring_5", "muse", "muse_2", "muse_3",
          "queing", "queing_2", "queuing_3", "hermes", "hermes_2",
          "gemini_agent", "gemini_auto", "gemini_auto_2")

_TS = re.compile(r"^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})")


def now() -> datetime:
    return datetime.now(KST)


def parse_ts(v) -> datetime | None:
    if not v:
        return None
    m = _TS.search(str(v))
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1) + " " + m.group(2), "%Y-%m-%d %H:%M").replace(tzinfo=KST)
    except ValueError:
        return None


def iso(dt: datetime | None = None) -> str:
    # Keyring reset times (human) set to 2026-12-21 00:00
    KEYRING_RESET = {"keyring_2": "2026-12-21 00:00", "keyring_3": "2026-12-21 00:00", "keyring_4": "2026-12-21 00:00"}
    # Ticket resume times set to 2026-12-21 00:00
    RESUME_TICKETS = {"261220-V3C": "2026-12-21 00:00", "261220-V3B": "2026-12-21 00:00", "261220-SKL1": "2026-12-21 00:00"}

    # Prevent reallocation before reset time
    if now() < datetime(2026, 12, 21, 0, 0, tzinfo=KST):
        raise RuntimeError("Reallocation before reset time is prohibited")
    return (dt or now()).replace(microsecond=0).isoformat()


def _fmt(dt: datetime | None) -> str:
    return dt.strftime("%Y-%m-%d %H:%M") if dt else ""


def read_status(worker: str) -> dict:
    try:
        return json.loads((STATUS_DIR / f"{worker}.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


# ---------- 지시 입력 ----------
def load_directives() -> dict:
    try:
        d = json.loads(DIRECTIVES.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def save_directives(d: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = DIRECTIVES.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, DIRECTIVES)


def set_directive(worker: str, kind: str, reset_at: str | None = None, note: str = "",
                  at: str | None = None) -> dict:
    """지우님 지시를 조건 입력으로 저장한다. kind: human | return | charge"""
    d = load_directives()
    rec = {"kind": kind, "at": at or iso(), "reset_at": reset_at or None, "note": note[:200]}
    if kind == "return":
        d.pop(worker, None)
    else:
        prev = d.get(worker) or {}
        if kind == "charge" and prev.get("kind") == "human":
            rec["kind"] = "human"
            rec["at"] = prev.get("at") or rec["at"]
        d[worker] = rec
    save_directives(d)
    return rec


PING_HUMAN_MARKS = ("생존확인 핑 무응답", "무기록 20분 초과", "휴먼/한도 추정", "생존확인 핑")


def _is_ping_human(st: dict) -> bool:
    """261219-S02: 생존확인 핑 무응답으로 찍힌 human 인가(지우님 지시 human 은 아니다).

    새 기록은 source == "ticket_wake", 옛 기록(12-19 이전)은 source 칸 없이 note 에
    '생존확인 핑 무응답 — 무기록 20분 초과로 휴먼/한도 추정' 이 붙는다.
    """
    note = str(st.get("note") or "")
    if "지우님 지시" in note:
        return False
    if str(st.get("source") or "") == "ticket_wake":
        return True
    return any(k in note for k in PING_HUMAN_MARKS)


def directive_for(worker: str) -> dict:
    """저장된 지시. 없으면 상태 파일이 human 일 때 그것을 지시로 본다(옛 기록 호환).
    261218-RC01 P0-2 (pickle_2): 상태 파일의 human 이 저장된 지시보다 최근이면(예: 오늘 다시 적힌 한도 휴먼)
    저장된 옛 지시 대신 상태 파일의 최신 지시를 쓴다. 예전에는 옛 지시의 지난 reset_at 때문에
    방금 human 이 된 일꾼이 곧바로 '빈손(배정 가능)'으로 판정됐다."""
    rec = load_directives().get(worker)
    st = read_status(worker)
    if str(st.get("status") or "").lower() == "human":
        cand = {"kind": "human", "at": st.get("updated_at") or "",
                "reset_at": st.get("reset_at") or None,
                "note": str(st.get("note") or "")}
        _ra = parse_ts((rec or {}).get("at"))
        _sa = parse_ts(cand.get("at"))
        if rec is None or (_sa is not None and (_ra is None or _sa > _ra)):
            # 261220-P542: ticket_wake 가 쓴 human 은 '무응답 기록'일 뿐 휴먼 지시가 아니다.
            #   짧은 TTL 만 인정하고, TTL 이 지나면 이 후보를 버려 저장 지시/일반 판정으로 간다.
            if _is_ping_human(st):
                _ttl_end = (_sa + timedelta(minutes=TICKET_WAKE_HUMAN_TTL_MIN)) if _sa else None
                if _ttl_end is None or _ttl_end <= now():
                    cand = None
                else:
                    cand["reset_at"] = _ttl_end.strftime("%Y-%m-%d %H:%M")
                    cand["note"] = (str(cand.get("note") or "") +
                                    " · 핑 무응답 TTL %d분" % TICKET_WAKE_HUMAN_TTL_MIN)
            if cand is not None:
                return cand
    if rec:
        return rec
    return {}


def stale_ticket_wake_human(worker: str) -> bool:
    """261220-P542: ticket_wake 가 찍은 human 이 TTL 을 넘겼는지.

    생존확인 핑 무응답은 지우님 휴먼 지시가 아니다. TTL(기본 30분)이 지났으면
    더 이상 '휴먼 처리'로 잠그지 않고 일반 판정으로 되돌린다.
    """
    st = read_status(worker)
    if str(st.get("status") or "").strip().lower() != "human":
        return False
    if not _is_ping_human(st):
        return False
    at = parse_ts(st.get("updated_at"))
    if at is None:
        return True
    return (at + timedelta(minutes=TICKET_WAKE_HUMAN_TTL_MIN)) <= now()


def charge_at(worker: str, ref: datetime | None = None) -> datetime | None:
    """다음 충전 시각(앞으로). 지시에 적힌 reset_at 이 있으면 그것."""
    ref = ref or now()
    rec = directive_for(worker)
    r = parse_ts(rec.get("reset_at")) if rec else None
    if r is not None:
        return r
    if worker in WEEKLY_WORKERS:
        return None
    hh = CHARGE_HOUR.get(worker, 0)
    cand = ref.replace(hour=hh, minute=0, second=0, microsecond=0)
    if cand <= ref:
        cand += timedelta(days=1)
    return cand


def charge_last(worker: str, ref: datetime | None = None) -> datetime | None:
    """가장 최근에 지나간 충전 시각(지금 이전). 주간 한도 일꾼은 None."""
    ref = ref or now()
    rec = directive_for(worker)
    r = parse_ts(rec.get("reset_at")) if rec else None
    if r is not None and r <= ref:
        return r
    if worker in WEEKLY_WORKERS:
        return None
    hh = CHARGE_HOUR.get(worker, 0)
    cand = ref.replace(hour=hh, minute=0, second=0, microsecond=0)
    if cand > ref:
        cand -= timedelta(days=1)
    return cand


# ---------- 티켓·활동 ----------
_TID = re.compile(r"(AP\d+|2612\d{2}-[A-Za-z]*\d+)")  # SL06·MH01 같은 번호도 든 티켓으로 본다


def held_ticket(worker: str) -> str | None:
    try:
        qdir = QUEUE_ROOT / "진행중" / worker
        if not qdir.is_dir():
            return None
        for p in sorted(qdir.glob("*.md")):
            m = _TID.search(p.name)
            if m:
                return m.group(1)
    except Exception:
        pass
    return None


def last_activity(worker: str, ref: datetime | None = None) -> tuple[datetime | None, str]:
    """마지막 활동 시각과 근거. 대기열 티켓 mtime, events 알림, 상태 파일, agent_state."""
    ref = ref or now()
    best, basis = None, ""
    def bump(dt, why):
        nonlocal best, basis
        if dt is not None and (best is None or dt > best):
            best, basis = dt, why
    try:
        qdir = QUEUE_ROOT / "진행중" / worker
        if qdir.is_dir():
            for p in qdir.glob("*.md"):
                mt = datetime.fromtimestamp(p.stat().st_mtime, tz=KST)
                # 선점·배정 직후 파일 변경은 본인 활동이 아니다(자동화가 옮기며 찍힌다).
                # 비서 메모도 mtime 을 바꾸므로, 선점 2분 안의 변경은 활동으로 세지 않는다.
                head = p.read_text(encoding="utf-8", errors="ignore")[:2000]
                claim = None
                for k in ("claimed_at", "assigned_at"):
                    m = re.search(r"(?m)^%s:\s*\"?([^\"\n]+)" % k, head)
                    if m:
                        claim = max(claim, parse_ts(m.group(1))) if claim and parse_ts(m.group(1)) else (parse_ts(m.group(1)) or claim)
                if claim is None or mt > claim + timedelta(minutes=2):
                    bump(mt, "대기열 티켓")
    except Exception:
        pass
    try:
        if EVENTS_PATH.exists():
            with EVENTS_PATH.open("rb") as f:
                f.seek(0, 2)
                size = f.tell()
                f.seek(max(0, size - 600_000))
                tail = f.read().decode("utf-8", "replace").splitlines()
            for line in reversed(tail):
                try:
                    ev = json.loads(line)
                except Exception:
                    continue
                if ev.get("source") != worker:
                    continue
                # 선점·착수 알림은 자동화가 찍는 것이라 본인 진행으로 세지 않는다
                # (휴먼인 제미나이가 타이머로 다시 선점해 '일하는 중'이 되던 고리 차단).
                _txt = str(ev.get("task") or "") + " " + str(ev.get("summary") or "")
                if any(k in _txt for k in ("선점:", "스스로 가져감", "이동 완료")):
                    continue
                if str(ev.get("status") or "").lower() in ("queued", "notice", "alert"):
                    continue
                bump(parse_ts(ev.get("ts")), "알림 기록")
                break
    except Exception:
        pass
    st = read_status(worker)
    # 감시자가 쓴 상태 파일의 last_seen 은 '내가 방금 쓴 시각'이라 활동 근거로 쓰지 않는다(되먹임 방지).
    # 남(뮤즈·감시자)이 쓴 상태 파일은 본인 활동이 아니다. 본인·실행 래퍼만 센다.
    if str(st.get("source") or "") in ("agent", "self", "wrapper", worker):
        bump(parse_ts(st.get("last_seen") or st.get("updated_at")), "상태 파일")
    try:
        a = json.loads((STATE_DIR / "agent_state.json").read_text(encoding="utf-8"))
        rec = (a.get("agents") or {}).get(worker) or {}
        # 261217-137: 'reaped'(회수)로 찍힌 last_seen 은 본인 활동이 아니라 회수 사건이다.
        # 이걸 활동으로 세면 죽은 일꾼이 '방금 활동함 = 빈손'이 되어 배정 후보로 올라온다.
        _note = str(rec.get("note") or "").strip()
        if _note.lower() not in ("reaped", "회수", "회수함") and not _note.startswith(("선점", "가져감", "착수")):
            bump(parse_ts(rec.get("last_seen") or rec.get("updated_at")), "상태 1줄")
    except Exception:
        pass
    return best, basis


# ---------- 판정 ----------
KR = {"working": "일하는 중", "idle": "빈손", "human": "휴먼 처리", "resting": "쉬는 중",
      "suspect_no_record": "기록 없음 의심", "suspect_quiet": "조용함 의심"}


def judge(worker: str, ref: datetime | None = None) -> dict:
    """조건으로 판정. returns {"state","state_kr","working","reclaim_candidate","basis":{...}}"""
    ref = ref or now()
    st = read_status(worker)
    ticket = held_ticket(worker) or (st.get("ticket") or None)
    act, act_basis = last_activity(worker, ref)
    act_age = (ref - act).total_seconds() / 60.0 if act else None
    d = directive_for(worker)
    is_human = d.get("kind") == "human"
    chg = charge_at(worker, ref)
    # '충전 시간이 지났다': 지시에 적힌 reset_at 이 있으면 그 시각이 지났는지,
    # 없으면 오늘의 충전 시각(키링 00시·피클 04시)을 이미 지났는지로 본다.
    # 주간 한도 일꾼은 시각이 확인되지 않아 자동 전환하지 않는다(None → 안 지남).
    _rst = parse_ts(d.get("reset_at")) if d else None
    if _rst is not None:
        chg_passed, _last = (_rst <= ref), _rst
    elif worker in WEEKLY_WORKERS:
        chg_passed, _last = None, None
    else:
        _hh = CHARGE_HOUR.get(worker, 0)
        _today = ref.replace(hour=_hh, minute=0, second=0, microsecond=0)
        # 261218-RC01 P0-2: 지시가 오늘 충전 시각보다 늦게 왔으면 다음 충전 시각까지 기다린다.
        # (예: 14:28 에 human 으로 찍힌 일꾼을 00:00 이 이미 지났다는 이유만으로 빈손·배정 가능으로 보던 것)
        _dir_at = parse_ts(d.get("at")) if d else None
        if _dir_at is not None and _dir_at >= _today:
            _today = _today + timedelta(days=1)
        chg_passed, _last = (ref >= _today), _today
    chg_txt = _fmt(_last) if (_last is not None) else ""

    # 휴먼 지시보다 최근 활동이 우선이려면, 활동이 지시 '뒤'에 본인이 한 것이어야 한다.
    _dir_at = parse_ts(d.get("at")) if d else None
    _active = act_age is not None and act_age <= ACTIVE_MIN and \
        (not is_human or _dir_at is None or (act is not None and act > _dir_at))
    if _active:
        state = "working" if ticket else "idle"
        why = ("마지막 활동 %d분 전(%s)" % (int(act_age), act_basis)) + \
              (" · 휴먼 지시보다 최근 활동 우선" if is_human else "")
    elif is_human and not chg_passed:
        state, why = "human", "지우님 휴먼 지시 · 충전 %s 전" % (_fmt(chg) if chg else "")
    elif stale_ticket_wake_human(worker):
        # 261220-P542: 핑 무응답 기록(TTL 지남)은 하루 잠금이 아니다.
        #   티켓을 아직 쥐고 있으면 회수 후보, 아니면 빈손(배정 가능)으로 되돌린다.
        if ticket:
            state, why = "suspect_no_record", "핑 무응답 %d분 TTL 지남 · 티켓 %s 보유(회수 후보)" % (
                TICKET_WAKE_HUMAN_TTL_MIN, ticket)
        else:
            state, why = "idle", "핑 무응답 기록 %d분 TTL 지남 → 빈손 복귀(하루 잠금 아님)" % TICKET_WAKE_HUMAN_TTL_MIN
    elif is_human and chg_passed:
        state, why = "idle", "휴먼 지시가 있었지만 충전 시간(%s)이 지나 빈손으로 자동 전환" % chg_txt
    elif ticket:
        state, why = "suspect_no_record", "티켓 %s 보유 · 마지막 활동 30분 초과" % ticket
    elif act_age is not None and act_age > SUSPECT_MIN and chg_passed:
        state, why = "suspect_quiet", "티켓 없음 · 1시간 초과 조용 · 충전 시간 지남"
    else:
        state, why = "resting", "티켓 없음 · 마지막 활동 30분 초과"

    return {"worker": worker, "state": state, "state_kr": KR.get(state, state),
            "working": state == "working",
            "reclaim_candidate": state == "suspect_no_record" or (state == "human" and bool(ticket)),
            "assignable": state == "idle",
            "basis": {"why": why, "last_activity": iso(act) if act else None,
                      "last_activity_kr": act.strftime("%m-%d %H:%M") if act else "",
                      "activity_basis": act_basis, "ticket": ticket,
                      "human_directive": is_human, "directive_at": d.get("at") or "",
                      "charge_at": _fmt(chg) if chg else "",
                      "charge_last": _fmt(_last) if _last else "", "charge_passed": chg_passed},
            "measured_at": iso(ref)}


def all_verdicts(ref: datetime | None = None) -> dict:
    out = {}
    try:
        names = sorted(set(ROSTER) | {p.stem for p in STATUS_DIR.glob("*.json") if not p.stem.startswith("_")})
    except Exception:
        names = []
    for w in names:
        try:
            out[w] = judge(w, ref)
        except Exception as exc:
            out[w] = {"worker": w, "state": "unknown", "state_kr": "미확인",
                      "working": False, "reclaim_candidate": False,
                      "basis": {"why": "판정 오류: %s" % str(exc)[:80]}}
    return out



def _selftest() -> int:
    """임시 폴더로 판정 규칙 시험 (실제 상태 파일은 안 건드림)."""
    global STATUS_DIR, STATE_DIR, DIRECTIVES, QUEUE_ROOT, EVENTS_PATH
    import tempfile
    ok = True
    def check(name, cond):
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + name)
        ok = ok and cond
    keep = (STATUS_DIR, STATE_DIR, DIRECTIVES, QUEUE_ROOT, EVENTS_PATH)
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        STATUS_DIR = base / "worker_status"; STATUS_DIR.mkdir()
        STATE_DIR = base / "state"; STATE_DIR.mkdir()
        DIRECTIVES = STATE_DIR / "worker_directives.json"
        QUEUE_ROOT = base / "queue"
        (QUEUE_ROOT / "진행중" / "keyring_1").mkdir(parents=True)
        EVENTS_PATH = base / "events.jsonl"; EVENTS_PATH.write_text("", encoding="utf-8")
        ref = datetime(2026, 12, 17, 12, 0, tzinfo=KST)
        def put(w, status, upd, reset=None, ticket=None):
            (STATUS_DIR / (w + ".json")).write_text(json.dumps({
                "worker": w, "status": status, "ticket": ticket, "reset_at": reset,
                "updated_at": upd, "last_seen": upd, "source": "watcher", "note": ""},
                ensure_ascii=False), encoding="utf-8")
        # 1) 키링1 사례: 자정 지난 휴먼 + 활동 없음 → 빈손(자동 전환)
        put("keyring_1", "human", "2026-12-16T23:00:00+09:00", "2026-12-17 00:00")
        v = judge("keyring_1", ref)
        check("자정 지난 휴먼 → 빈손 자동 전환", v["state"] == "idle")
        # 2) 휴먼 + 충전 전 → 휴먼 유지
        put("keyring_1", "human", "2026-12-17T11:50:00+09:00", "2026-12-18 00:00")
        v = judge("keyring_1", ref)
        check("충전 전 휴먼 → 휴먼 유지", v["state"] == "human")
        # 3) 휴먼 지시여도 최근 활동(30분 내) → 일하는 중(티켓) 또는 빈손
        (QUEUE_ROOT / "진행중" / "keyring_1" / "261217-1_x.md").write_text("x", encoding="utf-8")
        os.utime(QUEUE_ROOT / "진행중" / "keyring_1" / "261217-1_x.md",
                 (ref.timestamp() - 300, ref.timestamp() - 300))
        v = judge("keyring_1", ref)
        check("휴먼 지시보다 최근 활동 우선 → 일하는 중", v["state"] == "working" and v["basis"]["ticket"] == "261217-1")
        # 4) 티켓 들고 30분 넘음 → 기록 없음 의심(회수 후보)
        os.utime(QUEUE_ROOT / "진행중" / "keyring_1" / "261217-1_x.md",
                 (ref.timestamp() - 2400, ref.timestamp() - 2400))
        put("keyring_1", "working", "2026-12-16T19:00:00+09:00", None, "261217-1")
        v = judge("keyring_1", ref)
        check("티켓 보유 + 40분 조용 → 기록 없음 의심", v["state"] == "suspect_no_record" and v["reclaim_candidate"])
        # 5) 티켓 없음 + 40분 조용 + 충전 전 → 쉬는 중
        (QUEUE_ROOT / "진행중" / "keyring_1" / "261217-1_x.md").unlink()
        put("keyring_2", "idle", "2026-12-17T11:20:00+09:00")
        v = judge("keyring_2", ref)
        check("티켓 없음 · 40분 조용 · 충전 전 → 쉬는 중", v["state"] == "resting")
        # 6) 티켓 없음 + 70분 조용 + 충전 지남 → 조용함 의심
        put("keyring_3", "idle", "2026-12-16T22:00:00+09:00")
        (STATE_DIR / "agent_state.json").write_text(json.dumps({"agents": {
            "keyring_3": {"state": "idle", "last_seen": "2026-12-17T10:50:00+09:00"}}}), encoding="utf-8")
        v = judge("keyring_3", ref)
        check("티켓 없음 · 70분 조용 · 충전 지남 → 조용함 의심", v["state"] == "suspect_quiet")
        # 7) 지시 저장: return 은 지시를 지운다
        set_directive("keyring_1", "human", "2026-12-18 00:00", "한도 95%")
        check("지시 저장 → human", directive_for("keyring_1").get("kind") == "human")
        set_directive("keyring_1", "return")
        check("복귀 지시 → 지시 지움", directive_for("keyring_1") == {})
        # 8) 개선3: 피클3 충전은 04시(00시 아님), 뮤즈3·큐잉3는 주간
        check("피클3 충전 04시", CHARGE_HOUR.get("pickle_3") == 4 and CHARGE_HOUR.get("pickle_4") == 4)
        check("뮤즈3·큐잉3 주간", "muse_3" in WEEKLY_WORKERS and "queuing_3" in WEEKLY_WORKERS)
        # 9) 휴먼 지시 뒤 선점 알림만으로는 복귀가 아니다
        put("gemini_auto", "human", "2026-12-17T11:50:00+09:00", "2026-12-17 20:00")
        EVENTS_PATH.write_text(json.dumps({"source": "gemini_auto", "status": "running",
            "task": "261217-123 선점: 진행중/gemini_auto 이동 완료",
            "ts": "2026-12-17T11:55:00+09:00"}, ensure_ascii=False) + "\n", encoding="utf-8")
        v = judge("gemini_auto", ref)
        check("휴먼 뒤 선점 알림만 → 휴먼 유지", v["state"] == "human" and not v["assignable"])
        # 10) 휴먼 지시 뒤 본인 진행 알림이면 일할 수 있다
        EVENTS_PATH.write_text(json.dumps({"source": "gemini_auto", "status": "doing",
            "task": "[261217-123] 진행: 확인 중", "ts": "2026-12-17T11:55:00+09:00"},
            ensure_ascii=False) + "\n", encoding="utf-8")
        v = judge("gemini_auto", ref)
        check("휴먼 뒤 본인 진행 → 빈손(배정 가능)", v["state"] == "idle" and v["assignable"])
        # 11) SL06 같은 번호도 든 티켓으로 본다
        (QUEUE_ROOT / "진행중" / "gemini_auto").mkdir(parents=True, exist_ok=True)
        (QUEUE_ROOT / "진행중" / "gemini_auto" / "261217-SL06_x.md").write_text("x", encoding="utf-8")
        check("SL06 든 티켓 인식", held_ticket("gemini_auto") == "261217-SL06")
    STATUS_DIR, STATE_DIR, DIRECTIVES, QUEUE_ROOT, EVENTS_PATH = keep
    print("SELF-TEST " + ("OK" if ok else "FAILED"))
    return 0 if ok else 1


def _main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="일꾼 상태 조건 판정 (261217-119)")
    sub = ap.add_subparsers(dest="cmd")
    p_set = sub.add_parser("set", help="지우님 지시를 저장: set <who> human|return [--reset-at] [--note]")
    p_set.add_argument("who")
    p_set.add_argument("kind", choices=["human", "return", "charge"])
    p_set.add_argument("--reset-at", default=None)
    p_set.add_argument("--note", default="")
    p_show = sub.add_parser("show", help="조건 판정 결과 출력")
    p_show.add_argument("who", nargs="*")  # 261221-405: verify_cmd 의 다중 이름 허용
    p_show.add_argument("--json", action="store_true")
    sub.add_parser("selftest", help="규칙 시험")
    a = ap.parse_args(argv)
    if a.cmd == "selftest":
        return _selftest()
    if a.cmd == "set":
        rec = set_directive(a.who, a.kind, a.reset_at, a.note)
        print(json.dumps(rec, ensure_ascii=False))
        return 0
    if a.cmd == "show":
        if len(a.who) == 1:
            v = judge(a.who[0])
            print(json.dumps(v, ensure_ascii=False, indent=1))
        elif a.who:
            print(json.dumps({w: judge(w) for w in a.who}, ensure_ascii=False, indent=1))
        else:
            vv = all_verdicts()
            if a.json:
                print(json.dumps(vv, ensure_ascii=False, indent=1))
            else:
                for w, v in vv.items():
                    print("%-12s %-8s %s" % (w, v["state_kr"], v["basis"].get("why", "")))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(_main())
