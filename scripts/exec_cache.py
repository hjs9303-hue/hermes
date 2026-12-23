#!/usr/bin/env python3
"""읽기 전용 조회 명령 캐시: 같은 명령은 60초 안에 한 번만 실행."""
import hashlib, subprocess, sys
import redis
r = redis.Redis(db=0, decode_responses=True, socket_connect_timeout=3, socket_timeout=5)
def main():
    ttl = 60
    args = sys.argv[1:]
    if args and args[0] == "--ttl":
        ttl = int(args[1]); args = args[2:]
    cmd = " ".join(args)
    if not cmd:
        print("usage: exec_cache.py [--ttl N] <cmd>"); return 2
    key = "q:exec_cache:" + hashlib.sha256(cmd.encode()).hexdigest()[:24]
    hit = r.get(key)
    if hit is not None:
        print(hit); print("[cache hit]", file=sys.stderr); return 0
    out = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=120)
    text = out.stdout
    if out.returncode == 0:
        r.set(key, text, ex=ttl)
    print(text, end="")
    if out.stderr:
        print(out.stderr, end="", file=sys.stderr)
    return out.returncode
if __name__ == "__main__":
    sys.exit(main())
