#!/usr/bin/env python3
"""무료 워커 길 속도 제한: 분당 호출 수를 Redis로 센다."""
import sys, time
import redis
r = redis.Redis(db=0, decode_responses=True, socket_connect_timeout=3, socket_timeout=5)
def check(lane, limit_per_min):
    key = "q:ratelimit:%s:%d" % (lane, int(time.time() // 60))
    n = r.incr(key)
    r.expire(key, 120)
    return n <= limit_per_min, n
if __name__ == "__main__":
    lane = sys.argv[1] if len(sys.argv) > 1 else "test"
    limit = int(sys.argv[2]) if len(sys.argv) > 2 else 60
    ok, n = check(lane, limit)
    print(lane, "count", n, "limit", limit, "ok" if ok else "LIMIT")
    sys.exit(0 if ok else 1)
