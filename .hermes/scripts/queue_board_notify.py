#!/usr/bin/env python3
"""queue_board_notify.py — queue_board 알림 보조 (2026-12-16, 261216-168 1단계 분리).

queue_board.py 가 5,000줄을 넘어, 알림(화면 출력·/events 게시·상태 이벤트 자동 발행) 보조 함수군을
먼저 떼어 냈다. queue_board.py 는 이 파일의 이름들을 from queue_board_notify import ... 로 그대로 쓴다.
이 파일은 queue_board 를 import 하지 않는다(순환 import 금지).
"""
import json
import re
import sys
import urllib.request
import os

# --- 261217-48 state_wake 훅 ---
def _state_wake_emit(stage, ticket="", who=""):
    """상태 변화 1건을 state_wake 로 넘긴다. 실패해도 알림 본선은 계속 간다."""
    try:
        import sys as _s
        _d = os.path.dirname(os.path.abspath(__file__))
        if _d not in _s.path:
            _s.path.insert(0, _d)
        import state_wake as _sw
        _sw.emit(stage, ticket=ticket or "", who=who or "")
    except Exception:
        pass

from hermes_secrets import read as _hs_read  # 비밀 단일 입구 (queue_board 와 같은 방식)

EVENTS_URL = "http://127.0.0.1:8090/events"
TOKEN = _hs_read("factory_supervisor")


def say(msg):
    print(msg)


def _state_wake_emit_from_event(ev):
    """새 티켓 생성(assigned) 이벤트만 'add' 로 넘긴다(알림 폭주 방지)."""
    try:
        if (ev or {}).get("status") != "assigned":
            return
        task = str((ev or {}).get("task") or "")
        if "새 티켓" not in task:
            return
        import re as _re
        m = _re.match(r"\[(\d{6}-\d+)\]", task)
        _state_wake_emit("add", m.group(1) if m else "", (ev or {}).get("source", ""))
    except Exception:
        pass

# 261221-BETTER1D audit
_AUDIT_LOG=os.path.expanduser('~/.hermes/instruction_ticket_audit.jsonl')
_TICKET_RE=re.compile(r'(?:2612\d{2}|AA\d+|auto_\d{6})[-_][A-Za-z0-9]+|\[\d{6}-[A-Za-z0-9]+\]')
def _audit_instruction(ev):
    try:
        ev=ev or {}
        text=' '.join(str(ev.get(k) or '') for k in ('task','summary','ticket_id'))
        if not any(k in text for k in ('지시','요청','가져가','처리해','진행해','막힘','ask')): return None
        has=bool(ev.get('ticket_id') or _TICKET_RE.search(text))
        urgent=any(k in text for k in ('긴급','막힘','ask','BLOCKED'))
        rec={'ts':__import__('datetime').datetime.now().isoformat(timespec='seconds'),'source':ev.get('source',''),'has_ticket':has,'urgent':urgent,'task':str(ev.get('task') or '')[:120]}
        with open(_AUDIT_LOG,'a',encoding='utf-8') as f: f.write(json.dumps(rec,ensure_ascii=False)+'\n')
        return has
    except Exception:
        return None
def post_event(ev, quiet=False):
    _audit_instruction(ev)
    _state_wake_emit_from_event(ev)
    req = urllib.request.Request(
        EVENTS_URL, data=json.dumps(ev, ensure_ascii=False).encode(),
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"},
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return r.read(200).decode()
    except Exception as exc:
        if not quiet:
            print(f"[warn] /events 게시 실패: {exc}", file=sys.stderr)
        return None

# ---------- 상태 이벤트 자동 발행 (261214-47) ----------
# 가져가기·진행 기록·완료·반납·넘기기가 사람 손을 거치지 않고 이벤트를 쏜다.
# 이벤트 한 건만 읽어도 티켓 번호·사람·단계·다음 할 일 3줄이 보이게 한다.
_STAGE_NEXT = {
    "가져감": ["티켓 본문과 대상 파일을 확인한다",
               "고치기 전 백업을 만들고 겹치는 파일이 없는지 본다",
               "진행 기록을 남기며 작업한다"],
    "진행": ["남은 단계를 이어서 한다",
             "막히면 이유와 결정할 사람을 적는다",
             "끝나면 다섯 가지를 적고 완료한다"],
    "완료": ["다음 대기 일을 가져간다",
             "결과가 이상하면 티켓 증거 자리부터 본다",
             "같은 실수가 반복되면 규칙으로 남긴다"],
    "반납": ["다시 시작할 시간 뒤에 가져갈 사람을 정한다",
             "받는 사람은 체크리스트부터 보고 이어받는다",
             "겹치는 파일이 없는지 확인하고 시작한다"],
    "넘김": ["받는 사람은 체크리스트 첫 단계부터 확인한다",
             "확인 방법으로 지금 상태를 검증한다",
             "되돌리기 방법을 숙지하고 시작한다"],
    "보류": ["결정할 사람이 판단한다",
             "다시 시작할 날짜에 재개한다",
             "판단이 끝나면 체크리스트를 붙여 넘긴다"],
    "취소": ["같은 일을 다시 만들지 않는다",
             "취소 이유가 바뀌면 새 티켓으로 만든다",
             "관련 티켓이 있으면 그쪽에 이어 적는다"],
}


def _split_steps(raw):
    """--next/--checklist 인자(줄바꿈·;·| 구분)를 단계 목록으로."""
    if not raw:
        return []
    if isinstance(raw, (list, tuple)):
        items = [str(x) for x in raw]
    else:
        items = re.split(r"[\n;|]+", str(raw))
    out = []
    for it in items:
        s = re.sub(r"^\s*(?:[-*]\s*)?(?:\[[ xX]\]\s*)?(?:\d+[.)]\s*)?", "", it).strip()
        if s:
            out.append(s[:160])
    return out


def _checklist_section(body):
    """본문의 인수인계/체크리스트/다음 할 일 절 텍스트를 돌려준다(없으면 '')."""
    if not body:
        return ""
    lines = body.splitlines()
    for i, ln in enumerate(lines):
        if re.match(r"^#{1,4}\s", ln) and any(
                k in ln for k in ("인수인계", "체크리스트", "다음 할 일", "넘길 때")):
            buf = []
            for ln2 in lines[i + 1:]:
                if re.match(r"^#{1,4}\s", ln2):
                    break
                buf.append(ln2)
            return "\n".join(buf).strip()
    return ""


def _extract_next_steps(body, limit=3):
    """본문에서 다음 할 일을 뽑는다: 체크리스트 절 → 안 끝난 체크박스 순."""
    sec = _checklist_section(body)
    if sec:
        steps = []
        for ln in sec.splitlines():
            s = ln.strip()
            if re.match(r"^(?:[-*]|\d+[.)])\s", s) and not re.match(
                    r"^[-*]\s*\[[xX]\]", s):
                steps.append(re.sub(
                    r"^\s*(?:[-*]\s*)?(?:\[[ xX]\]\s*)?(?:\d+[.)]\s*)?",
                    "", s).strip())
        steps = [s[:160] for s in steps if s]
        if steps:
            return steps[:limit]
    _pat = re.compile(r"^\s*[-*]\s*\[ \]\s*(.+)$|^\s*[-*]\s*\d[.)]\s*(.+)$", re.M)
    steps = [((m.group(1) or m.group(2)) or "").strip()[:160]
             for m in _pat.finditer(body or "")]
    return steps[:limit]


def _validate_handoff_checklist(text):
    """넘길 때 체크리스트 필수 규칙: 할 일 3~5단계·확인 방법·되돌리기.
    빠진 것을 목록으로 돌려준다(다 있으면 빈 목록)."""
    missing = []
    steps = []
    for ln in (text or "").splitlines():
        s = ln.strip()
        if re.match(r"^(?:[-*]|\d+[.)])\s", s):
            body_s = re.sub(r"^\s*(?:[-*]\s*)?(?:\[[ xX]\]\s*)?(?:\d+[.)]\s*)?",
                            "", s).strip()
            # 확인 방법·되돌리기 줄은 단계 수에서 뺀다
            if body_s and not body_s.startswith(("확인 방법", "확인방법", "되돌리기")):
                steps.append(body_s)
    if not (3 <= len(steps) <= 5):
        missing.append(f"할 일 3~5단계 (지금 {len(steps)}단계)")
    if "확인 방법" not in (text or "") and "확인방법" not in (text or ""):
        missing.append("확인 방법 한 줄")
    if "되돌리기" not in (text or ""):
        missing.append("되돌리기 한 줄")
    return missing


def _status_event(stage, status, who, meta, stem, body="", summary="",
                  next_steps=None, to="all", files=None, no_event=False):
    """상태 변화 한 건을 팀 전체(all) 이벤트로 자동 발행한다.
    요약 첫 줄에 [티켓] 단계·사람, 이어서 다음 할 일 3줄을 반드시 넣는다."""
    if no_event:
        return None
    tid = (meta or {}).get("id") or "?"
    # 261222-ASSIGN-LOOP1: 넘김 알림 묶음. 같은 티켓 넘김 이벤트는 10분에 1건만
    # 내보내 깨우기가 반복되지 않게 한다(입구 가드와 이중 방어).
    if stage == "넘김":
        try:
            import json as _json, os as _os, time as _time
            _sp = _os.path.expanduser("~/.hermes/state/handoff_event_dedup.json")
            _os.makedirs(_os.path.dirname(_sp), exist_ok=True)
            try:
                _st = _json.loads(open(_sp, encoding="utf-8").read() or "{}")
            except Exception:
                _st = {}
            _key = f"{tid}:{to}"
            _last = float(_st.get(_key) or 0)
            if _time.time() - _last < 600:
                return None
            _st[_key] = _time.time()
            _st = {k: v for k, v in _st.items() if _time.time() - float(v or 0) < 86400}
            open(_sp, "w", encoding="utf-8").write(_json.dumps(_st))
        except Exception:
            pass
    title = (meta or {}).get("title") or stem
    steps = _split_steps(next_steps) or _extract_next_steps(body)
    for d in _STAGE_NEXT.get(stage, _STAGE_NEXT["진행"]):
        if len(steps) >= 3:
            break
        if d not in steps:
            steps.append(d)
    steps = steps[:3]
    lines = [f"[{tid}] {stage} · 사람: {who} · {title}"]
    if summary:
        lines.append(str(summary)[:500])
    lines.append("다음 할 일:")
    lines.extend(f"{i}. {s}" for i, s in enumerate(steps, 1))
    ev = {"source": who or "queue_board", "to": to or "all",
          "task": f"[{tid}] {stage}: {title}"[:200], "status": status,
          "summary": "\n".join(lines),
          "ticket_id": tid, "actor": who, "stage": stage,
          "next_steps": steps}
    if files:
        ev["files"] = files
    _r = post_event(ev)
    _state_wake_emit(stage, tid, who)
    return _r
