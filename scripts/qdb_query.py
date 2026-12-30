#!/usr/bin/env python3
"""Lightweight read-only queue.db query helper (replaces dead_nas_glob_board).

261227-TOOLS-81-100-TOP6-WIRE #92: queue.db 핵심 쿼리 풀스캔(EXPLAIN QUERY PLAN) 점검은
  같은 폴더의 queue_db_plan.py 로 위임한다(운영 DB 무변경 · 제안만). plan_report() 참조.

261230 빈틈3 (N100_BIBLE §13.2-3 · INVARIANTS §18) — 조회 4상태
  FOUND(찾음) / NOT_FOUND(정상 조회했는데 없음) / STALE(색인·파일 어긋남) / ERROR(조회 자체 실패)
  · 예전: DB 조회가 실패해도 {} 를 돌려주고, 폴더도 없으면 0건 = "대기 없음"으로 확정했다(조용한 거짓 정상).
  · 지금: DB 실패와 0건을 구분한다. 폴더(파일 정본)까지 못 읽으면 ERROR → count_status 는 0 이 아니라
    -1(모름), 목록 조회는 QueueQueryError. ERROR 를 NOT_FOUND 로 바꿔 답하지 않는다.
  · 상태가 필요한 호출부: counts_state() / count_status_state() / list_paths_state().
  · 1초 롤백: QDB_4STATE_V1=0 → 261230 이전과 같은 값·같은 경로(예외 없음·조용한 폴백).
  · STALE 대조만 끄기: QDB_STALE_CHECK_V1=0 · 허용 오차 QDB_STALE_TOL(기본 2건).
"""
import os
import pathlib
import sqlite3
import sys

# ── 조회 4상태 ──────────────────────────────────────────────────────────────
STATE_ENV = "QDB_4STATE_V1"
STALE_ENV = "QDB_STALE_CHECK_V1"
STALE_STATUSES = ("대기", "진행중", "보류")
FOUND, NOT_FOUND, STALE, ERROR = "FOUND", "NOT_FOUND", "STALE", "ERROR"
_LAST = {"state": "", "reason": "", "source": "", "db_count": None, "fs_count": None}


class QueueQueryError(RuntimeError):
    """조회 자체 실패(ERROR). '결과 없음(NOT_FOUND)'과 같은 값으로 취급하지 않는다."""


def _flag_on(name):
    return os.environ.get(name, "1").strip().lower() not in ("0", "false", "off", "no", "")


def four_state_on():
    return _flag_on(STATE_ENV)


def stale_check_on():
    return _flag_on(STALE_ENV)


def stale_tol():
    try:
        return int(os.environ.get("QDB_STALE_TOL", "2") or 2)
    except ValueError:
        return 2


def last_state():
    """가장 최근 조회의 4상태(진단·시험용)."""
    return dict(_LAST)


def _note(state, reason="", source="", db_count=None, fs_count=None):
    _LAST.update({"state": state, "reason": reason, "source": source,
                  "db_count": db_count, "fs_count": fs_count})


def _default_db() -> pathlib.Path:
    env_db = os.environ.get("QUEUE_DB_PATH")
    if env_db:
        return pathlib.Path(env_db)
    home = pathlib.Path.home()
    if (home / ".hermes/local_queue").exists() and (home / ".hermes/state/queue.db").exists():
        return home / ".hermes/state/queue.db"
    fb = pathlib.Path("/home/fred9303/.hermes/state/queue.db")
    return fb if fb.exists() else home / ".hermes/state/queue.db"


def _default_root() -> pathlib.Path:
    home = pathlib.Path.home()
    p = home / ".hermes/local_queue/백로그_큐"
    if p.exists():
        return p
    return pathlib.Path("/home/fred9303/.hermes/local_queue/백로그_큐")


# ── 두 출처 읽기: 실패(None)와 0건을 구분한다 ────────────────────────────────
def _db_counts(db_path: pathlib.Path | None = None):
    """(counts|None, reason) — DB 를 못 읽은 것과 '티켓 0건'을 구분한다."""
    db = pathlib.Path(db_path) if db_path else _default_db()
    try:
        if not db.exists():
            return None, "db_missing:%s" % db
        if db.stat().st_size == 0:
            return None, "db_empty:%s" % db
    except OSError as e:
        return None, "db_stat_error:%s" % str(e)[:100]
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
        try:
            return {str(s): int(n) for s, n in con.execute(
                "SELECT status, count(*) FROM tickets GROUP BY status")}, ""
        finally:
            con.close()
    except Exception as e:  # noqa: BLE001 — 실패를 '0건'으로 바꾸지 않고 호출부가 상태로 판정한다
        return None, "db_query_error:%s" % str(e)[:120]


def _db_paths(r: pathlib.Path, status: str, db_path: pathlib.Path | None = None):
    """DB 목록. 못 읽으면 None(빈 목록과 구분)."""
    counts, _reason = _db_counts(db_path)
    if counts is None:
        return None
    db = pathlib.Path(db_path) if db_path else _default_db()
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
        try:
            rows = [row[0] for row in con.execute(
                "SELECT filename FROM tickets WHERE status=? ORDER BY filename", (status,))]
        finally:
            con.close()
    except Exception:  # noqa: BLE001
        return None
    return [r / rel for rel in rows
            if ".bak" not in pathlib.Path(rel).name and not pathlib.Path(rel).name.startswith(".")
            and (r / rel).is_file()]


def _qsv():
    """파일 정본을 세는 규칙의 정본(queue_ssot_view) — 같은 폴더를 다르게 세지 않는다."""
    try:
        from zr_modules import queue_ssot_view as _view  # noqa: PLC0415
        return _view
    except Exception:  # noqa: BLE001 — 없으면 아래 자체 규칙으로 폴백
        return None


def _fs_paths(r: pathlib.Path, status: str):
    """파일 정본(.md) 목록. 폴더가 없거나 못 읽으면 None(=모름 · 빈 목록과 구분).

    261230: 세는 규칙은 queue_ssot_view.list_files 와 같다(대기·제안함=맨위, 보류=맨위+활성하위,
    진행중=담당하위). 규칙이 다르면 같은 폴더를 DB(전체)와 파일(얕게)로 다르게 세어 STALE 이 거짓이 된다.
    """
    sub = r / status
    if not sub.is_dir():
        return None
    view = _qsv()
    if view is not None and hasattr(view, "list_files"):
        try:
            return sorted(pathlib.Path(x) for x in view.list_files(status, r))
        except Exception:  # noqa: BLE001 — 정본 헬퍼 실패는 아래 자체 규칙으로
            pass
    out = []
    try:
        for dirpath, dirs, filenames in os.walk(sub):
            if status in ("대기", "제안함") and pathlib.Path(dirpath) != sub:
                continue
            if status == "진행중":
                dirs[:] = [d for d in dirs if not d.startswith("_")]
            for fn in sorted(filenames):
                if fn.endswith(".md") and ".bak" not in fn and not fn.startswith("."):
                    out.append(pathlib.Path(dirpath) / fn)
    except OSError:
        return None
    return sorted(out)


_FS_CACHE = {}


def _fs_cache_ttl():
    try:
        return max(0.0, float(os.environ.get("QDB_FS_CACHE_TTL", "10") or 10))
    except ValueError:
        return 10.0


def _fs_count(status: str, root=None):
    """파일 정본의 '정본 수'. 폴더가 없거나 못 읽으면 None(=모름 · 0건과 구분).

    queue_db 는 사본을 1행만 세므로, 파일 쪽도 queue_ssot_view.read_counts() 의 정본 수를 쓴다.
    비용: 정본 집계가 수백 ms(콜드)라 짧게(TTL 기본 10초) 재사용한다 — 대기 수가 3초 늦는 것은
    '대기 없음'을 거짓으로 답하는 것보다 낫다. 즉시 끄기: QDB_FS_CACHE_TTL=0.
    """
    import time as _t
    r = pathlib.Path(root) if root else _default_root()
    key = (str(r), status)
    ttl = _fs_cache_ttl()
    hit = _FS_CACHE.get(key)
    if hit is not None and ttl > 0 and (_t.time() - hit[0]) <= ttl:
        return hit[1]
    view = _qsv()
    if view is not None and hasattr(view, "read_counts"):
        try:
            rc = view.read_counts(r) or {}
            if str(rc.get("source") or "") == "fs_ssot" and status in rc:
                v = rc.get(status)
                val = None if v is None else int(v)
                _FS_CACHE[key] = (_t.time(), val)
                return val
        except Exception:  # noqa: BLE001 — 정본 헬퍼 실패는 아래 자체 규칙으로
            pass
    p = _fs_paths(r, status)
    val = None if p is None else len(p)
    _FS_CACHE[key] = (_t.time(), val)
    return val


# ── 4상태 조회 ──────────────────────────────────────────────────────────────
def counts_state(db_path: pathlib.Path | None = None, root=None) -> dict:
    """{'state','counts','db_counts','fs_counts','reason','source'}"""
    counts, reason = _db_counts(db_path)
    fs = {s: _fs_count(s, root) for s in STALE_STATUSES} if stale_check_on() else {}
    if counts is None:
        have = {s: v for s, v in fs.items() if v is not None}
        if have:
            _note(STALE, reason + "|fs_fallback", "fs", None, have)
            return {"state": STALE, "counts": dict(have), "db_counts": {},
                    "fs_counts": have, "reason": reason + "|fs_fallback", "source": "fs"}
        _note(ERROR, reason + "|fs_unreadable", "none")
        return {"state": ERROR, "counts": {}, "db_counts": {}, "fs_counts": {},
                "reason": reason + "|fs_unreadable", "source": "none"}
    drift, merged = [], dict(counts)
    for s, v in fs.items():
        if v is None:
            continue
        if abs(int(counts.get(s, 0)) - v) > stale_tol():
            drift.append("%s db=%d fs=%d" % (s, int(counts.get(s, 0)), v))
            merged[s] = v  # 파일이 정본 — 지금 실제로 집을 수 있는 수
    if drift:
        _note(STALE, "|".join(drift), "db+fs", counts, fs)
        return {"state": STALE, "counts": merged, "db_counts": counts, "fs_counts": fs,
                "reason": "|".join(drift), "source": "db+fs"}
    state = FOUND if merged else NOT_FOUND
    _note(state, "", "db", counts, fs)
    return {"state": state, "counts": merged, "db_counts": counts, "fs_counts": fs,
            "reason": "", "source": "db"}


def count_status_state(status: str, root=None, db_path: pathlib.Path | None = None) -> dict:
    """{'state','count','reason','source','db_count','fs_count'} — ERROR 면 count=-1(모름)."""
    counts, reason = _db_counts(db_path)
    fs = _fs_count(status, root)
    if counts is not None:
        dbn = int(counts.get(status, 0))
        if fs is None or abs(dbn - fs) <= stale_tol():
            state = FOUND if dbn > 0 else NOT_FOUND
            _note(state, "" if fs is not None else "fs_unreadable", "db", dbn, fs)
            return {"state": state, "count": dbn, "reason": "" if fs is not None else "fs_unreadable",
                    "source": "db", "db_count": dbn, "fs_count": fs}
        _note(STALE, "db=%d fs=%d" % (dbn, fs), "db+fs", dbn, fs)
        return {"state": STALE, "count": fs, "reason": "db=%d fs=%d" % (dbn, fs),
                "source": "db+fs", "db_count": dbn, "fs_count": fs}
    if fs is not None:
        _note(STALE, reason + "|fs_fallback", "fs", None, fs)
        return {"state": STALE, "count": fs, "reason": reason + "|fs_fallback",
                "source": "fs", "db_count": None, "fs_count": fs}
    _note(ERROR, reason + "|fs_unreadable", "none", None, None)
    return {"state": ERROR, "count": -1, "reason": reason + "|fs_unreadable",
            "source": "none", "db_count": None, "fs_count": None}


def list_paths_state(root=None, status: str = "대기", db_path: pathlib.Path | None = None) -> dict:
    """{'state','paths','reason','source','db_count','fs_count'} — DB·폴더 둘 다 못 읽으면 ERROR."""
    r = pathlib.Path(root) if root else _default_root()
    counts, reason = _db_counts(db_path)
    db_paths = _db_paths(r, status, db_path) if counts is not None else None
    fs_paths = _fs_paths(r, status)
    fs_n = None if fs_paths is None else len(fs_paths)
    if db_paths is not None:
        if fs_n is None or abs(len(db_paths) - fs_n) <= stale_tol():
            state = FOUND if db_paths else NOT_FOUND
            _note(state, "" if fs_n is not None else "fs_unreadable", "db", len(db_paths), fs_n)
            return {"state": state, "paths": db_paths, "reason": "",
                    "source": "db", "db_count": len(db_paths), "fs_count": fs_n}
        _note(STALE, "db=%d fs=%d" % (len(db_paths), fs_n), "db+fs", len(db_paths), fs_n)
        return {"state": STALE, "paths": fs_paths, "reason": "db=%d fs=%d" % (len(db_paths), fs_n),
                "source": "db+fs", "db_count": len(db_paths), "fs_count": fs_n}
    if fs_paths is not None:
        why = (reason or "db_unreadable") + "|fs_fallback"
        _note(STALE, why, "fs", None, fs_n)
        return {"state": STALE, "paths": fs_paths, "reason": why,
                "source": "fs", "db_count": None, "fs_count": fs_n}
    why = (reason or "db_unreadable") + "|fs_unreadable"
    _note(ERROR, why, "none", None, None)
    return {"state": ERROR, "paths": [], "reason": why,
            "source": "none", "db_count": None, "fs_count": None}


# ── 공개 함수 (기존 모양 유지 · 4상태 존중) ──────────────────────────────────
def counts_all(db_path: pathlib.Path | None = None, root=None) -> dict[str, int]:
    """상태별 건수. ERROR 면 {} 를 돌려주되 last_state() 는 ERROR — 구분은 counts_state() 로."""
    if not four_state_on():
        counts, reason = _db_counts(db_path)
        if counts is None:
            print(f"[qdb_query] counts_all warn: {reason}", file=sys.stderr)
            return {}
        return counts
    return dict(counts_state(db_path, root).get("counts") or {})


def count_status(status: str, root: pathlib.Path | None = None, db_path: pathlib.Path | None = None) -> int:
    """대기/진행중 등 건수. 4상태 모드에서 ERROR 는 0 이 아니라 -1(모름)."""
    if not four_state_on():
        counts, reason = _db_counts(db_path)
        if counts:
            return int(counts.get(status, 0))
        if counts is None:
            print(f"[qdb_query] count_status warn ({status}): {reason}", file=sys.stderr)
        fs = _fs_count(status, root)
        return 0 if fs is None else fs
    return int(count_status_state(status, root, db_path)["count"])


def list_paths(root: pathlib.Path | str | None = None, status: str = "대기",
               db_path: pathlib.Path | None = None) -> list[pathlib.Path]:
    """대기/진행중 티켓 경로. 4상태 모드에서 DB·폴더 둘 다 못 읽으면 QueueQueryError —
    빈 목록(=대기 없음)으로 조용히 답하지 않는다."""
    if not four_state_on():
        r = pathlib.Path(root) if root else _default_root()
        counts, reason = _db_counts(db_path)
        paths = _db_paths(r, status, db_path) if counts is not None else None
        if paths is not None:
            return paths
        if counts is None:
            print(f"[qdb_query] list_paths warn ({status}): {reason}", file=sys.stderr)
        fs = _fs_paths(r, status)
        return [] if fs is None else fs
    st = list_paths_state(root, status, db_path)
    if st["state"] == ERROR:
        raise QueueQueryError("queue 조회 실패(ERROR) status=%s reason=%s — 결과 없음(NOT_FOUND)으로 다루지 않습니다"
                              % (status, st.get("reason") or "unknown"))
    return st["paths"]


def queue_states(statuses=STALE_STATUSES, root=None, db_path=None) -> dict:
    """상태별 4상태 요약(1줄 진단·시험용)."""
    return {s: count_status_state(s, root, db_path) for s in statuses}


def plan_report(*extra_args):
    """261227-TOOLS-81-100-TOP6-WIRE #92: queue_db_plan.py(EXPLAIN QUERY PLAN 점검) 위임 실행.

    운영 queue.db 는 읽기 전용으로만 열고 제안 리포트(~/.hermes/state/queue_db_plan_report.{json,md})를
    갱신한다. 인덱스 생성은 /tmp 복사본에서만(운영 DB 무변경).
    """
    import subprocess
    script = pathlib.Path(__file__).with_name("queue_db_plan.py")
    return subprocess.run([sys.executable, str(script), *extra_args]).returncode


def _main(argv=None):
    import json
    a = list(sys.argv[1:] if argv is None else argv)
    if not a or a[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if a[0] in ("--state", "-s"):
        st = a[1] if len(a) > 1 else "대기"
        print(json.dumps({"status": st, "query": count_status_state(st),
                          "paths": list_paths_state(None, st)}, ensure_ascii=False, default=str))
        return 0
    if a[0] == "--states":
        print(json.dumps({"counts": counts_state(), "queue": queue_states()},
                         ensure_ascii=False, default=str))
        return 0
    print("unknown command: %s (--state <상태> | --states)" % a[0], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(_main())
