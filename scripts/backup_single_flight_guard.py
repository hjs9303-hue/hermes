#!/usr/bin/env python3
"""Single-flight flock, daily-done marker, and delete=0 staging quarantine planner (pure stdlib)."""
import fcntl
import hashlib
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, List


KST = timezone(timedelta(hours=9))
DEFAULT_LOCK = Path.home() / ".hermes/state/hermes_weekly_backup.lock"
DEFAULT_MARKER = Path.home() / ".hermes/state/hermes_weekly_backup_done.json"




def _kst_today() -> str:
    return datetime.now(KST).strftime("%Y-%m-%d")




def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()




def _atomic_write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as tf:
            json.dump(payload, tf, ensure_ascii=False, indent=2, sort_keys=True)
            tf.flush()
            os.fsync(tf.fileno())
        os.replace(tmp, path)
    except Exception:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise




def should_skip_start(
    marker_path: Path = DEFAULT_MARKER,
    lock_path: Path = DEFAULT_LOCK,
    today: str = None,
) -> Dict[str, Any]:
    """Return skip=True if already running (flock held) or today's verified backup already succeeded."""
    if os.environ.get("BACKUP_SINGLE_FLIGHT_V1", "1") == "0":
        return {"skip": False, "reason": "flag_off_rollback"}


    cur_day = today or _kst_today()
    lock_path.parent.mkdir(parents=True, exist_ok=True)


    # 1) Non-blocking flock check
    with lock_path.open("a+") as lf:
        try:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"skip": True, "reason": "already_running_flock_held"}
        finally:
            try:
                fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
            except Exception:
                pass


    # 2) Same-day verified success marker check
    if marker_path.exists():
        try:
            m = json.loads(marker_path.read_text(encoding="utf-8"))
            if m.get("date_kst") == cur_day and m.get("verified_restore") is True and m.get("rc") == 0:
                return {"skip": True, "reason": "already_completed_today", "artifact": m.get("artifact")}
        except Exception:
            return {"skip": False, "reason": "marker_corrupt_allow_check"}


    return {"skip": False, "reason": "ok_to_run"}




def record_verified_completion(
    artifact_path: Path,
    rc: int,
    verified_restore: bool,
    marker_path: Path = DEFAULT_MARKER,
    lock_path: Path = DEFAULT_LOCK,
    today: str = None,
) -> Dict[str, Any]:
    if os.environ.get("BACKUP_SINGLE_FLIGHT_V1", "1") == "0":
        return {"saved": False, "reason": "flag_off_rollback"}
    if not isinstance(rc, int) or isinstance(rc, bool) or rc != 0 or not verified_restore:
        return {"saved": False, "reason": "strict_completion_not_met"}
    if not artifact_path.exists() or not artifact_path.is_file():
        return {"saved": False, "reason": "artifact_missing"}


    payload = {
        "date_kst": today or _kst_today(),
        "ts": time.time(),
        "rc": 0,
        "verified_restore": True,
        "artifact": str(artifact_path),
        "size_bytes": artifact_path.stat().st_size,
        "sha256": _sha256_file(artifact_path),
    }
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        try:
            _atomic_write_json(marker_path, payload)
        finally:
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
    return {"saved": True, "payload": payload}




def plan_staging_quarantine(
    staging_files: List[Path],
    keep_latest: int = 2,
    latest_verified_artifact: str = None,
) -> Dict[str, Any]:
    """delete=0 planner: never unlink, only classify KEEP vs QUARANTINE_CANDIDATE."""
    if not latest_verified_artifact:
        return {"keep": [str(p) for p in staging_files], "quarantine": [], "reason": "no_verified_receipt_hold"}


    existing = [p for p in staging_files if p.exists() and p.is_file()]
    existing.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    keep = existing[:keep_latest]
    quarantine = []
    for p in existing[keep_latest:]:
        if str(p) == latest_verified_artifact:
            keep.append(p)
        else:
            quarantine.append(str(p))
    return {
        "keep": [str(p) for p in keep],
        "quarantine": quarantine,
        "reason": "ok_move_only_no_delete",
    }




def _selftest() -> int:
    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        lock = td_p / "b.lock"
        marker = td_p / "done.json"
        art1 = td_p / "bk1.tar.gz"
        art2 = td_p / "bk2.tar.gz"
        art3 = td_p / "bk3.tar.gz"
        for idx, p in enumerate((art1, art2, art3)):
            p.write_text(f"backup-{idx}\n", encoding="utf-8")
            os.utime(p, (1000 + idx * 10, 1000 + idx * 10))


        assert should_skip_start(marker, lock, "2026-12-28")["skip"] is False
        assert record_verified_completion(art3, 0, False, marker, lock, "2026-12-28")["saved"] is False
        assert record_verified_completion(art3, 0, True, marker, lock, "2026-12-28")["saved"] is True
        assert should_skip_start(marker, lock, "2026-12-28")["reason"] == "already_completed_today"
        assert should_skip_start(marker, lock, "2026-12-29")["skip"] is False


        # Active flock test
        with lock.open("a+") as lf:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
            assert should_skip_start(marker, lock, "2026-12-29")["reason"] == "already_running_flock_held"
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)


        q = plan_staging_quarantine([art1, art2, art3], keep_latest=2, latest_verified_artifact=str(art3))
        assert str(art1) in q["quarantine"] and str(art3) in q["keep"]
        assert plan_staging_quarantine([art1, art2, art3], 2, None)["quarantine"] == []
    print("SELFTEST_OK backup_single_flight_guard")
    return 0




if __name__ == "__main__":
    if "--selftest" in sys.argv:
        raise SystemExit(_selftest())
    raise SystemExit("Usage: backup_single_flight_guard.py --selftest")
