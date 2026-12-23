#!/usr/bin/env python3
"""팀 현황판 (261212-317) — 팀 단위로 일하고·확인하고·넘기기 위한 읽기 전용 판정기.

팀 기준표: /mnt/nas_10tb/hermes/04_에이전트_협업/공유/팀구조.json
입력: http://127.0.0.1:8082/api/backlog (없으면 hot_cache/backlog_snapshot.json)
하는 일:
  - 팀별 작업 중 인원/팀원 수, 대기 티켓 수, 마지막 활동, 팀 상태(일하는 중/멈춤) 계산
  - 팀 전원이 SILENT_STOP_MINUTES 넘게 조용할 때만 /events warn 1건(같은 상태면 반복 안 함)
  - 티켓을 집거나 옮기거나 파일을 고치지 않는다.

쓰는 법:
  python3 ~/.hermes/scripts/team_board.py            # 사람이 보는 표
  python3 ~/.hermes/scripts/team_board.py --json     # 기계용 JSON
  python3 ~/.hermes/scripts/team_board.py --tick     # 타이머용(상태 저장 + 바뀔 때만 알림)
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

SHARE = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
STRUCT = SHARE / "팀구조.json"
QUEUE = SHARE / "백로그_큐" / "대기"
BACKLOG = "http://127.0.0.1:8082/api/backlog"
SNAPSHOT = Path("/home/fred9303/.hermes/services/runtime/dashboard/hot_cache/backlog_snapshot.json")
STATE = Path(os.path.expanduser("~/.hermes/state/team_board.json"))
EVENTS = "http://127.0.0.1:8090/events"

# 롤백 스위치: LEGACY_PATH_047=0 이면 퇴역 이름(gemini_2) 포함 기존 목록 유지
_COORD_AI_047 = "gemini_2" if os.environ.get("LEGACY_PATH_047", "1") == "0" else "gemini_agent"
DEFAULT_STRUCT = {
    "teams": {
        "총괄": {"members": ["pickle", "pickle_4", "muse", "muse_2", _COORD_AI_047]},
        "실행": {"members": ["keyring", "keyring_2", "keyring_3", "keyring_4", "keyring_5",
                           "pickle_3", "pickle_2"]},
        "지원": {"members": ["hermes", "hermes_2", "queing", "queing_2"]},
    },
    "duty_chain": ["pickle", "pickle_4", "muse", "muse_2"],
    "busy_thresholds": {"wait_tickets": 5, "working_people": 1},
    "silent_stop_minutes": 60,
}
# 2026-12-14 11:05 지우님 지시: 총괄4 · 실행7 · 지원4 · 휴면5 (옛 개발팀+기동팀 → 실행팀)
PENDING = set()  # 이제 20명 모두 합류 완료


def now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S+09:00")


def token():
    """이벤트 토큰은 환경변수나 다른 스크립트에서만 읽는다(값을 여기 적지 않음)."""
    tok = os.environ.get("HERMES_EVENT_TOKEN") or ""
    if tok:
        return tok
    try:
        src = Path(os.path.expanduser("~/.hermes/scripts/queue_board.py")).read_text(encoding="utf-8")
        m = re.search(r'^TOKEN\s*=\s*["\']([^"\']+)', src, re.M)
        return m.group(1) if m else ""
    except Exception:
        return ""


def load_struct():
    try:
        return json.loads(STRUCT.read_text(encoding="utf-8"))
    except Exception:
        return DEFAULT_STRUCT


def fetch_backlog():
    try:
        with urllib.request.urlopen(BACKLOG, timeout=12) as r:
            return json.load(r)
    except Exception:
        pass
    try:
        return json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    except Exception:
        return {}


def parse_ts(ts):
    try:
        return time.mktime(time.strptime(str(ts)[:19], "%Y-%m-%dT%H:%M:%S"))
    except Exception:
        return 0


# 2026-12-14: 편제표의 id 와 티켓 owner 표기가 다른 경우를 잇는다.
#   cue = collab.js 의 '큐잉'(지원팀). 편제표는 queing 으로 적혀 있다.
OWNER_ALIAS = {"queing": "queing"}


def wait_counts(member_team=None):
    """대기 티켓을 팀 기준으로 센다.

    2026-12-14 수리: 티켓 frontmatter 에는 '팀' 칸이 없다(대기 26건 전부 없음).
    실제로 있는 것은 owner 칸이므로, owner 를 편제표(member_team)로 팀에 붙인다.
    '팀' 칸이 있으면 그쪽을 먼저 믿고, 없으면 owner 로 판정한다. 둘 다 없으면 untagged.
    """
    out = {}
    member_team = member_team or {}
    try:
        files = sorted(QUEUE.glob("*.md"))
    except Exception:
        return out
    for p in files:
        if ".bak" in p.name:
            continue
        try:
            head = p.read_text(encoding="utf-8", errors="replace")[:1500]
        except Exception:
            continue
        m = re.match(r"^---\n(.*?)\n---\n", head, re.S)
        team = ""
        owner = ""
        if m:
            for line in m.group(1).splitlines():
                if ":" not in line:
                    continue
                k, v = line.split(":", 1)
                k = k.strip()
                v = v.split("#")[0].strip().strip('"').strip("'")
                if k == "팀" and v:
                    team = v
                elif k == "owner" and v:
                    owner = v
        if not team:
            o = (owner or "").lower()
            o = OWNER_ALIAS.get(o, o)
            if not o or o in ("any", "none", "null"):
                # owner 칸이 없거나 '누구나 잡기' → 담당자 미배정
                team = "미배정"
            else:
                team = member_team.get(o, "") or "untagged"
        out[team] = out.get(team, 0) + 1
    return out


def build():
    st = load_struct()
    data = fetch_backlog()
    agents = {str(a.get("who") or "").lower(): a for a in (data.get("agents") or []) if a.get("who")}
    _mt = {}
    for _tk, _tv in ((st.get("teams") or {}).items()):
        for _m in (_tv.get("members") or []):
            _mt[str(_m).lower()] = _tk
    waits = wait_counts(_mt)
    silent_min = int(st.get("silent_stop_minutes") or 60)
    now = time.time()
    teams = {}
    for team, info in (st.get("teams") or {}).items():
        members = [m for m in (info.get("members") or [])]
        present = [m for m in members if m.lower() in agents]
        working, last, states = [], 0, []
        for m in present:
            a = agents[m.lower()]
            is_working = bool(a.get("working") or a.get("busy") or a.get("active"))
            ts = parse_ts(a.get("last_activity") or a.get("ev_last") or "")
            last = max(last, ts)
            states.append({"who": m, "name": a.get("name") or m, "working": is_working,
                           "last_activity": a.get("last_activity") or "",
                           "what": a.get("working_what") or a.get("ev_task") or ""})
            if is_working:
                working.append(m)
        quiet_min = round((now - last) / 60) if last else None
        if not present:
            status = "없음"
        elif working:
            status = "일하는 중"
        elif quiet_min is not None and quiet_min >= silent_min:
            status = "멈춤"
        else:
            status = "쉬는 중"
        teams[team] = {
            "role": info.get("role") or "",
            "members": members,
            "present": present,
            "pending": [m for m in members if m.lower() not in agents],
            "working_count": len(working),
            "working": working,
            "member_count": len(present),
            "wait_tickets": waits.get(team, 0),
            "last_activity_min": quiet_min,
            "status": status,
            "agents": states,
        }
    busy_th = st.get("busy_thresholds") or {}
    busy = [t for t, v in teams.items()
            if t != "휴면" and v["present"]
            and (v["wait_tickets"] >= int(busy_th.get("wait_tickets") or 5)
                 or v["working_count"] <= int(busy_th.get("working_people") or 1))]
    return {
        "ts": now_iso(),
        "teams": teams,
        "untagged_wait": waits.get("untagged", 0),
        "unassigned_wait": waits.get("미배정", 0),
        "busy_teams": busy,
        "duty_chain": st.get("duty_chain") or [],
        "counts": data.get("counts") or {},
    }


def render(res):
    lines = [f"# 팀 현황 {res['ts']}", ""]
    for team, v in res["teams"].items():
        pend = f" (합류 전 {','.join(v['pending'])})" if v["pending"] else ""
        lines.append(f"- {team}: {v['status']} · 작업중 {v['working_count']}/{v['member_count']}명"
                     f" · 대기 {v['wait_tickets']}건 · 마지막 활동 "
                     f"{v['last_activity_min'] if v['last_activity_min'] is not None else '-'}분 전{pend}")
        if v["working"]:
            lines.append(f"    일하는 중: {', '.join(v['working'])}")
    if res["busy_teams"]:
        lines.append(f"- 바쁜 팀(실행팀 지원 후보): {', '.join(res['busy_teams'])}")
    if res["untagged_wait"]:
        lines.append(f"- 팀 태그 없는 대기 티켓: {res['untagged_wait']}건")
    unassigned = (res.get("unassigned_wait") or 0)
    if unassigned:
        lines.append(f"- 아직 담당자 미배정(누구나 잡기) 대기: {unassigned}건")
    return "\n".join(lines)


def send_event(status, summary):
    tok = token()
    body = {"source": "team_board", "to": "pickle",
            "task": "팀 단위 확인 (261212-317)", "status": status, "summary": summary}
    req = urllib.request.Request(EVENTS, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json",
                                          "Authorization": "Bearer " + tok})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status
    except Exception as exc:
        print("[warn] 이벤트 실패:", exc)
        return None


def tick():
    res = build()
    prev = {}
    try:
        prev = json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        pass
    old = (prev.get("stopped") or [])
    stopped = sorted(t for t, v in res["teams"].items() if v["status"] == "멈춤")
    new = [t for t in stopped if t not in old]
    if new:
        send_event("warn", f"팀 전원 멈춤: {', '.join(new)} — 팀원 중 아무도 일하지 않아요. 총괄팀 당번이 확인해 주세요.")
    res["stopped"] = stopped
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception as exc:
        print("[warn] 상태 저장 실패:", exc)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--tick", action="store_true")
    a = ap.parse_args()
    res = tick() if a.tick else build()
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        print(render(res))
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
