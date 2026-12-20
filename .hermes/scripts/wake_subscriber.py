#!/usr/bin/env python3
"""Redis 깨우기 채널 -> 담당자 즉시 기동. 쿨다운으로 폭주 방지."""
import json, os, subprocess, sys, time
import redis

# 261217-59 (지우님 승인 #36357): 피클1(pickle)은 '지우님 결재/진짜 비상' 전용.
# 내부 교통정리 이벤트는 피클1을 깨우지 않고 총괄팀(muse)에게 넘긴다. 피클1 쿨다운 30분.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from pickle1_wake_gate import is_pickle1, decide_wake
except Exception:
    is_pickle1 = lambda n: str(n or "").strip().lower() in ("pickle", "pickle_1")
    decide_wake = lambda rec, name="pickle": {"allow": True, "reason": "gate 없음", "route": None}
# 261220-1051: 인자가 있으면 상시 대기에 들어가지 않는다(도움말 확인하다 중복 기동 방지)
if __name__ == "__main__" and len(sys.argv) > 1:
    if sys.argv[1] in ("-h", "--help"):
        print("사용법: wake_subscriber.py  (인자 없이 상시 실행)")
        raise SystemExit(0)
    print("사용법: wake_subscriber.py  (인자 없이 상시 실행)", file=sys.stderr)
    raise SystemExit(2)
r = redis.Redis(db=0, decode_responses=True, socket_connect_timeout=3, socket_timeout=None)
COOLDOWN = 300
PICKLE1_COOLDOWN = 1800  # 261217-59: 피클1 협업 감시 30분 주기
SKIP_WHO = {"nvidia_team", "openrouter_team", "any", "all", "전체", "모두",
            "총괄팀", "실행팀", "지원팀", "미정", "unknown"}
last = {}

def route(who, payload):
    """채널 대상 + payload -> (깨울 대상 또는 None, 이유). 피클1 게이트 포함(261217-59)."""
    if who in SKIP_WHO:
        return None, "skip:" + str(who)
    if is_pickle1(who):
        d = decide_wake(payload or {}, who)
        if not d.get("allow"):
            if d.get("route") == "muse":
                return "muse", "gate->muse:" + str(d.get("reason") or "")
            return None, "gate:" + str(d.get("reason") or "")
    return who, "ok"


def main():
    ps = r.pubsub()
    ps.psubscribe("q:team:wake:*")
    print("wake subscriber start", flush=True)
    for msg in ps.listen():
        if msg.get("type") != "pmessage":
            continue
        channel = msg.get("channel") or ""
        who = channel.rsplit(":", 1)[-1]
        if who in SKIP_WHO:
            continue
        try:
            payload = json.loads(msg.get("data") or "{}")
        except Exception:
            payload = {}
        # 261219 AA008: 기계 자동 받았음 — 받는 순간(사람 판단 전) 바로 기록
        _eid = str((payload or {}).get("id") or "")
        if _eid:
            try:
                _now = time.time()
                _k = "%s|%s" % (who, _eid)
                r.hset("q:team:auto_ack", _k, _now)
                try:
                    r.expire("q:team:auto_ack", 3 * 24 * 3600)
                except Exception:
                    pass
                _w = r.hget("q:team:ack_wait", _k)
                if _w:
                    _lat = max(0.0, (_now - float(_w)) * 1000.0)
                    r.rpush("q:team:auto_ack_lat_ms", "%.3f" % _lat)
                    r.ltrim("q:team:auto_ack_lat_ms", -500, -1)
            except Exception as _e:
                print("auto_ack error", _e, flush=True)
        if who.startswith("__test"):
            print("auto_ack test", who, _eid, flush=True)
            continue
        who, _why = route(who, payload)
        if not who:
            print("skip:", _why, flush=True)
            continue
        if _why.startswith("gate->muse"):
            print("pickle1 gate -> 총괄팀(muse)에게 넘김:", _why, flush=True)
        now = time.time()
        cd = PICKLE1_COOLDOWN if is_pickle1(who) else COOLDOWN
        if now - last.get(who, 0) < cd:
            print("cooldown skip", who, flush=True)
            continue
        # 이미 티켓 들고 있으면 깨우지 않음
        try:
            held = r.scard("q:inprogress:%s" % who)
        except Exception:
            held = 0
        # 261220: 부하 게이트 차단 중에는 깨우지 않는다(쿨다운 소모 안 함)
        try:
            import load_gate as _lg
            _g = _lg.check(persist=False)
            if not _g.get("allowed", True):
                print("load_gate skip", who, _g.get("reason"), flush=True)
                continue
        except Exception:
            pass
        last[who] = now
        print("wake", who, "held", held, flush=True)
        try:
            subprocess.Popen(
                ["/usr/bin/flock", "-n", "-E", "0", "/tmp/agent-wake-%s.lock" % who,
                 "/usr/bin/python3", "/home/fred9303/.hermes/scripts/agent_wake_run.py", who],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            r.hset("q:team:woken", who, now)
        except Exception as e:
            print("wake error", who, e, flush=True)

if __name__ == "__main__":
    main()
