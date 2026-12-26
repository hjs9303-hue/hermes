#!/usr/bin/env python3
"""state.db health check: deleted-but-open detection + size sanity."""
import subprocess
import os
import sys
from pathlib import Path

PROFILE = sys.argv[1] if len(sys.argv) > 1 else "jiwoo_hermes_bot"
STATE_DB = Path(f"/home/fred9303/.hermes/profiles/{PROFILE}/state.db")
MIN_SIZE_BYTES = 1024  # 1KB minimum; healthy operational DB is MB-range

issues = []

# 1. deleted-but-open must be checked BEFORE exists(),
#    because the path may be unlinked while fd is still held.
try:
    result = subprocess.run(
        ["lsof", "+L1", str(STATE_DB)],
        capture_output=True, text=True, timeout=10
    )
    lines = [l for l in result.stdout.strip().splitlines()
             if l and str(STATE_DB) in l and "(deleted)" in l]
    if not lines and not STATE_DB.exists():
        # file is gone from filesystem; scan all deleted fds for this path
        result = subprocess.run(
            ["lsof", "+L1"], capture_output=True, text=True, timeout=10
        )
        lines = [l for l in result.stdout.strip().splitlines()
                 if l and str(STATE_DB) in l and "(deleted)" in l]
    if lines:
        issues.append(f"DELETED_OPEN: {len(lines)} fd(s) on deleted inode")
except Exception as e:
    issues.append(f"LSOF_ERROR: {e}")

# 2. existence
if not STATE_DB.exists():
    issues.append(f"MISSING: {STATE_DB}")
    print(f"FAIL|{PROFILE}|state.db|{'; '.join(issues)}")
    sys.exit(1)

# 3. size
size = STATE_DB.stat().st_size
if size < MIN_SIZE_BYTES:
    issues.append(f"TOO_SMALL: {size} bytes (min {MIN_SIZE_BYTES})")

if issues:
    print(f"FAIL|{PROFILE}|state.db|{'; '.join(issues)}")
    sys.exit(1)

print(f"PASS|{PROFILE}|state.db|size={size} bytes|no deleted-open fds")

# 261226-ZG-V1-3WIRE: Z03 WAL 비대 감시(경고 전용, 종료코드 불변)
if os.getenv("Z03_WIRE_V1", "1") != "0":
    try:
        if "/home/fred9303/.hermes/scripts" not in sys.path:
            sys.path.insert(0, "/home/fred9303/.hermes/scripts")
        import json as _json
        import zero_guards_top10 as _zgt
        _sp = Path("/home/fred9303/.hermes/state/z03_wal_streak.json")
        try:
            _st = _json.loads(_sp.read_text(encoding="utf-8"))
        except Exception:
            _st = {}
        _key = f"{PROFILE}:{STATE_DB}"
        _prev = int((_st.get(_key) or {}).get("consecutive_hits", 0))
        _w = _zgt.check_z03_sqlite_wal(STATE_DB, consecutive_hits=_prev)
        _now_hits = int((_w.get("metrics") or {}).get("consecutive_hits", 0))
        _st[_key] = {"consecutive_hits": _now_hits, "checked_at": _w.get("checked_at")}
        try:
            _sp.parent.mkdir(parents=True, exist_ok=True)
            _tmp = _sp.with_suffix(".tmp")
            _tmp.write_text(_json.dumps(_st, ensure_ascii=False), encoding="utf-8")
            os.replace(_tmp, _sp)
        except Exception:
            pass
        if _w.get("status") == "WARN":
            print(f"WARN|{PROFILE}|state.db|Z03_WAL: {_w.get('summary')}", file=sys.stderr)
    except Exception:
        pass

