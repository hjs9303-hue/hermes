#!/usr/bin/env python3
"""0토큰 NAS 용량·백업 0바이트 감시. 이상 시에만 알림 한 줄을 출력한다."""
import argparse, json, os, shutil, sys, tempfile
from datetime import date

MOUNTS = ["/mnt/nas_10tb", os.path.expanduser("~")]
BACKUP_DIRS = [os.path.expanduser("~/.hermes/services/runtime/dashboard/backups"),
               "/mnt/nas_10tb/hermes/99_시스템_운영_백업"]
OUT = os.path.expanduser("~/.hermes/services/runtime/dashboard/nas_watch.json")
BACKUP_HINTS = ("backup", "백업", ".bak", "snapshot")

def disk(path):
    try:
        u = shutil.disk_usage(path)
    except OSError:
        return {"path": path, "error": "unavailable"}
    return {"path": path, "total_gb": round(u.total / 1e9, 1),
            "used_gb": round(u.used / 1e9, 1), "free_gb": round(u.free / 1e9, 1),
            "used_pct": round(u.used / u.total * 100, 1) if u.total else None}

def zero_byte_backups(dirs, limit=50):
    found, scanned = [], 0
    for base in dirs:
        if not os.path.isdir(base):
            continue
        for root, _d, files in os.walk(base):
            for name in files:
                scanned += 1
                if not any(h in (root + "/" + name).lower() for h in BACKUP_HINTS):
                    continue
                p = os.path.join(root, name)
                try:
                    if os.path.getsize(p) == 0:
                        found.append(p)
                except OSError:
                    continue
                if len(found) >= limit:
                    return found, scanned
    return found, scanned

def check(mounts=MOUNTS, backup_dirs=BACKUP_DIRS, threshold=90.0):
    disks = [disk(m) for m in mounts]
    zeros, scanned = zero_byte_backups(backup_dirs)
    alerts = []
    for d in disks:
        if d.get("used_pct") is not None and d["used_pct"] >= threshold:
            alerts.append(f"디스크 {d['path']} 사용률 {d['used_pct']}% (임계 {threshold}%)")
        if d.get("error"):
            alerts.append(f"디스크 {d['path']} 확인 불가")
    if zeros:
        alerts.append(f"백업 0바이트 파일 {len(zeros)}건")
    return {"date": date.today().isoformat(), "threshold_pct": threshold,
            "disks": disks, "backup_scanned": scanned,
            "zero_byte_backups": zeros, "alerts": alerts, "ok": not alerts}

def self_test():
    with tempfile.TemporaryDirectory() as td:
        b = os.path.join(td, "backup"); os.makedirs(b)
        open(os.path.join(b, "a.bak"), "w").close()
        open(os.path.join(b, "c.bak"), "w").write("x")
        r = check([td], [b], threshold=101.0)
        assert len(r["zero_byte_backups"]) == 1 and not r["ok"], r
        r2 = check([td], [os.path.join(td, "none")], threshold=101.0)
        assert r2["ok"], r2
    print("self-test ok")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", default=OUT)
    ap.add_argument("--threshold", type=float, default=90.0)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        self_test(); return 0
    r = check(threshold=a.threshold)
    tmp = a.output + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, indent=1)
    os.replace(tmp, a.output)
    if r["alerts"]:
        print("[NAS감시] " + "; ".join(r["alerts"]))
    else:
        print(json.dumps({"ok": True, "disks": r["disks"],
                          "backup_scanned": r["backup_scanned"]}, ensure_ascii=False))
    print("output:", a.output)
    return 0 if r["ok"] else 1

if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_nas_watch', 1, True)
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
