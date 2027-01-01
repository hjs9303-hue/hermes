#!/usr/bin/env python3
"""0-token NAS mount, capacity & stale lock scanner (#15 in state/scan_registry.json).
STRICT SAFETY: never reads or lists /mnt/nas_10tb/인우."""
import json, os, pathlib, shutil, sys, time

H = pathlib.Path.home() / ".hermes"

def _mount_info(path_str: str) -> dict:
    p = pathlib.Path(path_str)
    if not p.exists():
        return {"mounted": False}
    try:
        is_m = os.path.ismount(path_str)
        du = shutil.disk_usage(path_str)
        used_pct = round(du.used * 100.0 / du.total, 1) if du.total else 0.0
        free_gb = round(du.free / (1024 ** 3), 1)
        return {"mounted": is_m, "used_pct": used_pct, "free_gb": free_gb}
    except Exception as e:
        return {"mounted": False, "err": type(e).__name__}

def main() -> int:
    nas_10tb = _mount_info("/mnt/nas_10tb")
    nas_4tb = _mount_info("/mnt/nas_4tb")
    u4 = float(nas_4tb.get("used_pct") or 0.0) if nas_4tb.get("mounted") else 0.0
    nas_4tb_alert = "CRIT>=80%" if u4 >= 80.0 else ("WARN>=78%" if u4 >= 78.0 else "OK")

    # Check stale *.lock files inside ~/.hermes/state older than 6 hours
    stale_locks = []
    now = time.time()
    st_dir = H / "state"
    if st_dir.exists():
        for lp in sorted(st_dir.glob("*.lock")):
            try:
                age_h = (now - lp.stat().st_mtime) / 3600.0
                if age_h >= 6.0:
                    stale_locks.append({"file": lp.name, "age_h": round(age_h, 1)})
            except OSError:
                pass

    # 261231-786 체크2: 미마운트/용량경보/오래된잠금 있어도 ok없음+rc0 거짓통과 금지.
    # 롤백 NAS_MOUNT_HONEST_V1=0 (구 상시 rc0, ok/status/hits는 유지). JSON 상세는 그대로.
    seen = int(bool(nas_10tb.get("mounted"))) + int(bool(nas_4tb.get("mounted")))
    hits = (2 - seen) + (0 if nas_4tb_alert == "OK" else 1) + len(stale_locks)
    honest = os.getenv("NAS_MOUNT_HONEST_V1", "1") != "0"
    out = {
        "scanner": "nas-mount-scan",
        "ok": (hits == 0) if honest else True,
        "status": ("NOT_SEEN" if seen == 0 else ("HITS" if hits else "OK")) if honest else "OK",
        "hits": hits,
        "nas_10tb": nas_10tb,
        "nas_4tb": nas_4tb,
        "nas_4tb_alert": nas_4tb_alert,
        "stale_state_locks": stale_locks[:10],
        "stale_lock_count": len(stale_locks),
    }
    print(json.dumps(out, ensure_ascii=False))
    if not honest:
        return 0
    return 2 if seen == 0 else (1 if hits else 0)

if __name__ == "__main__":
    sys.exit(main())

# SSOT_DATA_CORE_V1: read canonical NAS mounts & forbidden paths from data_core.json
def _load_data_core():
    import json as _j, pathlib as _p
    return _j.loads((_p.Path.home() / ".hermes" / "state" / "data_core.json").read_text(encoding="utf-8"))
