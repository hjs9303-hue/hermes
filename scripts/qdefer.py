#!/usr/bin/env python3
"""qdefer.py - queue_board.py 덧붙임 도우미.

BOARD_BUSY (rc 75) 면 지터 백오프(2~8초)로 다시 시도하고,
결과를 ~/.hermes/state/qdefer/<stamp>.out 에 남긴다.

쓰기:
    qdefer.py -- claim --id 261221-IMP1 --who keyring_4
    qdefer.py --max-seconds 120 -- list
    qdefer.py --detach -- done --id X --who w --summary "...."
    qdefer.py --wait-file /tmp/result.out --seconds 60
"""
import argparse
import hashlib
import os
import random
import subprocess
import sys
import time
from datetime import datetime

HOME = os.path.expanduser("~")
STATE = os.path.join(HOME, ".hermes", "state", "qdefer")
QB = os.environ.get("QDEFER_QB", os.path.join(HOME, ".hermes", "scripts", "queue_board.py"))
BUSY_MARKS = ("BOARD_BUSY", "다른 작업이 큐를 잠그고 있습니다")


def key_of(args):
    return hashlib.sha1("\0".join(args).encode("utf-8")).hexdigest()[:12]


def lock_path(key):
    return os.path.join(STATE, key + ".lock")


def acquire(key):
    os.makedirs(STATE, exist_ok=True)
    p = lock_path(key)
    try:
        fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        try:
            age = time.time() - os.path.getmtime(p)
        except OSError:
            return True
        if age > 900:
            try:
                os.unlink(p)
            except OSError:
                pass
            return acquire(key)
        return False
    with os.fdopen(fd, "w") as f:
        f.write(str(os.getpid()))
    return True


def release(key):
    try:
        os.unlink(lock_path(key))
    except OSError:
        pass


def run_once(args, timeout):
    try:
        env = dict(os.environ)
        # 261221 muse_4: 보드 잠금 대기를 짧게 해 qdefer 재시도가 실제로 돌게 한다.
        env.setdefault("QUEUE_BOARD_LOCK_TIMEOUT", "5")
        r = subprocess.run([sys.executable, QB] + args, capture_output=True,
                           text=True, timeout=timeout, env=env)
        out = (r.stdout or "") + (r.stderr or "")
        return r.returncode, out
    except subprocess.TimeoutExpired:
        return 124, "[qdefer] queue_board timeout %ss\n" % timeout


def is_busy(rc, out):
    return rc in (75,) or any(m in out for m in BUSY_MARKS)


def naming_block(rest):
    """신규 티켓 명명·연속 배정 (2026-12-22): add의 --id/제목 앞
    축약 코드명을 거부한다. 풀네임+순번만 허용 (ticket_naming.py)."""
    if not rest or rest[0] != "add":
        return ""

    def opt(name):
        for i, a in enumerate(rest):
            if a == name and i + 1 < len(rest):
                return rest[i + 1]
            if a.startswith(name + "="):
                return a.split("=", 1)[1]
        return ""

    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import ticket_naming as tn
    except Exception:
        return ""
    tid = opt("--id")
    if tid:
        ok, why = tn.validate_name(tid)
        if not ok:
            return ("[명명 규칙] --id '%s' 거부: %s. 다음 순번은 "
                    "python3 ~/.hermes/scripts/ticket_naming.py next <풀네임>"
                    % (tid, why))
    bad = tn.title_code_prefix(opt("--title"))
    if bad:
        return ("[명명 규칙] 제목 앞 축약 코드명 '[%s]' 거부: "
                "풀네임+순번으로 (예: [음악앱-3] ...)" % bad)
    return ""


def main():
    ap = argparse.ArgumentParser(add_help=True, description="queue_board BOARD_BUSY 재시도 도우미")
    ap.add_argument("--max-tries", type=int, default=12)
    ap.add_argument("--max-seconds", type=float, default=300)
    ap.add_argument("--timeout", type=float, default=120, help="1회 호출 제한(초)")
    ap.add_argument("--detach", action="store_true", help="백그라운드로 띄우고 바로 반환")
    ap.add_argument("--wait-file", default="", help="이 파일이 생기면 결과를 읽어 출력")
    ap.add_argument("--seconds", type=float, default=120, help="--wait-file 대기 최대(초)")
    ap.add_argument("rest", nargs=argparse.REMAINDER)
    a = ap.parse_args()

    rest = a.rest
    if rest and rest[0] == "--":
        rest = rest[1:]

    if a.wait_file:
        deadline = time.time() + a.seconds
        while time.time() < deadline:
            if os.path.exists(a.wait_file) and os.path.getsize(a.wait_file) > 0:
                sys.stdout.write(open(a.wait_file, encoding="utf-8", errors="replace").read())
                return 0
            time.sleep(1)
        print("[qdefer] wait-file timeout: %s" % a.wait_file)
        return 1

    if not rest:
        ap.print_help()
        return 2

    _nb = naming_block(rest)
    if _nb:
        if "--force" in rest:
            print(_nb + " (--force라 통과시킴)")
        else:
            print(_nb)
            return 2

    key = key_of(rest)
    os.makedirs(STATE, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = os.path.join(STATE, "%s_%s.out" % (stamp, key))

    if a.detach:
        env = dict(os.environ)
        env["QDEFER_CHILD"] = "1"
        log = open(os.path.join(STATE, "%s_%s.log" % (stamp, key)), "a")
        subprocess.Popen([sys.executable, os.path.abspath(__file__),
                          "--max-tries", str(a.max_tries), "--max-seconds", str(a.max_seconds),
                          "--timeout", str(a.timeout), "--"] + rest,
                         stdout=log, stderr=log, stdin=subprocess.DEVNULL,
                         start_new_session=True, env=env)
        print("[qdefer] 접수: %s" % out_path)
        return 0

    if not acquire(key):
        print("[qdefer] 같은 명령이 이미 진행 중입니다 (lock %s)" % lock_path(key))
        return 1

    t0 = time.time()
    tries = 0
    rc = 1
    out = ""
    try:
        while tries < a.max_tries and (time.time() - t0) < a.max_seconds:
            tries += 1
            rc, out = run_once(rest, a.timeout)
            if not is_busy(rc, out):
                break
            wait = round(random.uniform(2, 8), 1)
            if tries < a.max_tries and (time.time() - t0 + wait) < a.max_seconds:
                time.sleep(wait)
    finally:
        release(key)

    with open(out_path, "w", encoding="utf-8") as f:
        f.write("cmd: queue_board %s\n" % " ".join(rest))
        f.write("tries: %d\nrc: %d\nelapsed_s: %.1f\n" % (tries, rc, time.time() - t0))
        f.write("----\n")
        f.write(out)

    sys.stdout.write(out)
    tail = out.strip().splitlines()
    summary = tail[-1][:120] if tail else ""
    print("\n[qdefer] try=%d rc=%d %.1fs -> %s" % (tries, rc, time.time() - t0, out_path))
    if is_busy(rc, out):
        print("[qdefer] BOARD_BUSY 가 계속됩니다: %s" % summary)
        return 75
    return rc


if __name__ == "__main__":
    sys.exit(main())
