#!/usr/bin/env python3
"""ack_tracker.py — 총괄 알림 수신 확인 · 미수신 표시 · 다른 총괄 이관 (261218-10148)."""
import argparse
import datetime
import json
import os
import pathlib
import sys
import time

EV = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")
HERMES_HOME = pathlib.Path(os.environ.get("HERMES_HOME") or "/home/fred9303/.hermes")
STATE = HERMES_HOME / "state" / "ack_state.json"
STATE.parent.mkdir(parents=True, exist_ok=True)

COORD_SENDERS = {
    "muse", "muse_2", "pickle", "pickle_2", "pickle_3", "pickle_4",
    "keyring", "keyring_2", "coordinator", "총괄팀",
}
COORD_FALLBACKS = ["pickle_2", "pickle", "keyring_2", "muse_2"]
ACK_STAGES = ("가져감", "완료", "반납", "넘김", "수신확인", "받았음", "맡음")
DEFAULT_TIMEOUT_SEC = 180


def _now_kst():
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))


def _pick_other_coord(recipient, sender=""):
    rec = (recipient or "").strip().lower()
    snd = (sender or "").strip().lower()
    for c in COORD_FALLBACKS:
        if c != rec and c != snd:
            return c
    for c in COORD_FALLBACKS:
        if c != rec:
            return c
    return "pickle_2"


def evaluate_events(events, now=None, timeout_sec=DEFAULT_TIMEOUT_SEC):
    now = now or _now_kst()
    state = {}
    for e in events:
        src = str(e.get("source") or "").strip()
        to = str(e.get("to") or "").strip()
        stage = str(e.get("stage") or "").strip()
        status = str(e.get("status") or "").strip().lower()
        ts = str(e.get("ts") or "").strip()
        if (
            to
            and to not in ("all", "any", "총괄팀")
            and src in COORD_SENDERS
            and stage not in ACK_STAGES
            and status not in ("done", "acked", "unacked_escalated")
        ):
            state[to] = {
                "sent_at": ts,
                "from": src,
                "task": e.get("task"),
                "status": "sent",
                "thread_id": e.get("thread_id"),
                "event_id": e.get("id") or f"{src}:{to}:{ts}",
            }
        if src in state and (stage in ACK_STAGES or status in ("acked", "running", "done")):
            mapped = {
                "가져감": "started",
                "완료": "done",
                "반납": "returned",
                "넘김": "handed",
                "수신확인": "acked",
                "받았음": "acked",
                "맡음": "acked",
            }.get(stage, "acked")
            state[src].update(
                status=mapped,
                ack_at=ts,
                ack_note=(e.get("summary") or stage or "수신확인")[:120],
                ticket_id=e.get("ticket_id"),
            )
    unacked = []
    for w, v in state.items():
        try:
            sent = datetime.datetime.fromisoformat(v["sent_at"].replace("Z", "+00:00"))
            if sent.tzinfo is None:
                sent = sent.replace(tzinfo=datetime.timezone(datetime.timedelta(hours=9)))
        except Exception:
            continue
        if v["status"] == "sent" and (now - sent).total_seconds() > timeout_sec:
            v["status"] = "미수신"
            v["unacked_sec"] = int((now - sent).total_seconds())
            v["handoff_to"] = _pick_other_coord(w, v.get("from", ""))
            unacked.append((w, v))
    return state, unacked


def _post_handoff_event(recipient, v):
    try:
        script_dir = os.path.dirname(os.path.abspath(__file__))
        if script_dir not in sys.path:
            sys.path.insert(0, script_dir)
        from queue_board_notify import post_event
        target = v.get("handoff_to") or _pick_other_coord(recipient, v.get("from", ""))
        post_event({
            "source": v.get("from") or "ack_tracker",
            "to": target,
            "task": f"[미수신 이관] {str(v.get('task') or '')[:120]}",
            "status": "unacked_escalated",
            "stage": "넘김",
            "summary": (
                f"{recipient} 앞 총괄 알림이 {v.get('unacked_sec', 180)}초 넘게 미수신 상태라 "
                f"미수신으로 표시하고 다른 총괄({target})에게 넘깁니다."
            ),
        }, quiet=True)
        return target
    except Exception:
        return ""


def run(timeout_sec=DEFAULT_TIMEOUT_SEC, escalate=False, events_path=EV, state_path=STATE):
    now = _now_kst()
    events = []
    if pathlib.Path(events_path).exists():
        for line in pathlib.Path(events_path).read_text(encoding="utf-8", errors="ignore").splitlines()[-500:]:
            try:
                events.append(json.loads(line))
            except Exception:
                pass
    state, unacked = evaluate_events(events, now=now, timeout_sec=timeout_sec)
    redis_info = {"wait_total": 0, "acked_total": 0, "unacked_total": 0, "wait_by_worker": {}, "error": ""}
    try:
        import redis as _redis
        _r = _redis.Redis(db=0, decode_responses=True, socket_connect_timeout=1, socket_timeout=2)
        # 261218-10150: 만료 기준 초과 수신대기는 만료 보관함으로 옮겨 숫자에서 뺀다(삭제 아님)
        # 261230 AUTO-SCAN-REVIVE_D_ACKWAIT_SCAN-RC_FAI: 감시기(12h 초과 경보)와 경계 충돌 방지를 위해 기본 11h로 선제 정리(롤백: ACK_WAIT_EXPIRE_SEC=43200)
        _expire_sec = int(os.environ.get("ACK_WAIT_EXPIRE_SEC", str(11 * 3600)) or str(11 * 3600))
        _expired = 0
        for _wk, _ek in (("q:ack_wait", "q:ack_expired"), ("q:team:ack_wait", "q:team:ack_expired")):
            for _k, _v in (_r.hgetall(_wk) or {}).items():
                try:
                    if time.time() - float(_v) > _expire_sec or _k.split('|', 1)[0] in ('pickle', 'keyring', 'gemini', 'queing', 'fake1', '미정', '총괄팀', '실행팀', '지원팀', '조율팀', 'cue', 'keyring_1'):
                        _r.hset(_ek, _k, _v); _r.hdel(_wk, _k); _expired += 1
                except Exception:
                    pass
        redis_info["expired_moved"] = _expired
        _wait = _r.hgetall("q:team:ack_wait") or {}
        redis_info["wait_total"] = len(_wait)
        redis_info["acked_total"] = int(_r.hlen("q:team:acked") or 0)
        try:
            # 261219 AA008: 기계 자동 받았음(auto_ack) 통계
            redis_info["auto_ack_total"] = int(_r.hlen("q:team:auto_ack") or 0)
            _lat = [float(x) for x in (_r.lrange("q:team:auto_ack_lat_ms", 0, -1) or []) if x]
            if _lat:
                _lat.sort()
                redis_info["auto_ack_lat_n"] = len(_lat)
                redis_info["auto_ack_lat_median_ms"] = round(_lat[len(_lat) // 2], 3)
                redis_info["auto_ack_lat_max_ms"] = round(_lat[-1], 3)
        except Exception:
            pass
        _by = {}
        for _k in _wait:
            _w = str(_k).split("|", 1)[0]
            _by[_w] = _by.get(_w, 0) + 1
        redis_info["wait_by_worker"] = dict(sorted(_by.items(), key=lambda x: -x[1])[:15])
        if _wait:
            try:
                redis_info["oldest_wait_h"] = round((time.time() - min(float(x) for x in _wait.values())) / 3600.0, 1)
            except Exception:
                pass
        for w, v in state.items():
            v["wait"] = _by.get(w, 0)
            _tid = str(v.get("thread_id") or "")
            _ae, _asrc = None, ""
            try:
                if _tid:
                    _a = _r.hget("q:team:acked", f"{w}|{_tid}")
                    if _a is not None:
                        _ae, _asrc = float(_a), "q:team:acked"
                if _ae is None:
                    _raw = _r.hget("team:ack:last", w)
                    if _raw:
                        _d = json.loads(_raw)
                        _ae = datetime.datetime.fromisoformat(str(_d.get("at")).replace(" ", "T") + "+09:00").timestamp()
                        _asrc = "team:ack:last"
            except Exception:
                pass
            try:
                _sent_ep = datetime.datetime.fromisoformat(v["sent_at"].replace("Z", "+00:00")).timestamp()
            except Exception:
                _sent_ep = 0
            if _ae is not None and _ae >= _sent_ep and v["status"] in ("sent", "미수신"):
                v["status"] = "acked"
                v["ack_at"] = datetime.datetime.fromtimestamp(_ae, datetime.timezone(datetime.timedelta(hours=9))).isoformat(timespec="seconds")
                v["ack_src"] = _asrc
            elif v["status"] == "미수신":
                _ek = f"{w}|{v.get('event_id') or v.get('sent_at')}"
                _r.hset("q:team:unacked", _ek, json.dumps(
                    {"to": w, "from": v.get("from"), "sent_at": v.get("sent_at"), "handoff_to": v.get("handoff_to")},
                    ensure_ascii=False,
                ))
                if escalate and not _r.sismember("q:team:unacked_escalated", _ek):
                    _ht = _post_handoff_event(w, v)
                    if _ht:
                        _r.sadd("q:team:unacked_escalated", _ek)
                        v["escalated_to"] = _ht
                        v["status"] = "미수신(이관됨)"
        redis_info["unacked_total"] = int(_r.hlen("q:team:unacked") or 0)
    except Exception as _e:
        redis_info["error"] = str(_e)[:80]
    unacked_count = sum(1 for v in state.values() if str(v.get("status", "")).startswith("미수신"))
    out = {"updated_at": now.isoformat(), "unacked_count": unacked_count, "redis": redis_info, "workers": state}
    pathlib.Path(state_path).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    ap = argparse.ArgumentParser()
    ap.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SEC)
    ap.add_argument("--escalate", action="store_true")
    args = ap.parse_args()
    res = run(timeout_sec=args.timeout, escalate=args.escalate)
    print(json.dumps({"unacked_count": res["unacked_count"], "redis": res["redis"], "workers": res["workers"]}, ensure_ascii=False))
