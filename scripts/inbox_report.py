#!/usr/bin/env python3
"""inbox_report.py — 쪽지별로 '누가 읽었고 누가 안 읽었는지'를 보여준다.

  python3 ~/.hermes/scripts/inbox_report.py --id ev_xxxx        # 그 쪽지 하나 자세히
  python3 ~/.hermes/scripts/inbox_report.py --recent 8          # 최근 쪽지 n건 요약
  python3 ~/.hermes/scripts/inbox_report.py --unread-summary    # 사람별 안 읽은 건수
  python3 ~/.hermes/scripts/inbox_report.py --mine keyring_2    # 내가 보낸 것 중 아무도 안 읽은 것

왜 필요한가 (티켓 261215-04):
  쪽지는 inbox_mod 가 에이전트별 파일로 배달하고, 읽으면 <이름>.read.json 에 시각이 남는다.
  그런데 '누가 아직 안 읽었나'를 볼 자리가 없어서, 말만 쌓이고 답이 없는 상태를 아무도
  알아채지 못했다. 이 스크립트가 그 자리다.

읽는 곳:
  이벤트 원장  /mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl (끝 1MB)
  받은편지함   ~/.hermes/inbox/<이름>.jsonl      (배달 여부)
  읽음 기록    ~/.hermes/inbox/<이름>.read.json  ({event id: 읽은 시각})
  명부         bridge_modules/team_roster.py     (팀 주소 → 구성원)
"""
import argparse
import json
import os
import sys

HOME = os.path.expanduser("~")
EVENTS = "/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl"
INBOX_DIR = os.path.join(HOME, ".hermes", "inbox")
sys.path.insert(0, HOME)
try:
    from bridge_modules import inbox_mod, team_roster
except Exception:  # 명부가 없어도 개인 주소는 볼 수 있게
    inbox_mod = None
    team_roster = None


def _events(tail_bytes=1024 * 1024):
    try:
        with open(EVENTS, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - tail_bytes))
            text = f.read().decode("utf-8", "replace")
    except OSError:
        return []
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            ev = json.loads(line)
        except Exception:
            continue
        if isinstance(ev, dict):
            out.append(ev)
    return out


def _targets(ev):
    if inbox_mod is not None:
        return [t for t in inbox_mod.targets_of(ev) if t]
    to = str(ev.get("to") or "").strip()
    if not to:
        return []
    if team_roster is not None:
        _, mem = team_roster.expand(to)
        return [team_roster.norm(m) for m in mem] or [to]
    return [to]


def _readers(eid):
    if inbox_mod is not None:
        return inbox_mod.readers(eid)
    return {"targets": [], "read": {}, "unread": [], "undelivered": [],
            "replies": [], "found": False}


def show_one(eid):
    r = _readers(eid)
    if not r.get("found"):
        print("그 id 의 쪽지를 찾지 못했습니다: %s" % eid)
        return 2
    ev = next((e for e in _events() if str(e.get("id") or "") == eid), {})
    print("쪽지 %s  %s  %s → %s" % (
        eid, str(ev.get("ts") or "")[5:16], ev.get("source", ""), ev.get("to", "")))
    print("  요약: %s" % str(ev.get("summary") or "")[:160])
    print("  받는 사람 %d명 · 읽음 %d · 안 읽음 %d%s" % (
        len(r["targets"]), len(r["read"]), len(r["unread"]),
        (" · 배달 안 됨 %d" % len(r["undelivered"])) if r["undelivered"] else ""))
    if r["read"]:
        print("  읽음: " + ", ".join("%s(%s)" % (a, str(t)[11:16]) for a, t in r["read"].items()))
    if r["unread"]:
        print("  안 읽음(%d): %s" % (len(r["unread"]), ", ".join(r["unread"])))
    if r["undelivered"]:
        print("  배달 안 됨(%d): %s" % (len(r["undelivered"]), ", ".join(r["undelivered"])))
    if r["replies"]:
        print("  답장 %d건:" % len(r["replies"]))
        for x in r["replies"]:
            print("    └ %s %s: %s" % (x.get("id"), x.get("source", ""),
                                       str(x.get("summary") or "")[:100]))
    else:
        print("  답장 0건 — 아직 아무도 답하지 않았습니다")
    return 0


def show_recent(n):
    evs = _events()
    shown = []
    seen = set()
    for ev in reversed(evs):
        tid = str(ev.get("thread_id") or ev.get("id") or "")
        if tid in seen:
            continue
        seen.add(tid)
        shown.append(ev)
        if len(shown) >= n:
            break
    for ev in reversed(shown):
        eid = ev.get("id", "")
        r = _readers(eid)
        print("%s %s → %-12s 읽음 %d/%d 답장 %d | %s" % (
            eid, str(ev.get("ts") or "")[5:16], str(ev.get("to") or "")[:12],
            len(r["read"]), len(r["targets"]), len(r["replies"]),
            str(ev.get("summary") or "")[:60]))
    return 0


def unread_summary():
    if inbox_mod is None:
        print("inbox_mod 를 읽지 못했습니다")
        return 1
    per = inbox_mod.unread_summary()
    if not per:
        print("안 읽은 쪽지 없음")
        return 0
    print("안 읽은 쪽지: " + ", ".join(
        "%s %d건" % (a, c) for a, c in sorted(per.items(), key=lambda x: -x[1])))
    return 0


def mine(agent, limit=5):
    """내가 보낸 쪽지 중 아무도 안 읽은 것. 말만 쌓이고 답이 없는 상태를 드러낸다."""
    me = team_roster.norm(agent) if team_roster is not None else agent
    rows = []
    for ev in reversed(_events()):
        if team_roster is not None and team_roster.norm(ev.get("source")) != me:
            continue
        if str(ev.get("reply_to") or "").strip():
            continue  # 답장은 따로 센다
        eid = str(ev.get("id") or "")
        if not eid:
            continue
        r = _readers(eid)
        if not r["targets"] or r["read"]:
            continue
        rows.append((ev, r))
        if len(rows) >= limit:
            break
    if not rows:
        print("없음 — 내가 보낸 쪽지는 모두 누군가 읽었습니다")
        return 0
    for ev, r in rows:
        print("%s %s → %s | 안 읽음 %d명: %s | %s" % (
            ev.get("id"), str(ev.get("ts") or "")[5:16], ev.get("to", ""),
            len(r["unread"]) + len(r["undelivered"]),
            ", ".join((r["unread"] + r["undelivered"])[:5]),
            str(ev.get("summary") or "")[:50]))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", default="")
    ap.add_argument("--recent", type=int, default=0)
    ap.add_argument("--unread-summary", action="store_true")
    ap.add_argument("--mine", default="")
    ap.add_argument("--limit", type=int, default=5)
    a = ap.parse_args()
    if a.id:
        return show_one(a.id)
    if a.recent:
        return show_recent(a.recent)
    if a.unread_summary:
        return unread_summary()
    if a.mine:
        return mine(a.mine, a.limit)
    ap.print_help()
    return 1


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
