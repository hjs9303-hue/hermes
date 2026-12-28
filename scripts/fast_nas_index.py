#!/usr/bin/env python3
"""fast_nas_index.py — 초고속 NAS 파일 인덱스 생성기 (pickle_bridge /nas/search · /search 용)

2026-12-11 수리 내역
  1) Errno 18 (Invalid cross-device link) 제거
     기존: /dev/shm/nas_index_new.db 를 os.replace() 로 ~/hot_cache 로 옮기다 실패.
     변경: 임시 파일을 DB 와 같은 디렉터리(~/hot_cache)에 만들고 os.replace() 한다.
  2) 스키마를 브리지 쿼리와 일치
     files(path PRIMARY KEY, name, ext, size, mtime) + idx_name / idx_ext / idx_mtime
     (예전 버전은 ext 가 없고 size·mtime 이 전부 0 이어서 'ORDER BY mtime', 'ext =' 쿼리가 깨졌다)
  3) NAS 폴더 개편 반영
     사라진 '/mnt/nas_10tb/hermes/헤르메스 학습 자료' 대신 hermes 전체를 훑고,
     백업·휴지통·인우·게임 폴더는 제외한다.
  4) CIFS 실측에 맞춘 속도 설계
     이 NAS 는 항목 하나를 확인할 때마다 약 130ms 가 걸린다(d_type 미지원 → 항목당 stat 1회).
     그래서 (a) 폴더를 미리 잘게 쪼개는 단계 자체가 비싸고, (b) 폴더 하나를 스레드 하나가
     통째로 잡으면 큰 폴더가 전체 시간을 좌우한다. 두 문제를 피하려고 폴더 큐를 여러 스레드가
     나눠 먹는 방식으로 훑는다. 항목당 stat 은 정확히 한 번만 부른다(entry.stat 캐시 재사용).

사용법
  python3 ~/.hermes/scripts/fast_nas_index.py                  # 기본 경로 전체
  python3 ~/.hermes/scripts/fast_nas_index.py --workers 6 --max-seconds 1800
  python3 ~/.hermes/scripts/fast_nas_index.py --root /mnt/nas_10tb/hermes/02_투자_자산
출력(마지막 줄)
  FAST_INDEX_DONE rows=<건수> dirs=<디렉터리수> errors=<오류수> elapsed=<초> db=<경로>
"""
import argparse
import os
import queue
import sqlite3
import sys
import threading
import time
import fcntl  # AP075_LOCK

DB = os.path.expanduser("~/hot_cache/nas_index.db")
TMP = DB + ".tmp"                      # DB 와 같은 파일시스템 → os.replace 안전

DEFAULT_ROOTS = [
    "/mnt/nas_10tb/hermes",
    # 261228 슬롯4: NAS 개편으로 /mnt/nas_10tb/시험자료 → /mnt/nas_10tb/지우/시험자료 이동(실물 ls 확인)
    "/mnt/nas_10tb/지우/시험자료",
    "/mnt/nas_10tb/지우/취업관련 자료와 공부",
    "/mnt/nas_10tb/지우/자기계발",
]

# 어떤 깊이에서든 이 이름의 디렉터리는 건너뛴다 (인우 폴더는 절대 열지 않는다)
SKIP_DIRS = {
    "#recycle", "@eaDir", "$RECYCLE.BIN", ".Trash", ".git", "node_modules", "__pycache__",
    "인우", "게임", "사진백업", "토렌트 다운로드", "만화", "텍본",
    "99_시스템_운영_백업", "backups", "backups-archive", "개명_백업_20261211", "일일_스냅샷",
}

# 텔레그램 채널 내보내기 폴더는 photos/js/css 에 수만 개의 파일이 쌓여 있어
# (실측: 한 폴더당 수천~수만 개, 항목당 130ms) 인덱싱 비용만 늘고 검색에는 IMG_1234.jpg 같은
# 쓰레기 이름만 남는다. 하위 폴더 이름으로 걸러낸다.
SKIP_SUBTREE_MARKERS = ("텔레그램 채널 자료",)
SKIP_LEAF_IN_SUBTREE = {"photos", "js", "css", "files", "images", "videos"}


def skip_dir(path, name):
    if name in SKIP_DIRS:
        return True
    if name in SKIP_LEAF_IN_SUBTREE and any(m in path for m in SKIP_SUBTREE_MARKERS):
        return True
    return False


class IncompleteIndexBuild(RuntimeError):
    """No complete snapshot available; existing published DB remains unchanged."""


def build(roots, workers=6, max_seconds=1800, quiet=False, db=DB, exts=None):
    t0 = time.time()
    complete_guard = os.getenv("FAST_NAS_INDEX_COMPLETE_V1", "1") != "0"
    if not complete_guard:
        raise IncompleteIndexBuild("disabled by FAST_NAS_INDEX_COMPLETE_V1=0; prior DB untouched")
    # Unique sibling prevents overwriting/removing a previous partial candidate.
    tmp = db + f".tmp_{os.getpid()}_{time.time_ns()}"
    os.makedirs(os.path.dirname(db), exist_ok=True)
    # AP075_LOCK: 동시 실행 방지. 락 없이 두 프로세스가 같은 tmp 를 쓰면
    # 먼저 끝난 쪽이 os.replace 로 tmp 를 가져가 다른 쪽이 FileNotFoundError 로 죽는다.
    lock_path = os.path.join(os.path.dirname(db), ".nas_index.lock")
    lock_fd = open(lock_path, "w")
    got = False
    deadline = time.time() + 1200
    while time.time() < deadline:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            got = True
            break
        except BlockingIOError:
            time.sleep(5)
    if not got:
        print("SKIP another fast_nas_index run holds the lock (waited 1200s)",
              file=sys.stderr, flush=True)
        lock_fd.close()
        if complete_guard:
            raise IncompleteIndexBuild("lock_busy; prior DB untouched")
        return 0, 0, 0, time.time() - t0

    con = sqlite3.connect(tmp, timeout=15)
    con.execute("PRAGMA journal_mode=OFF")
    con.execute("PRAGMA synchronous=OFF")
    con.execute(
        "CREATE TABLE files (path TEXT PRIMARY KEY, name TEXT, ext TEXT,"
        " size INTEGER, mtime REAL)"
    )

    q = queue.Queue()
    lock = threading.Lock()
    buf = []
    st = {"pending": 0, "dirs": 0, "files": 0, "errors": 0, "last": time.time()}
    stop = threading.Event()

    missing_roots = 0
    valid_roots = 0
    for r in roots:
        if os.path.isdir(r):
            valid_roots += 1
            q.put(r)
            st["pending"] += 1
        else:
            missing_roots += 1
            print("SKIP missing root: %s" % r, file=sys.stderr, flush=True)

    def worker():
        while not stop.is_set():
            try:
                d = q.get(timeout=2)
            except queue.Empty:
                with lock:
                    if st["pending"] <= 0:
                        return
                continue
            subdirs, rows, errs = [], [], 0
            try:
                with os.scandir(d) as it:
                    for e in it:
                        try:
                            s = e.stat(follow_symlinks=False)   # CIFS: 항목당 한 번만
                        except OSError:
                            errs += 1
                            continue
                        try:
                            is_dir = e.is_dir(follow_symlinks=False)   # 위 stat 캐시 재사용
                        except OSError:
                            if complete_guard:
                                errs += 1
                                continue
                            is_dir = False
                        if is_dir:
                            if not skip_dir(e.path, e.name):
                                subdirs.append(e.path)
                            continue
                        ext = os.path.splitext(e.name)[1].lower().lstrip(".")
                        if exts and ext not in exts:
                            continue
                        rows.append((e.path, e.name, ext, int(s.st_size), float(s.st_mtime)))
            except OSError:
                errs += 1
            with lock:
                st["pending"] += len(subdirs) - 1
                st["dirs"] += 1
                st["files"] += len(rows)
                st["errors"] += errs
                st["last"] = time.time()
                buf.extend(rows)
            for s in subdirs:
                q.put(s)

    threads = [threading.Thread(target=worker, daemon=True) for _ in range(max(1, workers))]
    for t in threads:
        t.start()

    total = 0
    timed_out = False
    last_report = time.time()
    try:
        while any(t.is_alive() for t in threads):
            time.sleep(1.0)
            with lock:
                rows, buf[:] = list(buf), []
                n_dirs, n_files, n_err, pending, last = (
                    st["dirs"], st["files"], st["errors"], st["pending"], st["last"])
            if rows:
                con.executemany("INSERT OR REPLACE INTO files VALUES (?,?,?,?,?)", rows)
                con.commit()
                total += len(rows)
            if time.time() - t0 > max_seconds:
                with lock:
                    timed_out = st["pending"] > 0
                stop.set()
                print("STOP max-seconds reached; candidate stopped", file=sys.stderr, flush=True)
                break
            if not quiet and time.time() - last_report >= 10:
                last_report = time.time()
                idle = time.time() - last
                print("progress dirs=%d files=%d errors=%d pending=%d idle=%.0fs %.0fs"
                      % (n_dirs, n_files, n_err, pending, idle, time.time() - t0), flush=True)
    finally:
        stop.set()

    with lock:
        rows, buf[:] = list(buf), []
    if rows:
        con.executemany("INSERT OR REPLACE INTO files VALUES (?,?,?,?,?)", rows)
        con.commit()
        total += len(rows)

    con.execute("CREATE INDEX IF NOT EXISTS idx_name ON files(name)")
    con.execute("CREATE INDEX IF NOT EXISTS idx_ext ON files(ext)")
    con.execute("CREATE INDEX IF NOT EXISTS idx_mtime ON files(mtime)")
    con.commit()
    con.close()

    try:
        if complete_guard:
            with lock:
                pending, errors = st["pending"], st["errors"]
            # Alias roots are valid directories; intentionally skipped dirs are not errors.
            if missing_roots or not valid_roots or timed_out or pending != 0 or errors:
                archive = os.path.join(os.path.dirname(db), "archive")
                os.makedirs(archive, exist_ok=True)
                # Exclusive directory creation makes publication no-clobber.
                slot = os.path.join(archive, os.path.basename(tmp) + ".partial")
                os.mkdir(slot)
                partial = os.path.join(slot, "candidate.db")
                os.replace(tmp, partial)
                raise IncompleteIndexBuild(
                    f"missing_roots={missing_roots} valid_roots={valid_roots} timeout={timed_out} pending={pending} errors={errors}; prior DB untouched")
        os.replace(tmp, db)            # 같은 파일시스템이므로 교차장치 오류 없음
    except FileNotFoundError:
        # 다른 프로세스가 먼저 tmp 를 가져갔거나 정리된 경우. DB 가 있으면 성공으로 본다.
        if complete_guard:
            raise IncompleteIndexBuild("candidate_missing; prior DB untouched")
        if os.path.exists(db):
            print("NOTE tmp vanished (concurrent run?); existing DB kept", file=sys.stderr, flush=True)
        else:
            raise
    finally:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
            lock_fd.close()
        except Exception:
            pass
    with lock:
        return total, st["dirs"], st["errors"], time.time() - t0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", action="append", default=None,
                    help="인덱싱할 최상위 경로 (여러 번 지정 가능)")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--max-seconds", type=int, default=1800,
                    help="전체 시간 상한(초). 불완전 후보는 보관하고 기존 정본을 유지한다(FAST_NAS_INDEX_COMPLETE_V1=0 안전 중단)")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--db", default=DB,
                    help="인덱스 파일 경로 (기본 ~/hot_cache/nas_index.db). AP057 자료실 색인은 별도 파일을 쓴다")
    ap.add_argument("--ext", action="append", default=None,
                    help="이 확장자만 넣는다 (여러 번 지정 가능, 예: --ext pdf --ext md)")
    ap.add_argument("--ignore-load", action="store_true",
                    help="부하 10 이상 신규 시작 연기 무시")
    args = ap.parse_args()

    # 261215-53: 부하 10 이상이면 NAS 색인 신규 시작 연기 (실행 중인 것은 건드리지 않음)
    if not args.ignore_load and os.environ.get("HERMES_IGNORE_LOAD") != "1":
        try:
            if "/home/fred9303/.hermes/scripts" not in sys.path:
                sys.path.insert(0, "/home/fred9303/.hermes/scripts")
            from server_lock_guard import should_defer_heavy_job
            defer, l1 = should_defer_heavy_job("fast_nas_index")
            if defer:
                print(f"DEFER fast_nas_index: load1={l1} >= 10.0 (신규 시작 연기)", flush=True)
                return
        except Exception:
            pass

    # 261227-LOAD-CAP1: 무거운 전체 색인(full_scan) 종류별 동시상한 1
    try:
        if "/home/fred9303/.hermes/scripts" not in sys.path:
            sys.path.insert(0, "/home/fred9303/.hermes/scripts")
        import lane_cap as _lc_hs
        _hs = _lc_hs.heavy_acquire("full_scan", who="fast_nas_index",
                                   wait_sec=float(os.environ.get("FAST_NAS_INDEX_HEAVY_WAIT_SEC", "0") or 0))
        if not _hs.get("ok") and not _hs.get("skipped"):
            print(f"DEFER fast_nas_index: {_hs.get('reason')} (무거운 전체 색인 동시상한)", flush=True); return
        if _hs.get("slot"):
            import atexit as _atexit_hs
            _atexit_hs.register(_lc_hs.heavy_release, "full_scan", _hs.get("slot"))
    except Exception:
        pass

    roots = args.root or DEFAULT_ROOTS
    exts = None
    if args.ext:
        exts = set(x.lower().lstrip(".") for x in args.ext)
    try:
        total, dirs, errors, elapsed = build(
            roots, workers=max(1, args.workers), max_seconds=max(60, args.max_seconds),
            quiet=args.quiet, db=args.db, exts=exts)
    except IncompleteIndexBuild as exc:
        print(f"FAST_INDEX_INCOMPLETE {exc}", file=sys.stderr, flush=True)
        raise SystemExit(2)
    print("FAST_INDEX_DONE rows=%d dirs=%d errors=%d elapsed=%.1fs db=%s"
          % (total, dirs, errors, elapsed, args.db), flush=True)


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    main()
