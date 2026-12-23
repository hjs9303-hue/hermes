#!/usr/bin/env python3
"""note_ack.py — 인수인계 쪽지 확인 기록 + 24시간 미확인 재알림 (261215-16).

무엇을 하나
  * 인수인계 쪽지(제목·본문에 [인수인계] 표시가 있거나 종류가 '일'인 쪽지)에
    확인자·시각을 쪽지 번호 기준으로 파일에 남긴다. 새로고침해도 남는다.
  * 24시간 안에 확인이 없으면 보낸 사람이 아니라 받는 사람 팀으로 한 번만
    다시 알린다. 같은 쪽지는 두 번 알리지 않는다.
  * 확인·재알림은 티켓을 만들지 않는다. 쪽지 안에서 끝난다.

사용
  note_ack.py ack <쪽지번호> <확인자> [--to 받는사람] [--from 보낸사람]
  note_ack.py list
  note_ack.py check [--apply] [--hours 24]   # 기본 미리보기, 점검 묶음이 --apply 로 부른다
  note_ack.py stats [--days 7]               # 하루 인수인계 수 대비 24시간 내 확인 비율

기록: /mnt/nas_10tb/hermes/04_에이전트_협업/쪽지_확인.json
새 타이머 없음 — hq_check_all 점검 묶음(5분)이 check --apply 를 부른다.
"""
import argparse
import fcntl
import hashlib
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
EVENTS = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")
STATE = Path(os.environ.get(
    "NOTE_ACK_STATE",
    "/mnt/nas_10tb/hermes/04_에이전트_협업/쪽지_확인.json"))

TEAMS = {
    "총괄팀": {"pickle", "pickle_4", "muse", "muse_2", "coord_team", "조율팀"},
    "실행팀": {"keyring", "keyring_2", "keyring_3", "keyring_4", "keyring_5",
              "pickle_3", "pickle_2", "dev_team", "task_team"},
    "지원팀": {"hermes", "hermes_2", "queing", "queing_2", "queing", "support_team"},
}
KR = {"pickle": "피클1", "pickle_4": "피클2", "muse": "뮤즈1", "muse_2": "뮤즈2",
      "keyring": "키링1", "keyring_2": "키링2", "keyring_3": "키링3",
      "keyring_4": "키링4", "keyring_5": "키링5", "pickle_3": "피클3",
      "pickle_2": "피클4", "hermes": "헤르메스", "hermes_2": "헤르메스2",
      "queing": "큐잉1", "queing_2": "큐잉2", "jiwoo": "지우님"}
# 티켓 수명주기·시스템 알림은 인수인계 쪽지가 아니다
NOISE_SOURCE = {"queue_board", "queue_watcher", "coord_duty", "coordinator_watch",
                "bridge-rescue", "svc_alert", "queue_renotify", "note_ack",
                "supervisor", "watchdog", "nightly_qa"}
NOISE_STATUS = {"queued", "claiming", "assigned", "done", "completed"}


def now():
    return datetime.now(KST)


def parse_ts(v):
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=KST)
    except Exception:
        return None


def load_state():
    try:
        d = json.loads(STATE.read_text(encoding="utf-8"))
        if isinstance(d, dict):
            d.setdefault("acks", {})
            d.setdefault("renotified", {})
            return d
    except Exception:
        pass
    return {"acks": {}, "renotified": {}}


def save_state(d):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, STATE)


def _sync_ack_redis(note_id, by, row):
    """쪽지 수신 확인을 Redis(note:acked, q:team:ack_wait -> q:team:acked)에 동기화한다."""
    try:
        import time as _time
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import redis_lock_cache as _rlc
        if not _rlc.ping():
            return False
        _rlc._resp_cmd("HSET", "note:acked", note_id, json.dumps(row, ensure_ascii=False))
        k = f"{by}|{note_id}"
        _rlc._resp_cmd("HDEL", "q:team:ack_wait", k)
        _rlc._resp_cmd("HSET", "q:team:acked", k, str(_time.time()))
        return True
    except Exception:
        return False


def record_ack(note_id, by, to="", frm=""):
    """첫 확인만 남긴다(같은 쪽지 두 번 눌러도 처음 기록 유지). Redis 잠금·상태 동기화 포함."""
    note_id = str(note_id or "").strip()[:120]
    by = str(by or "").strip()[:60]
    if not note_id or not by:
        return {"ok": False, "error": "쪽지 번호와 확인자가 필요합니다"}
    _redis_locked = False
    _lock_owner = f"{by}:{os.getpid()}"
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import redis_lock_cache as _rlc
        if _rlc.ping():
            _redis_locked = _rlc.acquire_lock(f"note_ack:{note_id}", _lock_owner, ttl=10)
    except Exception:
        pass
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        lock_path = STATE.with_suffix(".lock")
        with open(lock_path, "a+", encoding="utf-8") as lf:
            fcntl.flock(lf, fcntl.LOCK_EX)
            d = load_state()
            if note_id in d["acks"]:
                _sync_ack_redis(note_id, by, d["acks"][note_id])
                return {"ok": True, "already": True, "ack": d["acks"][note_id]}
            row = {"by": by, "at": now().isoformat(timespec="seconds"),
                   "to": str(to or "")[:60], "from": str(frm or "")[:60]}
            d["acks"][note_id] = row
            save_state(d)
            _sync_ack_redis(note_id, by, row)
            return {"ok": True, "already": False, "ack": row}
    finally:
        if _redis_locked:
            try:
                import redis_lock_cache as _rlc
                _rlc.release_lock(f"note_ack:{note_id}", _lock_owner)
            except Exception:
                pass


def note_id_of(e):
    mid = str(e.get("id") or "").strip()
    if mid:
        return mid
    key = "%s|%s|%s|%s" % (e.get("source"), e.get("ts"),
                           e.get("task"), e.get("summary"))
    return "ev_" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:10]


def is_handover(e):
    if str(e.get("source") or "").lower() in NOISE_SOURCE:
        return False
    if str(e.get("status") or "").lower() in NOISE_STATUS:
        return False
    task = str(e.get("task") or "")
    summ = str(e.get("summary") or "")
    if "미확인 재알림" in task or "미확인 재알림" in summ:
        return False
    kind = str(e.get("kind") or e.get("note_kind") or "").strip()
    if kind in ("일", "work", "handover", "인수인계"):
        return True
    if kind in ("참고", "질문", "note", "question"):
        return False
    return "[인수인계]" in task or "[인수인계]" in summ \
        or task.strip().startswith("인수인계:") or summ.strip().startswith("인수인계:")


def recipients(e):
    to = e.get("to")
    if isinstance(to, list):
        return [str(x).strip() for x in to if str(x).strip()]
    return [str(to).strip()] if str(to or "").strip() else []


def team_of(person):
    for team, members in TEAMS.items():
        if person in members or person == team:
            return team
    return ""


def handover_notes():
    out = []
    try:
        lines = EVENTS.read_text(encoding="utf-8", errors="ignore").splitlines()
    except Exception:
        return out
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            e = json.loads(line)
        except Exception:
            continue
        if not isinstance(e, dict) or not is_handover(e):
            continue
        rec = [r for r in recipients(e) if r not in ("all", "any", "전체", "팀 전체")]
        if not rec:
            continue
        ts = parse_ts(e.get("ts"))
        if not ts:
            continue
        out.append({"id": note_id_of(e), "ts": ts, "from": str(e.get("source") or ""),
                    "to": rec, "task": str(e.get("task") or "")[:120],
                    "summary": str(e.get("summary") or "")[:200]})
    return out


def send_team(team, summary):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import realtime_ops
    return realtime_ops.send(team, summary, level="next",
                             source="queue_renotify",
                             task="[인수인계] 미확인 재알림")


def cmd_check(apply=False, hours=24):
    d = load_state()
    cutoff = now() - timedelta(hours=hours)
    due = []
    for n in handover_notes():
        if n["ts"] > cutoff:
            continue
        if n["id"] in d["acks"] or n["id"] in d["renotified"]:
            continue
        due.append(n)
    sent = []
    if apply and due:
        lock_path = STATE.with_suffix(".lock")
        STATE.parent.mkdir(parents=True, exist_ok=True)
        with open(lock_path, "a+", encoding="utf-8") as lf:
            fcntl.flock(lf, fcntl.LOCK_EX)
            d = load_state()  # 잠금 뒤 다시 읽어 중복 발송을 막는다
            for n in due[:5]:  # 한 번에 최대 5건, 알림 폭탄 방지
                if n["id"] in d["acks"] or n["id"] in d["renotified"]:
                    continue
                team = team_of(n["to"][0]) or "총괄팀"
                who = "·".join(KR.get(r, r) for r in n["to"])
                frm = KR.get(n["from"], n["from"])
                title = (n["task"] or n["summary"] or "인수인계 쪽지")[:60]
                summary = ("%s 앞으로 온 인수인계 쪽지가 하루가 지나도 확인 표시가 없어 "
                           "%s에 한 번만 다시 알립니다. 보낸 사람: %s. 쪽지: %s. "
                           "받으신 분은 협업 화면 쪽지에서 확인 버튼을 눌러 주세요."
                           % (who, team, frm, title))
                try:
                    r = send_team(team, summary)
                    ok = bool(r.get("ok", True)) if isinstance(r, dict) else True
                except Exception as exc:
                    ok = False
                    r = {"error": str(exc)[:120]}
                if ok:
                    d["renotified"][n["id"]] = {
                        "at": now().isoformat(timespec="seconds"),
                        "to_team": team, "to": n["to"]}
                    sent.append({"id": n["id"], "to_team": team, "to": n["to"]})
            save_state(d)
    return {"ok": True, "due": len(due), "sent": sent,
            "due_ids": [n["id"] for n in due]}


def cmd_stats(days=7):
    d = load_state()
    since = now() - timedelta(days=days)
    notes = [n for n in handover_notes() if n["ts"] >= since]
    acked24 = 0
    for n in notes:
        a = d["acks"].get(n["id"])
        if a:
            at = parse_ts(a.get("at"))
            if at and at - n["ts"] <= timedelta(hours=24):
                acked24 += 1
    total = len(notes)
    return {"ok": True, "days": days, "handover": total,
            "acked_within_24h": acked24,
            "ratio_pct": round(acked24 * 100 / total) if total else None,
            "target_pct": 80}


def main():
    ap = argparse.ArgumentParser(description="인수인계 쪽지 확인·재알림")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("ack")
    a.add_argument("note_id")
    a.add_argument("by")
    a.add_argument("--to", default="")
    a.add_argument("--from", dest="frm", default="")
    sub.add_parser("list")
    c = sub.add_parser("check")
    c.add_argument("--apply", action="store_true")
    # 261220-1091: 음수·0 기간값은 성공으로 통과시키지 않는다
    def _pos_float(v):
        f = float(v)
        if f <= 0:
            raise argparse.ArgumentTypeError("양수여야 합니다")
        return f
    def _pos_int(v):
        n = int(v)
        if n < 1:
            raise argparse.ArgumentTypeError("1 이상이어야 합니다")
        return n
    c.add_argument("--hours", type=_pos_float, default=24)
    s = sub.add_parser("stats")
    s.add_argument("--days", type=_pos_int, default=7)
    args = ap.parse_args()
    if args.cmd == "ack":
        out = record_ack(args.note_id, args.by, args.to, args.frm)
    elif args.cmd == "list":
        out = {"ok": True, **load_state()}
    elif args.cmd == "check":
        out = cmd_check(apply=args.apply, hours=args.hours)
    else:
        out = cmd_stats(days=args.days)
    print(json.dumps(out, ensure_ascii=False))
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    raise SystemExit(main())
