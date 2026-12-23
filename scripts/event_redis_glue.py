#!/usr/bin/env python3
"""팀 알림(events.jsonl) -> Redis 스트림+깨우기 채널. 보조도구 이어붙이기 1고리."""
import json, os, sys, time
# 261220-1051: 인자가 있으면 상시 대기에 들어가지 않는다(도움말 확인하다 중복 기동 방지)
if __name__ == "__main__" and len(sys.argv) > 1:
    if sys.argv[1] in ("-h", "--help"):
        print("사용법: event_redis_glue.py  (인자 없이 상시 실행)")
        raise SystemExit(0)
    print("사용법: event_redis_glue.py  (인자 없이 상시 실행)", file=sys.stderr)
    raise SystemExit(2)
import redis
EVENTS = "/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl"
r = redis.Redis(db=0, decode_responses=True, socket_connect_timeout=3, socket_timeout=5)

def main():
    # 처음엔 파일 끝에서 시작(옛 알림 재생 금지)
    pos = os.path.getsize(EVENTS) if os.path.exists(EVENTS) else 0
    print("glue start pos", pos, flush=True)
    while True:
        try:
            size = os.path.getsize(EVENTS)
            if size < pos:
                pos = 0
            if size > pos:
                with open(EVENTS, encoding="utf-8", errors="replace") as f:
                    f.seek(pos)
                    lines = f.readlines()
                    pos = f.tell()
                for line in lines:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        e = json.loads(line)
                    except Exception:
                        continue
                    eid = str(e.get("id") or "")
                    if eid and r.sismember("q:team:seen", eid):
                        continue
                    payload = {
                        "id": eid, "source": str(e.get("source") or ""),
                        "to": str(e.get("to") or ""), "task": str(e.get("task") or "")[:200],
                        "status": str(e.get("status") or ""),
                        "summary": str(e.get("summary") or "")[:500],
                        "ts": str(e.get("ts") or ""),
                        "level": str(e.get("level") or ""),
                        "urgent": ("1" if e.get("urgent") else ""),
                    }
                    r.xadd("q:team:events", payload, maxlen=5000, approximate=True)
                    if eid:
                        r.sadd("q:team:seen", eid)
                        r.expire("q:team:seen", 7 * 24 * 3600)
                    # 받는 사람 깨우기 채널
                    to = payload["to"]
                    if to and to not in ("any", "all"):
                        # 받는 사람이 아닌 이름(팀명·미정 등)은 수신확인을 찍을 사람이
                        # 없어 ack_wait만 쌓이므로 대기 기록을 만들지 않는다 (261218-10150)
                        # 261219 AA008: ack_wait 를 publish 전에 써야 구독자가 받는 순간
                        # auto_ack 지연을 잴 수 있다.
                        if to not in ("미정", "총괄팀", "실행팀", "지원팀", "조율팀", "cue", "keyring_1", "pickle", "keyring", "gemini", "queing", "fake1") and "," not in to:
                            r.hset("q:team:ack_wait", "%s|%s" % (to, eid), time.time())
                        r.publish("q:team:wake:%s" % to, json.dumps(payload, ensure_ascii=False))
                    # 보낸 사람이 활동하면 그 사람 앞 수신대기를 확인 처리
                    src = payload["source"]
                    if src:
                        for k in list(r.hkeys("q:team:ack_wait")):
                            if k.startswith(src + "|"):
                                r.hdel("q:team:ack_wait", k)
                                r.hset("q:team:acked", k, time.time())
                        for k in list(r.hkeys("q:ack_wait")):
                            if k.startswith(src + "|"):
                                r.hdel("q:ack_wait", k)
                                r.hset("q:acked", k, time.time())
                    print("event->redis", eid, payload["source"], "->", to, flush=True)
        except Exception as ex:
            print("glue error", ex, flush=True)
            time.sleep(3)
        time.sleep(1)

if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    main()
