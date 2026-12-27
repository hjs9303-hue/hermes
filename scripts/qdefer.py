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
import re
import subprocess
import sys
import time
import uuid
from datetime import datetime

HOME = os.path.expanduser("~")
STATE = os.path.join(HOME, ".hermes", "state", "qdefer")
QB = os.environ.get("QDEFER_QB", os.path.join(HOME, ".hermes", "scripts", "queue_board.py"))
BUSY_MARKS = ("BOARD_BUSY", "다른 작업이 큐를 잠그고 있습니다")
_OWNED_LOCKS = {}


def key_of(args):
    return hashlib.sha1("\0".join(args).encode("utf-8")).hexdigest()[:12]


def lock_path(key):
    return os.path.join(STATE, key + ".lock")


def acquire(key):
    os.makedirs(STATE, exist_ok=True)
    p = lock_path(key)
    for _ in range(2):
        try:
            fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                st = os.stat(p)
                if time.time() - st.st_mtime <= 900:
                    return False
                with open(p, encoding="ascii") as f:
                    pid = int(f.readline().strip())
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    pass
                except (PermissionError, ValueError):
                    return False
                else:
                    return False
                if os.stat(p).st_ino != st.st_ino:
                    return False
                os.unlink(p)
            except FileNotFoundError:
                continue
            except (OSError, ValueError):
                return False
            continue
        token = uuid.uuid4().hex
        with os.fdopen(fd, "w") as f:
            f.write(f"{os.getpid()}\n{token}\n")
        _OWNED_LOCKS[key] = (os.stat(p).st_ino, token)
        return True
    return False


def release(key):
    try:
        owned = _OWNED_LOCKS.pop(key, None)
        if owned is not None and os.stat(lock_path(key)).st_ino == owned[0]:
            with open(lock_path(key), encoding="ascii") as f:
                f.readline()
                token = f.readline().strip()
            if token == owned[1]:
                os.unlink(lock_path(key))
    except OSError as _e:
        if not isinstance(_e, FileNotFoundError):
            print(f"[qdefer] lock release failed ({key}): {_e}", file=sys.stderr)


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
    return rc == 75 and any(line.startswith("BOARD_BUSY:") for line in out.splitlines())


def _claim_request(args):
    """Recognize only exact canonical claim --id/--who; unknown syntax = no retry."""
    rest=list(args)
    root=os.path.join(HOME,".hermes","local_queue","백로그_큐")
    if rest[:1]==["--root"] and len(rest)>2:
        root=rest[1];rest=rest[2:]
    if not rest or rest[0]!="claim":
        # Unknown global argument layout must not silently use legacy replay.
        return (None,None,None) if "claim" in rest else None
    values={}
    i=1
    while i<len(rest):
        x=rest[i]
        if x not in ("--id","--who") or x in values or i+1>=len(rest): return (None,None,None)
        values[x]=rest[i+1];i+=2
    tid=values.get("--id");who=values.get("--who","keyring")
    if not tid or not who: return (None,None,None)
    return root,tid,who.lower()


def _claim_snapshot(request):
    """Read authoritative MD and reservation ledger; never mutate either.
    Fail closed on ambiguity, partial scan, changed owner, or existing attempt.
    """
    if not request or not all(request): return None
    from pathlib import Path
    try:
        import qdb_query
        from zr_modules.qb_split_store import _parse_uncached
        import state_reservation
        root,tid,who=request;root=Path(root)
        if not root.is_dir() or root.resolve()!=root or not all((root/d).is_dir() for d in ("대기","진행중")): return None
        # Existing qdb_query FS fallback deliberately bypasses stale DB mirror.
        no_db=root/".qdefer_scan_no_db"
        if no_db.exists(): return None
        seen=[]
        # Canonical pending_files includes nested waiting and the support prework lane.
        # qdb_query FS fallback only includes top-level waiting; union the exact MD scope
        # so retry cannot miss a duplicate accepted ID across lanes.
        for state in ("대기","보조","진행중"):
            paths=qdb_query.list_paths(root,state,db_path=no_db)
            if state=="대기":
                paths=sorted(set(paths)|set(p for p in (root/state).rglob("*.md") if p.is_file() and ".bak" not in p.name))
            elif state=="보조":
                paths=sorted(set(paths)|set(p for p in (root/state).glob("*.md") if p.is_file() and ".bak" not in p.name))
            if len(paths)>512:return None
            for path in paths:
                if path.is_symlink() or path.resolve()!=path: return None
                meta,_=_parse_uncached(path)
                if not meta or not str(meta.get("id") or "").strip(): return None
                if str(meta["id"]).strip().upper()==tid.upper(): seen.append((state,path,meta))
        if len(seen)!=1 or seen[0][0] not in ("대기","보조"): return None
        _,path,meta=seen[0]
        if str(meta.get("status") or "").strip()!="대기" or str(meta.get("ready") or "").strip().lower()!="true": return None
        owner=str(meta.get("owner") or "").strip().lower()
        if owner not in ("any",who): return None
        if any(str(meta.get(k) or "").strip() for k in ("claimed_by","leased_by","lease_token","lease_until")):return None
        if path.stat().st_size>1024*1024:return None
        st1=path.stat();raw=path.read_bytes();st2=path.stat();again,_=_parse_uncached(path)
        if again!=meta or (st1.st_ino,st1.st_mtime_ns,st1.st_size)!=(st2.st_ino,st2.st_mtime_ns,st2.st_size):return None
        # A failed protected claim may already have leaked an exact-ticket reservation.
        ledger=Path(state_reservation.DEFAULT_STATE_FILE)
        if not ledger.is_file() or ledger.is_symlink():return None
        import json
        data=json.loads(ledger.read_text(encoding="utf8"))
        if not isinstance(data,dict) or not isinstance(data.get("files"),dict):return None
        for items in data["files"].values():
            if not isinstance(items,list):return None
            for item in items:
                if not isinstance(item,dict) or not item.get("ticket_id"):return None
                if str(item["ticket_id"]).upper()==tid.upper():return None
        return (str(path),st2.st_dev,st2.st_ino,st2.st_mtime_ns,st2.st_size,hashlib.sha256(raw).hexdigest(),owner,who)
    except Exception:
        return None


def _known_claim_board_busy(rc,out):
    return rc==75 and any(line.startswith("BOARD_BUSY:claim:") for line in out.splitlines())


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
        return "[명명 규칙] 검사기를 불러오지 못해 add를 중단합니다"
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

    if a.max_tries < 1 or a.max_seconds <= 0 or a.timeout <= 0 or a.seconds <= 0:
        ap.error("횟수와 시간 제한은 양수여야 합니다")

    rest = a.rest
    if rest and rest[0] == "--":
        rest = rest[1:]

    if a.wait_file:
        deadline = time.time() + a.seconds
        while time.time() < deadline:
            try:
                if os.path.getsize(a.wait_file) > 0:
                    with open(a.wait_file, encoding="utf-8", errors="replace") as f:
                        result = f.read()
                    sys.stdout.write(result)
                    match = re.search(r"(?m)^rc: (\d+)$", result)
                    return int(match.group(1)) if match else 2
            except OSError as _e:
                if not isinstance(_e, FileNotFoundError):
                    print(f"[qdefer] wait-file read failed ({a.wait_file}): {_e}", file=sys.stderr)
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
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S") + "_%09d" % (time.time_ns() % 1000000000)
    out_path = os.environ.get("QDEFER_OUT_PATH") or os.path.join(STATE, "%s_%s.out" % (stamp, key))

    if a.detach:
        env = dict(os.environ)
        env["QDEFER_CHILD"] = "1"
        env["QDEFER_OUT_PATH"] = out_path
        log = open(os.path.join(STATE, "%s_%s.log" % (stamp, key)), "a")
        try:
            subprocess.Popen([sys.executable, os.path.abspath(__file__),
                              "--max-tries", str(a.max_tries), "--max-seconds", str(a.max_seconds),
                              "--timeout", str(a.timeout), "--"] + rest,
                             stdout=log, stderr=log, stdin=subprocess.DEVNULL,
                             start_new_session=True, env=env)
        finally:
            log.close()
        print("[qdefer] 접수: %s" % out_path)
        return 0

    if not acquire(key):
        print("[qdefer] 같은 명령이 이미 진행 중입니다 (lock %s)" % lock_path(key))
        return 1

    t0 = time.time()
    tries = 0
    rc = 1
    out = ""
    claim_req=_claim_request(rest)
    claim_fence=(os.environ.get("QDEFER_CLAIM_FENCE_V1","1")!="0" and claim_req is not None)
    before=_claim_snapshot(claim_req) if claim_fence else None
    attempt_log=[]
    max_tries=min(a.max_tries,2) if claim_fence else a.max_tries
    try:
        while tries < max_tries and (time.time() - t0) < a.max_seconds:
            tries += 1
            timeout=min(a.timeout,max(0.01,a.max_seconds-(time.time()-t0)))
            rc, out = run_once(rest, timeout)
            if claim_fence:
                attempt_log.append((tries,rc,out))
                if not _known_claim_board_busy(rc,out):
                    # timeout/unknown outcome or non-busy rejection: one shot, no replay.
                    break
                if before is None or _claim_snapshot(claim_req)!=before:
                    out += "\n[qdefer] retry stopped: canonical pending attempt/reservation changed or unknown\n"
                    break
                if tries>=max_tries:break
                wait=round(random.uniform(15,20),1)
                if time.time()-t0+wait>=a.max_seconds:break
                time.sleep(wait)
                # Another worker may have claimed during jitter. Re-read immediately before replay.
                if _claim_snapshot(claim_req)!=before:
                    out += "\n[qdefer] retry stopped after jitter: canonical attempt changed or unknown\n"
                    break
                continue
            if not is_busy(rc, out):
                break
            wait = round(random.uniform(2, 8), 1)
            if tries < a.max_tries and (time.time() - t0 + wait) < a.max_seconds:
                time.sleep(wait)
    finally:
        release(key)

    receipt_tmp = out_path + ".tmp." + str(os.getpid())
    with open(receipt_tmp, "x", encoding="utf-8") as f:
        f.write("cmd: queue_board %s\n" % " ".join(rest))
        f.write("tries: %d\nrc: %d\nelapsed_s: %.1f\n" % (tries, rc, time.time() - t0))
        if claim_fence:
            for nth,attempt_rc,attempt_out in attempt_log:
                f.write("---- attempt %d rc=%d ----\n" % (nth,attempt_rc))
                f.write(attempt_out+"\n")
        f.write("----\n")
        f.write(out)
        f.flush()
        os.fsync(f.fileno())
    os.replace(receipt_tmp, out_path)

    sys.stdout.write(out)
    tail = out.strip().splitlines()
    summary = tail[-1][:120] if tail else ""
    print("\n[qdefer] try=%d rc=%d %.1fs -> %s" % (tries, rc, time.time() - t0, out_path))
    if claim_fence and not _known_claim_board_busy(rc,out):
        return rc
    if is_busy(rc, out):
        print("[qdefer] BOARD_BUSY 가 계속됩니다: %s" % summary)
        return 75
    return rc


if __name__ == "__main__":
    sys.exit(main())
