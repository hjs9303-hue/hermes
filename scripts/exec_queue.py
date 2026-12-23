#!/usr/bin/env python3
"""무거운 명령 큐: 부하가 높으면 미루고, 같은 명령은 합친다."""
import hashlib, os, subprocess, sys, time
USAGE="usage: exec_queue.py <cmd>"
if sys.argv[1:] in (["-h"],["--help"]):
    print(USAGE); sys.exit(0)
if not sys.argv[1:]:
    print(USAGE); sys.exit(2)
import redis
r = redis.Redis(db=0, decode_responses=True, socket_connect_timeout=3, socket_timeout=5)
def load1():
    return os.getloadavg()[0]
def main():
    cmd = " ".join(sys.argv[1:])
    if not cmd:
        print("usage: exec_queue.py <cmd>"); return 2
    key = "q:execq:" + hashlib.sha256(cmd.encode()).hexdigest()[:24]
    if not r.set(key, time.time(), nx=True, ex=300):
        print("[exec queue] 같은 명령이 이미 줄 서 있어요"); return 0
    waited = 0
    while load1() > 10 and waited < 120:
        time.sleep(5); waited += 5
    t0 = time.time()
    out = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=600)
    r.hset("q:execq:stats", key, "%.1fs rc=%d waited=%d" % (time.time() - t0, out.returncode, waited))
    r.delete(key)
    print(out.stdout, end="")
    if out.stderr:
        print(out.stderr, end="", file=sys.stderr)
    return out.returncode
if __name__ == "__main__":
    sys.exit(main())
