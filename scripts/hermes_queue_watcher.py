#!/usr/bin/env python3
"""hermes_queue_watcher.py — 백로그 큐 5초 감시자.

하는 일
  1) 5초마다 대기/ 를 본다. 집을 만한 티켓이 있고 hermes 워커가 안 돌면 워커를 깨운다.
  2) 새 티켓이 생기면 곧바로 /events 에 알린다(5분·20분 기다리지 않음).
     2026-12-12 261212-261: 새 티켓 즉시 알림 추가.
     - 이미 있던 티켓은 처음 한 번 기준선으로만 적고 알리지 않는다(재시작 스팸 방지).
     - 같은 티켓은 한 번만 알린다. 대기/ 에서 사라지면 기록에서 지운다.
     - muse_* / owner: muse 티켓은 알리지 않는다(다른 에이전트 몫).
     - /events 게시는 정본 queue_board_notify.post_event 를 쓴다(261227-156).

환경변수(시험용)
  QUEUE_WAIT_DIR : 대기 폴더 경로 바꾸기
  QUEUE_SEEN_PATH: 본 티켓 기록 파일 경로 바꾸기
"""
import json
import os
import subprocess
import re
import time
from pathlib import Path

import sys as _sys
_sys.path.insert(0, '/home/fred9303/.hermes/scripts')
try:
    import nas_watch as _nasw
except Exception:
    _nasw = None

WAIT_DIR = Path(os.environ.get(
    "QUEUE_WAIT_DIR",
    "/home/fred9303/.hermes/local_queue/백로그_큐/대기"))
SEEN_PATH = Path(os.environ.get(
    "QUEUE_SEEN_PATH", "/home/fred9303/.hermes/watcher_data/queue_watcher_seen.json"))
UNIT = "hermes-worker.service"
MAX_LOAD1 = 10.0
INTERVAL = 5
# 261217-CPU01: 변경이 없으면 잔다(inotify). 안전망으로 이 초마다 한 번은 깨서 확인한다.
IDLE_WAIT_SEC = float(os.environ.get('QUEUE_IDLE_WAIT', '60'))
SCOUT_IDLE_SEC = float(os.environ.get('QUEUE_SCOUT_IDLE', '300'))


def _head(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")[:600]
    except Exception:
        return ""


def _field(head: str, name: str) -> str:
    for line in head.splitlines():
        s = line.strip()
        for q in ('"', "'"):
            pre = f"{name}: {q}"
            if s.startswith(pre):
                return s[len(pre):].split(q)[0].strip().lower()
        pre = f"{name}: "
        if s.startswith(pre):
            return s[len(pre):].strip().lower()
    return ""


_HEAD_CACHE = {}   # path -> (mtime_ns, size, head)  261217-CPU01: 바뀐 파일만 다시 읽는다


def _head_cached(f: Path) -> str:
    try:
        st = f.stat()
        key = (st.st_mtime_ns, st.st_size)
    except Exception:
        return ""
    c = _HEAD_CACHE.get(str(f))
    if c and c[0] == key[0] and c[1] == key[1]:
        return c[2]
    head = _head(f)
    _HEAD_CACHE[str(f)] = (key[0], key[1], head)
    if len(_HEAD_CACHE) > 2000:
        _HEAD_CACHE.clear()
        _HEAD_CACHE[str(f)] = (key[0], key[1], head)
    return head


def tickets() -> dict:
    """대기 중 티켓 {id: {'file','owner','prio','title'}} — muse 제외."""
    out = {}
    if not WAIT_DIR.exists():
        return out
    alive = set()
    for f in WAIT_DIR.glob("*.md"):
        if ".bak" in f.name:
            continue
        alive.add(str(f))
        head = _head_cached(f)
        if not head:
            continue
        owner = _field(head, "owner") or "any"
        if f.name.startswith("muse_") or owner == "muse":
            continue
        if _field(head, "status") == "보류":
            continue
        tid = _field(head, "id") or f.stem.split("_")[0]
        title = ""
        for line in head.splitlines():
            if line.strip().startswith("title:"):
                title = line.split("title:", 1)[1].strip().strip('"').strip("'")
                break
        out[tid] = {"file": f.name, "owner": owner,
                    "prio": _field(head, "prio") or _field(head, "priority") or "?",
                    "title": title}
    for k in list(_HEAD_CACHE):
        if k not in alive:
            _HEAD_CACHE.pop(k, None)
    return out


def has_eligible_ticket(cur: dict) -> bool:
    """hermes 워커가 지금 실제로 집을 티켓이 있나.

    2026-12-13: 예전 판정은 'owner!=hermes 이고 tier!=heavy' 면 True 였는데,
    워커는 lane 미지원·산출물 경로 미확인·60분 미만·안전유형 아님 등 더 많은
    조건으로 걸러서 매번 "집을 티켓 없음"으로 즉시 끝났다. 그래서 5초마다
    헛깨우기 → 1시간 633회 재시작이 났다. 이제 워커 자신의 --dry-run 으로
    같은 기준의 후보 수를 직접 받아 판단한다.
    """
    try:
        r = subprocess.run(
            ["/usr/bin/python3", "/home/fred9303/.hermes/scripts/hermes_backlog_worker.py",
             "--dry-run", "--max-tickets", "5"],
            timeout=45, capture_output=True, text=True)
        m = re.search(r"처리 가능\s*(\d+)\s*건", r.stdout)
        if m:
            return int(m.group(1)) > 0
    except Exception:
        pass
    return False


def worker_active() -> bool:
    r = subprocess.run(["systemctl", "--user", "is-active", "--quiet", UNIT], timeout=60)
    return r.returncode == 0


def post_event(payload: dict) -> bool:
    # 261227-156 통신정본-1: 직접 POST 대신 정본 post_event (실패 시 Redis 폴백)
    try:
        import queue_board_notify
        return queue_board_notify.post_event(payload, quiet=True) is not None
    except Exception:
        return False


def load_seen():
    try:
        d = json.loads(SEEN_PATH.read_text(encoding="utf-8"))
        return set(d.get("ids") or []), bool(d.get("baseline"))
    except Exception:
        return set(), False


def save_seen(ids, baseline=True):
    try:
        SEEN_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = SEEN_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps({"ids": sorted(ids), "baseline": baseline,
                                   "updated": time.strftime("%Y-%m-%dT%H:%M:%S%z")},
                                  ensure_ascii=False), encoding="utf-8")
        tmp.replace(SEEN_PATH)
    except Exception:
        pass


def announce_new(cur: dict, seen, baseline: bool) -> set:
    """새로 생긴 티켓을 /events 로 알린다. 알린/기준선으로 본 id 집합을 돌려준다."""
    known = set(seen)
    fresh = [tid for tid in cur if tid not in known]
    if not fresh:
        return known
    if not baseline:
        # 첫 실행: 지금 있는 티켓은 이미 알려진 것으로 보고 기준선만 잡는다.
        return known | set(cur)
    fresh.sort(key=lambda t: (cur[t]["prio"], cur[t]["owner"] != "keyring_2", t))
    for tid in fresh:
        t = cur[tid]
        post_event({
            "source": "queue_watcher",
            "to": t["owner"] if t["owner"] != "any" else "all",
            "task": tid,
            "status": "queued",
            "summary": f"새 티켓 {tid} (owner={t['owner']}, pri={t['prio']}) — {t['title']}",
        })
    return known | set(cur)


_next_wake = [0.0]
_backoff = [90]


def worker_idle_now() -> bool:
    """워커가 방금 주기를 '집을 티켓 없음'으로 끝냈나(상태 파일 기준)."""
    try:
        import json as _json
        d = _json.loads(Path("/home/fred9303/.hermes/state/hermes_backlog_worker.json")
                        .read_text(encoding="utf-8"))
        res = d.get("last_result") or {}
        return bool(res.get("idle"))
    except Exception:
        return False


def _run_scout():
    try:
        subprocess.run(['/usr/bin/python3', '/home/fred9303/.hermes/scripts/hermes_scout.py'],
                       timeout=8, capture_output=True,
                       env={**os.environ, 'HERMES_SCOUT_BUDGET': '7'})
    except Exception:
        pass


def main():
    """261217-CPU01: 5초마다 폴더를 통째로 읽지 않는다.

    - 대기/ 에 inotify 를 걸고 '변경이 올 때까지' 잔 채 기다린다(최대 IDLE_WAIT_SEC).
    - 이벤트가 오면 그때만 tickets() 를 읽고 알림·깨우기를 한다.
    - 안전망: 변경이 없어도 IDLE_WAIT_SEC(60초)마다 한 번은 깨서 확인하고,
      스카우트(하위 프로세스 291ms)는 5분(SCOUT_IDLE_SEC)에 한 번만 돌린다.
    """
    seen, baseline = load_seen()
    w = _nasw.watch_dirs([str(WAIT_DIR)]) if _nasw else None
    last_scout = 0.0
    while True:
        try:
            now = time.time()
            if os.environ.get("JIT_PREWORK_V1", "1") == "0" and now - last_scout >= SCOUT_IDLE_SEC:
                _run_scout()
                last_scout = now
            cur = tickets()
            seen = announce_new(cur, seen, baseline)
            baseline = True
            save_seen(seen)
            try:
                import load_gate as _lg_hqw
                load1 = float(_lg_hqw.check(persist=False).get("load1") or 0.0)  # 261227 load_gate 정본
            except Exception:
                load1 = 0.0
            now = time.time()
            # 261228-WATCHER-ISOLATE(피클1): hermes-worker.service 자동 start 경로 차단(기본). 되돌림: HERMES_QUEUE_WATCHER_WORKER_START_V1=1
            # DO_NOT_ENABLE_WITHOUT_APPROVAL: 켜면 hermes-worker.service 자동 start가 되살아나 일꾼 중복 실행·부하 폭주 위험
            _worker_start_on = os.environ.get("HERMES_QUEUE_WATCHER_WORKER_START_V1", "0").strip().lower() in ("1", "true", "on", "yes")
            if (_worker_start_on and now >= _next_wake[0] and load1 < MAX_LOAD1
                    and has_eligible_ticket(cur) and not worker_active()):
                subprocess.run(["systemctl", "--user", "start", UNIT], check=False, timeout=60)
                # 워커가 곧바로 idle 로 끝나면 다음 깨우기를 미룬다(연속 90s→180s→…→600s).
                time.sleep(8)
                if worker_idle_now():
                    _next_wake[0] = time.time() + min(_backoff[0] * 2, 600)
                    _backoff[0] = min(_backoff[0] * 2, 600)
                else:
                    _next_wake[0] = time.time() + 90
                    _backoff[0] = 90
            else:
                _next_wake[0] = max(_next_wake[0], now + 5)
        except Exception:
            pass
        # 변경이 올 때까지 잔다(최대 IDLE_WAIT_SEC). 이벤트를 먹었으면 바로 다음 바퀴.
        if w is not None:
            try:
                _nasw.wait_change(w, timeout=IDLE_WAIT_SEC)
            except Exception:
                time.sleep(INTERVAL)
        else:
            time.sleep(INTERVAL)


if __name__ == "__main__":
    import sys as _sys2
    _args = _sys2.argv[1:]
    _usage = "사용법: hermes_queue_watcher.py  (무인자만 큐 감시 시작)"
    if _args in (["-h"], ["--help"]):
        print(_usage); _sys2.exit(0)
    if _args:
        print(_usage, file=_sys2.stderr); _sys2.exit(2)
    main()
