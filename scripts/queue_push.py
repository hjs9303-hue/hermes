#!/usr/bin/env python3
"""queue_push.py — 백로그 큐 '실시간 밀어주기' 계층 (티켓 261213-102 1단계).

무엇을 하나
  * 파일 대기열(대기/·진행중/)은 그대로 둔다. 이 스크립트는 그 내용을 레디스에
    '같은 모습'으로 비춰 두고(mirror), 티켓이 배정되면 일꾼에게 바로 밀어준다.
  * 일꾼은 listen 으로 기다리면 몇 초 안에 깨어난다(폴링 대기 없음).
  * 배정→가져가기까지 걸린 시간을 재서 남긴다(목표 1분 안).

파일 대기열을 고치지 않는다(읽기만 한다). 실제 이동·완료는 기존 queue_board.py 몫.

사용
  python3 queue_push.py sync                       # 대기/ 진행중/ 을 레디스에 비추기
  python3 queue_push.py watch --interval 2         # 새 티켓이 생기면 바로 밀어주기(계속 돎)
  python3 queue_push.py watch --once               # 한 바퀴만
  python3 queue_push.py listen --who keyring_4 --timeout 30   # 밀려온 티켓 id 를 바로 받기
  python3 queue_push.py assign --id 261213-102 --who keyring_4
  python3 queue_push.py stats                      # 배정→가져가기 지연 통계
  python3 queue_push.py self-test                  # 임시 큐로 왕복 시험(실제 큐 안 건드림)

환경변수
  QUEUE_ROOT   큐 루트 (기본 공용 백로그_큐)
  QUEUE_PREFIX 레디스 키 앞머리 (기본 q)
  QUEUE_REDIS_DB 레디스 db 번호 (기본 0)
"""
import sys as _qdb_sys
if "/home/fred9303/.hermes/scripts" not in _qdb_sys.path:
    _qdb_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import qdb_query
import argparse
import glob
import json
import os
import re
import sys
import time
from pathlib import Path

QUEUE_ROOT = Path(os.environ.get(
    "QUEUE_ROOT", "/home/fred9303/.hermes/local_queue/백로그_큐"))
PREFIX = os.environ.get("QUEUE_PREFIX", "q")
REDIS_DB = int(os.environ.get("QUEUE_REDIS_DB", "0"))
STATUS_DIR = Path(os.path.expanduser("~/.hermes/worker_status"))
LATENCY_KEEP = 500          # 지연 기록 최근 몇 건만 남길지
DISPATCH_TTL = 900          # 밀기를 이만큼(초) 안 가져가면 '묵은 밀기'로 버린다          # 지연 기록 최근 몇 건만 남길지
TARGET_MIN = 60             # 목표: 1분 안

# 일을 못 하는 일꾼 — 밀어주지 않는다 (티켓 4번 조건)
INCAPABLE_OWNERS = ("hermes", "hermes_2", "gemini", "gemini_2", "gemini_3",
                    "gemini_4", "gemini_5")
# 한도가 찬 일꾼 표시 — 절대 밀어주지 않는다 (티켓 4번 조건)
BLOCKED_STATUS = ("human", "limit", "limited", "blocked", "paused", "stopped")
# 받는 사람이 아닌 이름 — 밀어줘도 수신확인을 찍을 사람이 없어 ack_wait만 쌓인다 (261218-10150)
NON_PERSON_OWNERS = ("미정", "총괄팀", "실행팀", "지원팀", "조율팀", "cue", "keyring_1")

FM_KEYS = ("id", "owner", "prio", "priority", "status", "title", "규모",
           "target", "claimed_by", "claimed_at", "resume_after")


def k(name):
    return "%s:%s" % (PREFIX, name)


def rds():
    import redis
    return redis.Redis(db=REDIS_DB, decode_responses=True,
                       socket_connect_timeout=3, socket_timeout=5)


def _fm(text):
    d = {}
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if not m:
        return d
    for line in m.group(1).splitlines():
        if ":" in line:
            key, val = line.split(":", 1)
            key = key.strip()
            if key in FM_KEYS:
                d[key] = val.split(" #")[0].strip().strip('"').strip("'")
    return d


def read_ticket(path):
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except Exception:
        return None
    meta = _fm(text)
    if not meta:
        return None
    meta.setdefault("id", Path(path).stem.split("_")[0])
    meta.setdefault("owner", "any")
    meta["file"] = Path(path).name
    return meta


_SCAN_CACHE = {}   # path -> (mtime_ns, size, meta)  (261217-CPU01: 바뀐 파일만 다시 읽는다)


def _read_ticket_cached(p):
    """mtime_ns·size 가 그대로면 앞서 읽은 meta 를 재사용한다(파일 내용만 읽으면 되는 비싼 NAS I/O 절감)."""
    try:
        st = p.stat()
        key = (st.st_mtime_ns, st.st_size)
    except Exception:
        return None
    c = _SCAN_CACHE.get(str(p))
    if c and c[0] == key[0] and c[1] == key[1]:
        return dict(c[2]) if c[2] else None
    m = read_ticket(p)
    _SCAN_CACHE[str(p)] = (key[0], key[1], m)
    # 사라진 파일은 캐시에서 지운다(무한 증가 방지)
    if len(_SCAN_CACHE) > 2000:
        _SCAN_CACHE.clear()
        _SCAN_CACHE[str(p)] = (key[0], key[1], m)
    return m


def scan(root):
    """대기/ 와 진행중/<who>/ 를 읽어 {id: meta} 두 벌로 돌려준다. 읽기만.

    261217-CPU01: 디렉터리 목록 + mtime 만 보고, 바뀐 파일만 다시 읽는다.
    """
    root = Path(root)
    wait, active = {}, {}
    seen_paths = set()
    for p in qdb_query.list_paths(root, "대기"):
        if ".bak" in p.name:
            continue
        seen_paths.add(str(p))
        m = _read_ticket_cached(p)
        if m:
            wait[m["id"]] = m
    for p in sorted((root / "진행중").rglob("*.md")):
        if ".bak" in p.name:
            continue
        seen_paths.add(str(p))
        m = _read_ticket_cached(p)
        if m:
            m = dict(m)
            m["who_dir"] = p.parent.name
            active[m["id"]] = m
    for k in list(_SCAN_CACHE):
        if k not in seen_paths:
            _SCAN_CACHE.pop(k, None)
    return wait, active


def worker_status(who):
    p = STATUS_DIR / ("%s.json" % who)
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return (d.get("status") or "").strip().lower(), d.get("ticket") or ""
    except Exception:
        return "", ""


def eligible(who, wait, active):
    """이 일꾼에게 밀어도 되나. (ok, 이유)"""
    w = (who or "").strip().lower()
    if not w or w in ("any", "all", "-", "none"):
        return False, "담당 미정"
    if w in NON_PERSON_OWNERS or "," in w:
        return False, "받는 사람 아님(%s)" % w
    if w in INCAPABLE_OWNERS or w.startswith("gemini") or w.startswith("muse"):
        return False, "못 하는 일꾼"
    st, ticket = worker_status(w)
    if st in BLOCKED_STATUS:
        return False, "한도·정지(%s)" % st
    # 1인 1티켓: 이미 진행 중인 티켓이 있으면 안 밀어준다
    mine = [i for i, m in active.items() if (m.get("who_dir") or "").lower() == w]
    if mine:
        return False, "이미 일하는 중(%s)" % mine[0]
    return True, "가능"


def assign_targets(meta, wait, active):
    """이 티켓을 밀어줄 일꾼 목록."""
    owner = (meta.get("owner") or "any").strip().lower()
    if owner in ("any", "all", ""):
        cands = sorted({(m.get("owner") or "").strip().lower() for m in wait.values()})
        cands = [c for c in cands if c and c not in ("any", "all")]
        if not cands:
            cands = ["keyring", "keyring_2", "keyring_3", "keyring_4",
                     "pickle", "pickle_2", "pickle_3", "pickle_4", "queing", "queing_2"]
    else:
        cands = [owner]
    out = []
    for c in cands:
        ok, _why = eligible(c, wait, active)
        if ok:
            out.append(c)
    return out


def sync(root, r=None):
    """파일 큐 → 레디스. 새로 배정된 것에 배정시각을 찍고, 가져간 것의 지연을 잰다."""
    r = r or rds()
    wait, active = scan(root)
    pipe = r.pipeline()
    pipe.delete(k("wait"))
    for tid, m in wait.items():
        pipe.hset(k("wait"), tid, json.dumps(m, ensure_ascii=False))
    # 배정시각: 대기 중인데 아직 배정시각이 없으면 지금 찍는다.
    # (이미 진행중이던 티켓은 '처음 본 순간'을 배정시각으로 잡지 않는다 — 가짜 0초 방지)
    now = time.time()
    first_sync = not r.exists(k("inited"))
    for tid in wait:
        pipe.hsetnx(k("assigned"), tid, now)
    if first_sync:
        for tid in active:
            pipe.hsetnx(k("measured"), tid, -1)
        pipe.set(k("inited"), time.strftime("%Y-%m-%dT%H:%M:%S%z"))
    pipe.execute()
    # 가져간 티켓 지연 측정 (아직 안 잰 것만) — 배정 기록을 지우기 전에 잰다
    measured = r.hgetall(k("measured"))
    for tid in active:
        if tid in measured:
            continue
        assigned = r.hget(k("assigned"), tid)
        if not assigned:
            continue
        try:
            sec = max(0.0, now - float(assigned))
        except Exception:
            continue
        r.hset(k("measured"), tid, sec)
        r.lpush(k("latency"), json.dumps({"id": tid, "sec": round(sec, 1),
                                          "who": active[tid].get("who_dir")}))
        r.ltrim(k("latency"), 0, LATENCY_KEEP - 1)
        r.hdel(k("assigned"), tid)
    # dispatch_prune: 이미 가져갔거나 사라진 티켓을 밀기 줄에서 지운다 (묵은 밀기 적체 방지)
    try:
        for key in r.keys(k("dispatch:*")):
            who = key.rsplit(":", 1)[-1].lower()
            for tid in r.lrange(key, 0, -1):
                meta = wait.get(tid)
                if meta is not None:
                    owner = (meta.get("owner") or "any").strip().lower()
                    if owner in ("any", "all", "") or owner == who:
                        continue
                r.lrem(key, 0, tid)
    except Exception:
        pass
    # dispatch_ttl: 오래 안 가져간 밀기는 버린다 (무한 적체 방지). 버린 개수는 남긴다.
    try:
        now2 = time.time()
        dropped = 0
        for key in r.keys(k("dispatch:*")):
            who = key.rsplit(":", 1)[-1].lower()
            for tid in r.lrange(key, 0, -1):
                at = r.hget(k("dispatch_at"), "%s|%s" % (who, tid))
                try:
                    age = now2 - float(at) if at else 0.0
                except Exception:
                    age = 0.0
                if at and age > DISPATCH_TTL:
                    r.lrem(key, 0, tid)
                    r.hdel(k("dispatch_at"), "%s|%s" % (who, tid))
                    dropped += 1
        if dropped:
            r.incrby(k("dispatch_dropped"), dropped)
    except Exception:
        pass
    return wait, active


def publish(r, tid, who, meta, reason="new"):
    # 같은 티켓이 이미 그 일꾼의 밀기 줄에 있으면 또 넣지 않는다 (묵은 밀기 중복 방지)
    key = k("dispatch:%s" % who)
    try:
        if tid in (r.lrange(key, 0, 99) or []):
            return {"id": tid, "who": who, "skipped": "duplicate"}
    except Exception:
        pass
    payload = {"id": tid, "who": who, "reason": reason,
               "prio": meta.get("prio") or meta.get("priority") or "5",
               "title": meta.get("title") or "",
               "file": meta.get("file") or "",
               "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    r.rpush(k("dispatch:%s" % who), tid)
    r.ltrim(k("dispatch:%s" % who), 0, 99)
    try:
        r.hset(k("dispatch_at"), "%s|%s" % (who, tid), time.time())
    except Exception:
        pass
    r.publish(k("events"), json.dumps(payload, ensure_ascii=False))
    # 2026-12-17 수신확인: 스트림에 남기고, 받은 쪽이 ack를 찍는다.
    try:
        sid = r.xadd(k("events:stream"), {kk: str(vv) for kk, vv in payload.items()},
                     maxlen=2000, approximate=True)
        payload["stream_id"] = sid
        r.hset(k("ack_wait"), "%s|%s" % (who, tid), time.time())
    except Exception:
        pass
    return payload


def cmd_sync(a):
    wait, active = sync(a.root)
    print("동기화: 대기 %d건 · 진행중 %d건 → 레디스" % (len(wait), len(active)))
    return 0


def cmd_watch(a):
    r = rds()
    root = Path(a.root)
    try:
        import nas_watch as _nasw
    except Exception:
        _nasw = None
    w = None
    # 이미 밀어준 티켓은 레디스에 남겨 둔다 — 서비스가 다시 떠도 같은 티켓을 또 밀지 않는다
    seen = set(r.smembers(k("pushed")))
    while True:
        wait, active = sync(root, r)
        pushed = 0
        busy = set()   # 이번 바퀴에 이미 밀어준 일꾼 — 1인 1티켓
        for tid, meta in wait.items():
            if tid in seen:
                continue
            if meta.get("status") == "보류" or meta.get("resume_after"):
                seen.add(tid)
                r.sadd(k("pushed"), tid)
                continue
            targets = [w for w in assign_targets(meta, wait, active) if w not in busy]
            if not targets:
                continue
            for who in targets:
                publish(r, tid, who, meta)
                busy.add(who)
                pushed += 1
            seen.add(tid)
            r.sadd(k("pushed"), tid)
            print("[밀어줌] %s → %s" % (tid, ",".join(targets)), flush=True)
        # 대기에서 사라진 티켓은 기억에서 지운다(다시 들어오면 새 티켓)
        gone = seen - set(wait)
        if gone:
            seen -= gone
            r.srem(k("pushed"), *gone)
        if pushed:
            r.set(k("last_push"), time.strftime("%Y-%m-%dT%H:%M:%S%z"))
        if a.once:
            print("한 바퀴 끝: 밀어준 건수 %d" % pushed)
            return 0
        # 261217-CPU01: 5초마다 폴더를 통째로 다시 읽지 않는다. 대기/·진행중/ 에
        # inotify 를 걸고 '변경이 올 때까지' 잔다(안전망으로 최대 --interval*12 초에 한 번 깨서 확인).
        try:
            if w is None:
                w = _nasw.watch_dirs([str(root / "대기"), str(root / "진행중")], recursive=True)
            if w is not None:
                # 밀린 변경이 있으면 바로 다음 바퀴. 없으면 이벤트 올 때까지 잔다.
                idle = max(float(a.interval) * 12, 30.0)
                _nasw.wait_change(w, timeout=idle)
                continue
        except Exception:
            pass
        time.sleep(max(1, a.interval))


def still_mine(r, tid, who):
    """밀려온 티켓이 아직 '대기' 에 있고 내(또는 any) 것인지 확인한다.
    이미 가져갔거나 사라진 티켓이면 False — 묵은 밀기를 실행하지 않게 한다."""
    try:
        raw = r.hget(k("wait"), tid)
    except Exception:
        return True   # 레디스를 못 읽으면 판단을 미루고 그대로 넘긴다
    if not raw:
        return False
    try:
        meta = json.loads(raw)
    except Exception:
        return False
    owner = (meta.get("owner") or "any").strip().lower()
    w = (who or "").strip().lower()
    return owner in ("any", "all", "") or owner == w


def cmd_listen(a):
    r = rds()
    who = a.who
    started = time.time()
    skipped = 0
    while True:
        left = a.timeout - (time.time() - started)
        if left <= 0:
            print("TIMEOUT")
            return 1
        res = r.blpop([k("dispatch:%s" % who)], timeout=int(min(left, 5)) or 1)
        if not res:
            continue
        tid = res[1]
        # 수신확인은 묵은 밀기여도 먼저 찍는다(받았다는 사실 자체가 증거).
        try:
            r.hset(k("acked"), "%s|%s" % (who, tid), time.time())
            r.hdel(k("ack_wait"), "%s|%s" % (who, tid))
        except Exception:
            pass
        # 묵은 밀기(이미 가져갔거나 남의 티켓)는 버리고 다음 것을 기다린다
        if not still_mine(r, tid, who):
            skipped += 1
            print("SKIP %s (묵은 밀기)" % tid, flush=True)
            if skipped > 200:
                print("TIMEOUT")
                return 1
            continue
        # 수신확인 + 선점 잠금(30분). 잠금을 못 잡으면 다른 사람이 먼저 가져간 것.
        try:
            got = r.set(k("claim_lock:%s" % tid), who, nx=True, px=30*60*1000)
            if not got:
                print("SKIP %s (다른 사람이 선점 잠금 보유)" % tid, flush=True)
                continue
        except Exception:
            pass
        print("PUSH %s %s" % (tid, time.strftime("%H:%M:%S")))
        return 0


def cmd_assign(a):
    r = rds()
    wait, active = sync(a.root, r)
    meta = wait.get(a.id)
    if not meta:
        print("NOT_IN_WAIT:%s" % a.id)
        return 2
    ok, why = eligible(a.who, wait, active)
    if not ok:
        print("SKIP:%s:%s" % (a.who, why))
        return 3
    payload = publish(r, a.id, a.who, meta, reason="manual")
    print(json.dumps(payload, ensure_ascii=False))
    return 0


def cmd_stats(a):
    r = rds()
    try:
        acked = r.hlen(k("acked")); waiting = r.hlen(k("ack_wait"))
        total = acked + waiting
        print("수신확인: 받음 %d · 대기 %d · 수신율 %s" % (
            acked, waiting, ("%.0f%%" % (100*acked/total)) if total else "측정 전"))
        locks = len(r.keys(k("claim_lock:*")))
        print("선점 잠금 보유: %d건" % locks)
    except Exception as e:
        print("수신확인 조회 실패:", e)
    rows = [json.loads(x) for x in r.lrange(k("latency"), 0, -1)]
    if not rows:
        print("아직 배정→가져가기 기록이 없습니다. (sync 를 돌려 배정시각부터 찍으세요)")
        return 0
    secs = sorted(x["sec"] for x in rows)
    n = len(secs)
    mid = secs[n // 2]
    within = sum(1 for s in secs if s <= TARGET_MIN)
    print("배정→가져가기 %d건 · 중간값 %.1f초 · 1분 안 %d/%d(%.0f%%) · 최장 %.1f초"
          % (n, mid, within, n, 100.0 * within / n, secs[-1]))
    for x in rows[:5]:
        print("  - %s ← %s : %.1f초" % (x["id"], x.get("who"), x["sec"]))
    return 0


def cmd_self_test(a):
    """임시 큐 + 임시 레디스 키로 밀기→받기 왕복을 잰다. 실제 큐는 안 건드린다."""
    import tempfile
    tmp = Path(tempfile.mkdtemp(prefix="qpush_"))
    (tmp / "대기").mkdir()
    (tmp / "진행중").mkdir()
    (tmp / "대기" / "TEST-1_왕복시험.md").write_text(
        "---\nid: TEST-1\nowner: keyring_4\nprio: 1\nstatus: 대기\n"
        "title: 왕복 시험\n규모: 작음\n---\n\n시험용\n", encoding="utf-8")
    global PREFIX
    old = PREFIX
    PREFIX = "qtest"
    r = rds()
    for key in r.scan_iter("qtest:*"):
        r.delete(key)
    try:
        wait, active = sync(tmp, r)
        assert "TEST-1" in wait, "동기화 실패"
        t0 = time.time()
        meta = wait["TEST-1"]
        publish(r, "TEST-1", "keyring_4", meta)
        res = r.blpop([k("dispatch:keyring_4")], timeout=3)
        took = time.time() - t0
        assert res and res[1] == "TEST-1", "밀어준 티켓을 못 받음"
        print("왕복 성공: 밀기→받기 %.3f초" % took)
        # 받은 뒤 진행중으로 옮겼다고 치고 지연이 재지는지
        (tmp / "진행중" / "keyring_4").mkdir(parents=True, exist_ok=True)
        (tmp / "대기" / "TEST-1_왕복시험.md").rename(
            tmp / "진행중" / "keyring_4" / "TEST-1_왕복시험.md")
        sync(tmp, r)
        lat = r.lrange(k("latency"), 0, 0)
        assert lat, "지연 기록 실패"
        print("지연 기록: %s" % lat[0])
        print("SELF-TEST OK")
        return 0
    finally:
        for key in r.scan_iter("qtest:*"):
            r.delete(key)
        PREFIX = old
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["sync", "watch", "listen", "assign", "stats", "self-test"])
    ap.add_argument("--root", default=str(QUEUE_ROOT))
    ap.add_argument("--id")
    ap.add_argument("--who")
    ap.add_argument("--interval", type=float, default=2.0)
    ap.add_argument("--timeout", type=int, default=30)
    ap.add_argument("--once", action="store_true")
    a = ap.parse_args()
    fn = {"sync": cmd_sync, "watch": cmd_watch, "listen": cmd_listen,
          "assign": cmd_assign, "stats": cmd_stats, "self-test": cmd_self_test}[a.cmd]
    if a.cmd in ("listen", "assign") and not a.who:
        ap.error("--who 가 필요합니다")
    if a.cmd == "assign" and not a.id:
        ap.error("--id 가 필요합니다")
    return fn(a)


if __name__ == "__main__":
    sys.exit(main())
