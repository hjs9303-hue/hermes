#!/usr/bin/env python3
"""Unified 0-token performance & load scanner (shared standard: skills/perf-bug-scan/SKILL.md).
Usage:
  python3 ~/.hermes/scripts/perf_bug_scan.py
  python3 ~/.hermes/scripts/perf_bug_scan.py --json
"""
import collections
import json
import os
import pathlib
import re
import sqlite3
import sys
import time
import urllib.request


def _resolve_hermes_home() -> pathlib.Path:
    env_h = os.environ.get("HERMES_HOME")
    if env_h and pathlib.Path(env_h).exists():
        return pathlib.Path(env_h)
    home = pathlib.Path.home()
    if (home / ".hermes/scripts").exists():
        return home / ".hermes"
    fb = pathlib.Path("/home/fred9303/.hermes")
    return fb if fb.exists() else home / ".hermes"


H = _resolve_hermes_home()
LOAD_THRESHOLD = 15.0
BLOATED_MB = 100
STALE_TMP_DAYS = 7
SLOW_MS_THRESHOLD = 500


def _check_load_and_exec(hits: dict, now: float) -> None:
    try:
        import load_gate as _lg_pbs
        l1, _l5raw, l15 = _lg_pbs.raw_loads()
        l5 = float(_lg_pbs.check(persist=False).get("load1") or _l5raw)
        if l5 >= LOAD_THRESHOLD or (l1 >= LOAD_THRESHOLD and l15 >= LOAD_THRESHOLD * 0.8):
            hits["sustained_high_load"].append(f"loadavg={l1:.2f},{l5:.2f},{l15:.2f}")
    except Exception:
        pass

    exec_pat = re.compile(r"/exec\b.*?(?:50MB|50M|100MB|100M|\.zip|\.tar\.gz|\.img)", re.I)
    for sp in sorted((H / "scripts").glob("*.py"))[:200]:
        try:
            src = sp.read_text(encoding="utf-8", errors="ignore")
            if "/exec" in src and exec_pat.search(src) and "rclone" not in src:
                hits["large_file_exec_transfer"].append(sp.name)
        except OSError:
            pass

    log_dir = H / "logs"
    if log_dir.exists():
        for lp in sorted(log_dir.glob("*bridge*.log")):
            try:
                if now - lp.stat().st_mtime > 86400:
                    continue
                tail = lp.read_text(encoding="utf-8", errors="ignore")[-4000:]
                if "/exec" in tail and ("413" in tail or "too large" in tail.lower()):
                    hits["large_file_exec_transfer"].append(f"log:{lp.name}")
            except OSError:
                pass


def _check_bloated_files(hits: dict) -> None:
    """Detect >=100MB log or cache files and suggest rotation/archive (delete=0)."""
    threshold_bytes = BLOATED_MB * 1024 * 1024
    for sub in ("logs", "cache"):
        base = H / sub
        if not base.exists():
            continue
        for root, dirs, files in os.walk(base):
            rel_depth = len(pathlib.Path(root).relative_to(base).parts)
            if rel_depth >= 3:
                dirs[:] = []
                continue
            for fn in files:
                fp = pathlib.Path(root) / fn
                try:
                    sz = fp.stat().st_size
                    if sz >= threshold_bytes:
                        mb = sz // (1024 * 1024)
                        hits["bloated_log_or_cache_100mb"].append(f"{sub}/{fp.relative_to(base)}:{mb}MB(rotate/archive)")
                except OSError:
                    pass


def _check_stale_tmp(hits: dict, now: float) -> None:
    """List ~/.hermes/tmp_* entries unused for 7+ days (cleanup candidates, delete=0)."""
    cutoff = now - STALE_TMP_DAYS * 86400
    for p in sorted(H.glob("tmp_*")):
        try:
            st = p.stat()
            if st.st_mtime < cutoff:
                days = int((now - st.st_mtime) // 86400)
                kind = "dir" if p.is_dir() else "file"
                hits["stale_tmp_7d"].append(f"{p.name}({kind},{days}d)")
        except OSError:
            pass


def _check_slow_sqlite_and_api(hits: dict) -> None:
    """Probe key SQLite DBs and local API endpoints for slow/locked responses."""
    for db_rel in ("state/queue.db", "state/tickets_wal.db"):
        db_p = H / db_rel
        if not db_p.exists():
            continue
        t0 = time.monotonic()
        try:
            conn = sqlite3.connect(str(db_p), timeout=2.0)
            try:
                conn.execute("SELECT 1").fetchone()
            finally:
                conn.close()
            ms = int((time.monotonic() - t0) * 1000)
            if ms >= SLOW_MS_THRESHOLD:
                hits["slow_sqlite_or_api"].append(f"sqlite:{db_p.name}:{ms}ms")
        except Exception as exc:
            hits["slow_sqlite_or_api"].append(f"sqlite:{db_p.name}:{type(exc).__name__}")

    for name, url in (("bridge", "http://127.0.0.1:8090/ping"), ("dashboard", "http://127.0.0.1:8082/api/system-health")):
        t0 = time.monotonic()
        try:
            with urllib.request.urlopen(url, timeout=1.5) as r:
                _ = r.status
            ms = int((time.monotonic() - t0) * 1000)
            if ms >= SLOW_MS_THRESHOLD:
                hits["slow_sqlite_or_api"].append(f"api:{name}:{ms}ms")
        except Exception as exc:
            hits["slow_sqlite_or_api"].append(f"api:{name}:{type(exc).__name__}")


def run_scan() -> dict:
    t0 = time.monotonic()
    hits = collections.defaultdict(list)
    now = time.time()

    _check_load_and_exec(hits, now)
    _check_bloated_files(hits)
    _check_stale_tmp(hits, now)
    _check_slow_sqlite_and_api(hits)

    keys = (
        "sustained_high_load",
        "large_file_exec_transfer",
        "bloated_log_or_cache_100mb",
        "stale_tmp_7d",
        "slow_sqlite_or_api",
    )
    elapsed_ms = int((time.monotonic() - t0) * 1000)
    return {
        # 261231-786 체크2: 적발 있으면 ok=False (롤백 BUG_SCAN_HONEST_V1=0)
        "ok": os.getenv("BUG_SCAN_HONEST_V1", "1") == "0" or sum(len(hits[k]) for k in keys) == 0,
        "elapsed_ms": elapsed_ms,
        "counts": {k: len(hits[k]) for k in keys},
        "samples": {k: hits[k][:10] for k in keys},
    }


def main() -> int:
    as_json = "--json" in sys.argv[1:]
    res = run_scan()
    if as_json:
        print(json.dumps(res, ensure_ascii=False))
    else:
        print(f"PERF_BUG_SCAN ok={res['ok']} elapsed={res['elapsed_ms']}ms")
        for k, v in res["counts"].items():
            print(f"  [{k}] {v}")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
