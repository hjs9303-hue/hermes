#!/usr/bin/env python3
"""공지 전파 확인(broadcast) — 보내기만 하던 공지를 '누가 읽었나'까지 잰다.

2026-12-14 지우님: "팀전체에 공지해도 에이전트들이 이해했다는 확인이 안오니까
공지전파가 의미있는건지 싶어 개선해줘"

원인: /events?for=<이름> 를 읽는 코드가 헤르메스(inbox_watcher) 말고는 없었다.
      게시판은 사실상 쓰기 전용이었고, 읽는 사람이 없으니 확인이 올 수 없었다.

이 도구가 하는 일
  send   공지를 팀/전체에 보내고, 받는 사람 명단과 함께 추적 ID 를 남긴다
         규칙·구조 변경 성격이면 말로만 돌리지 않고 백로그 큐 대기(pri=1) 티켓으로 직행시킨다
  status 추적 ID 의 읽음 현황(읽음/안 읽음/이해 확인)을 보여준다
  ack    에이전트가 "읽었고 이렇게 이해했다"를 남긴다 (읽는 루프가 부른다)
  inbox  내 앞으로 온 공지 중 아직 확인 안 한 것을 돌려준다 (읽는 루프가 부른다)
  watch  확인 안 된 공지가 있으면 한 번 알린다 (타이머가 부른다)
  prune  옛 공지의 확인 대상 명부를 지금 명부 기준으로 정리한다 (퇴역 이름 제거)

2026-12-17 (261217-51) 지우님 승인 #36238·#36233:
  1) 규칙·구조 변경 공지는 --required --priority 1 기본값으로 대기 티켓에 직행.
     broadcast 는 단순 안내(note)에만 쓴다.
  2) 확인 대상(expected)을 지금 명부(teams.json) 기준으로 센다. 보낼 때 박제한
     명부에 남은 퇴역 이름이 '영원한 미확인'으로 숫자를 막지 않는다.
  3) 키링 부스터 파생명(keyring_3_1 / keyring_3-1 …)은 부모 계열(keyring_3)과
     같은 사람으로 접어서 인정한다.

저장: ~/.hermes/registry/broadcasts.json  (읽음 상태는 events.jsonl 과 별개)
"""
import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

HOME = os.path.expanduser("~")
STORE = os.path.join(HOME, ".hermes", "registry", "broadcasts.json")
SECRET = os.path.join(HOME, ".hermes", "registry", "secrets", "factory_supervisor.secret")
EVENTS = "http://127.0.0.1:8090/events"
KST = timezone(timedelta(hours=9))

# 261217-51: 규칙·구조 변경 성격을 알아보는 말들.
#   강한 표지(하나라도 있으면 규칙 변경) / 약한 표지(두 개 이상이면 규칙 변경).
RULE_STRONG = (
    "규칙 변경", "규칙변경", "규칙 개정", "구조 변경", "구조변경", "구조 개편",
    "규정 변경", "규정변경", "편제 변경", "명부 변경", "정책 변경", "지침 변경",
    "헌법", "새 규칙", "규칙으로 정", "규칙으로 못",
)
RULE_WEAK = (
    "규칙", "규정", "편제", "명부", "정책", "지침", "표준", "준수", "의무",
    "금지", "반드시", "필수", "의무화", "통일한다",
)


def now():
    return datetime.now(KST).strftime("%Y-%m-%dT%H:%M:%S+09:00")


def token():
    try:
        return open(SECRET, encoding="utf-8").read().strip()
    except OSError:
        return ""


def api(path, method="GET", data=None, timeout=12):
    # 261227-156 통신정본-1: /events POST 는 정본 queue_board_notify.post_event 경유
    if method == "POST" and not path:
        try:
            import sys as _s, os as _o
            _d = _o.path.dirname(_o.path.abspath(__file__))
            if _d not in _s.path:
                _s.path.insert(0, _d)
            from queue_board_notify import post_event as _canonical_post_event
            _out = _canonical_post_event(data, quiet=True)
            if _out is None:
                return {"_error": "post_event failed"}
            try:
                return json.loads(_out)
            except Exception:
                return {"ok": True}
        except Exception as _e:
            return {"_error": str(_e)[:200]}
    url = EVENTS + path
    body = json.dumps(data, ensure_ascii=False).encode() if data is not None else None
    req = urllib.request.Request(
        url, data=body, method=method,
        headers={"Authorization": "Bearer " + token(), "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode() or "null")
    except urllib.error.HTTPError as e:
        return {"_error": "http %s" % e.code, "_body": e.read().decode()[:300]}
    except Exception as e:
        return {"_error": str(e)[:200]}


def load():
    try:
        with open(STORE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"broadcasts": {}}


def save(d):
    os.makedirs(os.path.dirname(STORE), exist_ok=True)
    tmp = STORE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STORE)


def _roster():
    """bridge_modules.team_roster 를 그대로 쓴다(명부는 teams.json 한 곳)."""
    if HOME not in sys.path:
        sys.path.insert(0, HOME)
    from bridge_modules import team_roster
    return team_roster


def roster_members(to):
    """팀 주소를 구성원 목록으로 편다."""
    try:
        team, mem = _roster().expand(to)
        return (team or to), [m for m in (mem or []) if m]
    except Exception:
        return to, []


# ---------------------------------------------------------------- 이름 접기
def _base_agent(name):
    """부스터 파생명 → 부모 계열.  keyring_3_1 / keyring_3-1 / keyring_3.1 → keyring_3

    2026-12-17 (261217-51): 부스터 모드로 뜬 창은 keyring_3_1 같은 파생명으로
    공지를 읽고 확인을 남긴다. 부모(keyring_3)와 같은 사람이므로 한 사람으로 센다.
    규칙은 team_roster.base_agent 한 곳에만 둔다(이벤트 배달·명부 확장도 같은 규칙).
    """
    try:
        return _roster().base_agent(name)
    except Exception:
        n = str(name or "").strip().lstrip("@")
        return n


def _norm(name):
    """'피클4'·'@pickle_4'·'keyring_3_1' 같은 표기를 정식 이름으로."""
    try:
        return _roster().norm(name)
    except Exception:
        return _base_agent(str(name or "").strip().lstrip("@"))


def _all_roster_names():
    """지금 명부에 적힌 이름 전부(팀 합집합). 못 읽으면 빈 집합."""
    try:
        d = _roster().load()
        out = set()
        for ms in (d.get("teams") or {}).values():
            for m in (ms or []):
                n = _base_agent(m)
                if n:
                    out.add(n)
        return out
    except Exception:
        return set()


def _active_members():
    """지금 식구 명부(~/.hermes/registry/teams.json)에 있는 이름 집합.

    2026-12-17 (261217-08): 퇴역한 계정은 여기 없다.
    2026-12-17 (261217-51): 부스터 파생명도 부모 이름으로 접어서 넣는다.
    """
    return _all_roster_names()


# ---------------------------------------------------------------- 대상 명부
def _expected_now(b):
    """지금 기준 확인 대상(사람) 목록.

    2026-12-17 (261217-51): 예전에는 공지를 보낼 때 박제한 expected 만 셌다.
    그래서 ① 그 뒤 퇴역한 계정이 영원히 '미확인'으로 남아 숫자가 끝내 차지
    않았고(0/20), ② 부스터 파생명으로 확인한 사람은 따로 놀았다.
    이제 박제 명부(expected_sent)를 씨앗으로 두고, 지금 명부에 없는 이름은 빼고,
    파생명은 부모로 접어서 센다. 박제 명부가 비면 주소(to)로 다시 편다.
    """
    sent = b.get("expected_sent")
    if sent is None:
        sent = b.get("expected") or []
    exp = []
    for m in sent:
        n = _norm(m)
        if n and n not in exp:
            exp.append(n)
    if not exp:
        _, mem = roster_members(b.get("to") or "")
        for m in mem:
            n = _norm(m)
            if n and n not in exp:
                exp.append(n)
    active = _active_members()
    if active:
        exp = [m for m in exp if m in active]
    return exp


def _sent_names(b):
    """보낼 때 박제한 명부(정리 전 원본)."""
    sent = b.get("expected_sent")
    if sent is None:
        sent = b.get("expected") or []
    out = []
    for m in sent:
        n = _norm(m)
        if n and n not in out:
            out.append(n)
    return out


def _state(b):
    acks = b.get("acks") or {}
    exp = _expected_now(b)
    # 261217-51: 부스터 파생명으로 남긴 확인도 부모 계열 확인으로 인정한다.
    seen = {}
    for k in acks:
        seen.setdefault(_norm(k), k)
    got = [m for m in exp if m in seen]
    missing = [m for m in exp if m not in seen]
    return got, missing, acks


# ---------------------------------------------------------------- 규칙 변경 감지
def detect_rule_change(title, text):
    """규칙·구조 변경 성격의 공지인가. 맞으면 걸린 말 목록, 아니면 []."""
    hay = "%s\n%s" % (title or "", text or "")
    strong = [k for k in RULE_STRONG if k in hay]
    if strong:
        return strong[:3]
    weak = [k for k in RULE_WEAK if k in hay]
    if len(weak) >= 2:
        return weak[:3]
    return []


def _ticket_for(a, bid, required, prio, matched):
    """필수(규칙 변경) 공지를 백로그 큐 대기 티켓으로 만든다."""
    try:
        import subprocess as _sp
        _qb = os.path.join(HOME, ".hermes", "scripts", "queue_board.py")
        body = (a.text or "").strip()
        how = ("규칙·구조 변경 공지라 말로만 돌리지 않고 대기 티켓으로 직행했습니다"
               " (지우님 승인 #36238·#36233)." if matched else
               "--required 로 지정된 필수 공지입니다.")
        content = ("공지 반영 요청입니다. 공지 ID `%s` — %s\n\n"
                   "%s\n\n"
                   "## 해야 할 일\n%s\n\n"
                   "## 확인 방법\n반영한 내용을 `broadcast.py ack --id %s --agent <내이름> "
                   "--action applied --understood \"무엇을 어떻게\"` 로 남긴다.\n"
                   % (bid, a.title or "(제목 없음)", how, body, bid))
        cmd = ["python3", _qb, "add",
               "--title", "[공지반영] " + (a.title or body[:40]),
               "--content", content,
               "--source", "broadcast:%s" % bid,
               "--priority", str(prio),
               "--approved"]
        rr = _sp.run(cmd, capture_output=True, text=True, timeout=90)
        out = (rr.stdout or "") + (rr.stderr or "")
        m = re.search(r"(\d{6}-\d+)", out)
        if m:
            return m.group(1), out.strip()[:200]
        print("WARN ticket: " + out.strip()[:200], file=sys.stderr)
        return "", out.strip()[:200]
    except Exception as e:
        print("WARN ticket failed: %s" % e, file=sys.stderr)
        return "", str(e)[:200]


def cmd_send(a):
    team, members = roster_members(a.to)
    _t = datetime.now(KST)
    _slug = "".join(ch for ch in (a.to or "") if ch.isalnum())[:6] or "all"
    bid = "bc_" + _t.strftime("%Y%m%d%H%M%S") + "_" + _t.strftime("%f")[:3] + "_" + _slug

    # 2026-12-17 (261217-51): 규칙·구조 변경은 말로만 돌리지 않는다.
    #   --type rule  → 규칙 변경으로 본다
    #   --type note  / --no-required → 강제로 단순 안내
    #   지정 없음    → 제목·본문에서 감지
    kind = (getattr(a, "type", None) or "").strip().lower()
    if kind == "rule":
        matched = ["--type rule"]
    elif kind == "note" or getattr(a, "no_required", False):
        matched = []
    else:
        matched = detect_rule_change(a.title, a.text)
    required = bool(getattr(a, "required", False)) or bool(matched)
    prio = getattr(a, "priority", None)
    if prio is None:
        prio = 1 if matched else 7

    payload = {
        "source": a.source,
        "to": a.to,
        "status": a.status,
        "summary": a.text,
        "broadcast_id": bid,
        "ack_required": required,
    }
    if a.title:
        payload["task"] = a.title
    if required:
        payload["priority"] = prio
        payload["kind"] = "rule" if matched else "required"
    r = api("", "POST", payload)
    if not isinstance(r, dict) or r.get("_error"):
        print(json.dumps({"ok": False, "error": r}, ensure_ascii=False))
        return 1

    ticket_id, ticket_note = "", ""
    if required:
        ticket_id, ticket_note = _ticket_for(a, bid, required, prio, matched)

    d = load()
    d["broadcasts"][bid] = {
        "id": bid,
        "title": a.title or "",
        "text": a.text,
        "to": a.to,
        "team": team,
        "expected": members,
        "expected_sent": list(members),
        "event_id": r.get("id"),
        "sent_at": now(),
        "deadline_min": a.deadline,
        "required": required,
        "rule_change": bool(matched),
        "rule_matched": matched,
        "priority": prio,
        "ticket_id": ticket_id,
        "acks": {},
    }
    save(d)

    print(json.dumps({
        "ok": True, "broadcast_id": bid, "event_id": r.get("id"),
        "expected": len(members), "members": members,
        "required": required, "rule_change": bool(matched), "rule_matched": matched,
        "priority": prio if required else None, "ticket": ticket_id,
        "ticket_note": ticket_note,
    }, ensure_ascii=False))
    return 0


def cmd_ack(a):
    d = load()
    b = d["broadcasts"].get(a.id)
    if not b:
        print(json.dumps({"ok": False, "error": "unknown broadcast"}, ensure_ascii=False))
        return 1
    # 261217-51: 부스터 파생명(keyring_3_1)은 부모 계열(keyring_3) 이름으로 남긴다.
    who = _norm(a.agent) or a.agent
    # 261217-08b: 이해 한 줄을 적었는데 --action 을 빼먹으면 action="" 이 되어
    # '실제 확인'으로 세어지지 않았다(174 검사가 늘 0건). 적었으면 ack 로 올린다.
    _act = a.action or ("ack" if (a.understood or "").strip() else "")
    rec = {"at": now(), "understood": a.understood or "읽음", "action": _act}
    if who != a.agent:
        rec["as"] = a.agent
    b.setdefault("acks", {})[who] = rec
    save(d)
    print(json.dumps({"ok": True, "broadcast_id": a.id, "agent": who,
                      "as": a.agent if who != a.agent else None}, ensure_ascii=False))
    return 0


def cmd_status(a):
    d = load()
    ids = [a.id] if a.id else list(d["broadcasts"].keys())[-a.last:]
    out = []
    for bid in ids:
        b = d["broadcasts"].get(bid)
        if not b:
            continue
        got, missing, acks = _state(b)
        exp = _expected_now(b)
        try:
            sent = datetime.fromisoformat(b["sent_at"])
            mins = int((datetime.now(KST) - sent).total_seconds() // 60)
        except Exception:
            mins = -1
        out.append({
            "id": bid, "title": b.get("title", ""), "to": b.get("to"),
            "sent_at": b.get("sent_at"), "minutes_ago": mins,
            # 261217-51: 분모는 '지금 명부 기준 대상'이다. 박제 명부(20명)를 그대로
            # 보여 주면 퇴역 이름 때문에 숫자가 영원히 차지 않는 것처럼 보인다.
            "expected": len(exp),
            "expected_sent": len(_sent_names(b)),
            "dropped": [m for m in _sent_names(b) if m not in exp],
            "acked": len(got), "missing": missing,
            "required": bool(b.get("required")),
            "rule_change": bool(b.get("rule_change")),
            "ticket_id": b.get("ticket_id") or "",
            "understood": {k: v.get("understood") for k, v in acks.items()},
        })
    print(json.dumps({"ok": True, "broadcasts": out}, ensure_ascii=False, indent=1))
    return 0


def cmd_inbox(a):
    """내 앞으로 온 ack_required 공지 중 아직 확인 안 한 것."""
    evs = api("?for=%s&limit=200" % urllib.parse.quote(a.agent))
    if not isinstance(evs, list):
        print(json.dumps({"ok": False, "error": evs}, ensure_ascii=False))
        return 1
    who = _norm(a.agent) or a.agent
    d = load()
    mine = []
    for e in evs:
        bid = e.get("broadcast_id")
        if not bid:
            continue
        b = d["broadcasts"].get(bid)
        if not b:
            continue
        if who in (b.get("acks") or {}):
            continue
        mine.append({"broadcast_id": bid, "event_id": e.get("id"),
                     "title": b.get("title"), "text": b.get("text"),
                     "from": e.get("source"), "sent_at": b.get("sent_at")})
    print(json.dumps({"ok": True, "agent": who, "pending": mine}, ensure_ascii=False, indent=1))
    return 0


def _read_line(b):
    """'읽음'으로 남길 때 쓰는 기본 한 줄(이해가 아님)."""
    return "읽음 (%s)" % (b.get("title") or b.get("text", "")[:40])


def cmd_poll(a):
    """에이전트의 읽는 루프가 부른다: 내 앞 미확인 공지를 읽고 바로 확인을 남긴다.

    '읽었다'를 대신 지어내지 않는다 — 이 함수를 부른 프로세스가 실제로 읽은 것이다.

    261215-174 결정: 단계 판정에서 poll 은 '읽음'(1단계)으로만 센다. 부른 쪽이
    --understood 로 이해 한 줄을 실제로 적었을 때만 action 을 ack(2단계)로 남긴다.
    자동 poll 을 '이해'나 '조치'로 승격하지 않는다 — 그건 확인이 아니라 흉내다.

    261217-08 수리: 회차 시작에 공지를 poll 로 '읽음' 처리해 두면, 그 뒤 checkin.py 가
    안내하는 대로 --understood 를 붙여 다시 불러도 '이미 ack 있음'으로 건너뛰어 이해 한
    줄이 영영 안 남았다(174 가 하루 만에 깨진 실제 이유). 이제 이번 회차에 전문을 본 공지
    (이벤트 창에 있는 것)에 한해, poll 뿐이던 기록을 --understood 가 왔을 때만 2단계로
    올린다. 이해 문장이 없으면 절대 올리지 않는다.

    261217-51: 부스터 파생명(keyring_3_1 등)은 부모 계열 이름으로 남기고, 대상 판정도
    부모 계열로 한다(같은 사람이 두 번 세지지 않게).
    """
    evs = api("?for=%s&limit=200" % urllib.parse.quote(a.agent))
    if not isinstance(evs, list):
        print(json.dumps({"ok": False, "error": evs}, ensure_ascii=False))
        return 1
    who = _norm(a.agent) or a.agent
    d = load()
    done = []
    for e in evs:
        bid = e.get("broadcast_id")
        if not bid:
            continue
        b = d["broadcasts"].get(bid)
        if not b:
            continue
        prev = (b.get("acks") or {}).get(who)
        if prev is not None:
            if a.understood and prev.get("action") in ("", "poll"):
                prev.update({"at": now(), "understood": a.understood,
                             "action": "ack",
                             "upgraded_from": prev.get("action") or "poll"})
                done.append({"broadcast_id": bid, "title": b.get("title"),
                             "text": b.get("text"), "upgraded": True})
            continue
        rec = {
            "at": now(),
            "understood": a.understood or _read_line(b),
            # 261215-174: poll 만으로는 '읽음'(1단계)이다. 실제로 읽고 쓴 이해 한 줄을
            # 같이 넘겼을 때만 '이해 확인'(2단계)로 올린다. 지어낸 이해를 만들지 않는다.
            "action": "ack" if a.understood else "poll",
        }
        if who != a.agent:
            rec["as"] = a.agent
        b.setdefault("acks", {})[who] = rec
        done.append({"broadcast_id": bid, "title": b.get("title"),
                     "text": b.get("text")})
    # 오래된 공지는 최근 기록 창에서 밀려나 확인이 영원히 안 남았다.
    # 확인을 부른 사람은 대상 명단에 있는 미확인 공지를 함께 '읽은 것'으로 남긴다.
    # 261217-08: 이 공지들은 이번 회차에 전문을 보여 준 것이 아니므로 '읽음'(1단계)까지만
    # 남긴다. 한 줄짜리 이해 문장을 여러 공지에 복사해 확인 숫자를 부풀리지 않는다.
    for bid, b in (d.get("broadcasts") or {}).items():
        if who not in _expected_now(b):
            continue
        if who in (b.get("acks") or {}):
            continue
        if any(x.get("broadcast_id") == bid for x in done):
            continue
        rec = {
            "at": now(),
            "understood": _read_line(b),
            "action": "poll",
        }
        if who != a.agent:
            rec["as"] = a.agent
        b.setdefault("acks", {})[who] = rec
        done.append({"broadcast_id": bid, "title": b.get("title"),
                     "text": b.get("text")})
    if done:
        save(d)
        out = os.path.join(HOME, ".hermes", "inbox_broadcast_%s.json" % a.agent)
        try:
            with open(out, "w", encoding="utf-8") as f:
                json.dump(done, f, ensure_ascii=False, indent=1)
        except OSError:
            pass
    print(json.dumps({"ok": True, "agent": who, "acked": len(done),
                      "items": done}, ensure_ascii=False))
    return 0


def cmd_watch(a):
    """기한이 지난 미확인 공지를 알린다. 한 번 알린 뒤에도 일정 시간마다 다시 알린다.

    2026-12-15 키링2-1 수리: 예전에는 공지마다 '딱 한 번'만 알리고 alerted 에 영구히
    넣어서, 그 한 번을 놓치면 19명이 확인을 안 해도 영원히 조용했다(실측: 09:46 공지
    읽음 1/20, 이해 0, 조치 0, 오늘 알림 0건). 이제 ① 다시 알리는 간격을 두고
    ② 총괄팀 하나가 아니라 확인 안 한 사람에게 각각 보낸다.
    """
    dry = bool(getattr(a, "dry_run", False))
    d = load()
    raw = d.get("alerted")
    # 옛 형식(목록)은 '마지막 알림 시각 모름'으로 보고 dict 로 승격한다.
    if isinstance(raw, dict):
        alerted = dict(raw)
    else:
        alerted = {k: "" for k in (raw or [])}
    now_dt = datetime.now(KST)
    try:
        realert_min = int(os.environ.get("BROADCAST_REALERT_MIN", "180"))
    except ValueError:
        realert_min = 180
    fresh = []          # (bid, title, missing)
    for bid, b in d["broadcasts"].items():
        try:
            sent = datetime.fromisoformat(b["sent_at"])
        except Exception:
            continue
        mins = (now_dt - sent).total_seconds() / 60
        dl = b.get("deadline_min")
        if dl is None:
            dl = 30
        if mins < dl:
            continue
        got, missing, _ = _state(b)
        if not missing:
            continue
        last = alerted.get(bid) or ""
        if last:
            try:
                if (now_dt - datetime.fromisoformat(last)).total_seconds() / 60 < realert_min:
                    continue
            except Exception:
                pass
        fresh.append((bid, b.get("title") or b.get("text", "")[:40], missing))
        alerted[bid] = now_dt.isoformat(timespec="seconds")
    # 사람별로 묶어 '한 통'만 보낸다. 공지마다 따로 보내면 20명×11건=136통이 되어
    # 알림 소음이 된다(2026-12-15 실측). 한 사람에게 자기 미확인 목록을 한 번에 준다.
    per_person = {}
    for bid, title, missing in fresh:
        for who in missing:
            per_person.setdefault(who, []).append((bid, title))
    sent_n = 0
    for who, items in per_person.items():
        lines = ["[공지 확인 부탁] 아직 확인 안 한 공지가 %d건 있어요." % len(items)]
        for bid, title in items:
            lines.append("- %s (%s)" % (title, bid))
        lines.append("읽었으면 한 줄로 남겨 주세요: "
                     "python3 ~/.hermes/scripts/broadcast.py ack --id <ID> "
                     "--agent %s --action ack --understood \"무엇을 어떻게 하겠다(했다)\"" % who)
        if dry:
            continue
        r = api("", "POST", {"source": "broadcast_watch", "to": who,
                             "status": "doing", "summary": "\n".join(lines)})
        if isinstance(r, dict) and not r.get("_error"):
            sent_n += 1
    if fresh and not dry:
        api("", "POST", {"source": "broadcast_watch", "to": "총괄팀", "status": "doing",
                         "summary": "[공지 미확인] %d건 · 확인 안 한 사람 %d명에게 한 통씩 알렸어요."
                                    % (len(fresh), len(per_person))})
    if not dry:
        d["alerted"] = alerted
        save(d)
    print(json.dumps({"ok": True, "broadcasts": len(fresh), "sent": sent_n,
                      "realert_min": realert_min, "dry_run": dry,
                      "targets": sorted(per_person)}, ensure_ascii=False))
    return 0


def cmd_prune(a):
    """옛 공지의 확인 대상 명부를 지금 명부 기준으로 정리한다.

    - 보낼 때 박제한 명부는 expected_sent 에 남긴다(증거 보존, 손대지 않는다).
    - expected 는 지금 명부에 있는 이름만 남긴다 → 대시보드의 0/20 이 0/15 처럼
      실제로 찰 수 있는 숫자가 된다.
    - 같은 공지를 두 번 정리해도 결과가 같다(멱등).
    """
    d = load()
    rows = []
    for bid, b in (d.get("broadcasts") or {}).items():
        sent = _sent_names(b)
        if b.get("expected_sent") is None:
            b["expected_sent"] = list(b.get("expected") or [])
        exp = _expected_now(b)
        dropped = [m for m in sent if m not in exp]
        rows.append({"id": bid, "sent": len(sent), "now": len(exp), "dropped": dropped})
        if not getattr(a, "dry_run", False):
            if exp != (b.get("expected") or []):
                b["expected"] = exp
                b["pruned_at"] = now()
                b["pruned_dropped"] = dropped
    if not getattr(a, "dry_run", False):
        d["updated"] = now()
        save(d)
    print(json.dumps({"ok": True, "dry_run": bool(getattr(a, "dry_run", False)),
                      "broadcasts": len(rows), "rows": rows}, ensure_ascii=False))
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("send")
    s.add_argument("--to", required=True)
    s.add_argument("--text", required=True)
    s.add_argument("--title", default="")
    s.add_argument("--source", default="keyring_2")
    s.add_argument("--status", default="note")
    s.add_argument("--deadline", type=int, default=30, help="몇 분 뒤부터 미확인으로 볼지")
    s.add_argument("--required", action="store_true",
                   help="반영이 반드시 필요한 공지. 백로그 큐에 티켓으로도 넣는다")
    s.add_argument("--type", default="", choices=["", "note", "rule"],
                   help="note=단순 안내, rule=규칙·구조 변경(대기 pri=1 직행). 비우면 본문에서 감지")
    s.add_argument("--no-required", action="store_true", dest="no_required",
                   help="감지와 상관없이 단순 안내로만 보낸다(티켓을 만들지 않는다)")
    s.add_argument("--priority", type=int, default=None,
                   help="--required/규칙 변경일 때 티켓 우선순위(기본 1, 단순 안내면 7)")
    s.set_defaults(fn=cmd_send)

    s = sub.add_parser("ack")
    s.add_argument("--id", required=True)
    s.add_argument("--agent", required=True)
    s.add_argument("--understood", default="")
    s.add_argument("--action", default="")
    s.set_defaults(fn=cmd_ack)

    s = sub.add_parser("status")
    s.add_argument("--id", default="")
    s.add_argument("--last", type=int, default=5)
    s.set_defaults(fn=cmd_status)

    s = sub.add_parser("inbox")
    s.add_argument("--agent", required=True)
    s.set_defaults(fn=cmd_inbox)

    s = sub.add_parser("poll")
    s.add_argument("--agent", required=True)
    s.add_argument("--understood", default="")
    s.set_defaults(fn=cmd_poll)

    s = sub.add_parser("watch")
    s.add_argument("--dry-run", action="store_true",
                   help="실제로 보내지 않고 알림 대상만 보여준다")
    s.set_defaults(fn=cmd_watch)

    s = sub.add_parser("prune")
    s.add_argument("--dry-run", action="store_true",
                   help="저장하지 않고 정리 결과만 보여준다")
    s.set_defaults(fn=cmd_prune)

    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
