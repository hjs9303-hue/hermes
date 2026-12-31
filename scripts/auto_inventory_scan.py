#!/usr/bin/env python3
"""auto_inventory_scan.py — 0-token full N100 asset registry builder (delete=0, read-only scan)."""
import os, json, time, glob, stat, subprocess, tempfile, datetime

def main():
    if os.environ.get("AUTO_INVENTORY_V1", "1") == "0":
        print(json.dumps({"status": "DISABLED_BY_ENV", "wrote": False}))
        return 0
    t0 = time.monotonic()
    H = os.path.expanduser("~/.hermes")
    HOME = os.path.expanduser("~")
    now = time.time()
    D30 = 30 * 86400
    D7 = 7 * 86400

    # Read crontab once (for LIVE_ON tagging, never storing secrets)
    cron_txt = subprocess.run(["crontab", "-l"], capture_output=True, text=True).stdout
    cron_lines = [l.strip() for l in cron_txt.splitlines() if l.strip() and not l.strip().startswith("#")]
    cron_blob = "\n".join(cron_lines)

    # Read stats_core once (read-only)
    sc_path = os.path.join(H, "scripts", "stats_core.py")
    sc_txt = open(sc_path, encoding="utf-8", errors="ignore").read() if os.path.exists(sc_path) else ""

    # Read systemd user units once (active names)
    su = subprocess.run(["systemctl", "--user", "list-units", "--type=service,timer", "--state=active", "--no-legend", "--plain"],
                        capture_output=True, text=True).stdout
    active_units = sorted([ln.split()[0] for ln in su.splitlines() if ln.strip()])

    entries = []
    counts = {"LIVE_ON": 0, "ACTIVE_RECENT": 0, "STAGED": 0, "ORPHAN_30D": 0, "ZERO_BYTE": 0, "IDLE_7D_30D": 0}

    def tag_file(p, kind, base_name):
        st = os.stat(p)
        age_s = max(0.0, now - st.st_mtime)
        mode = oct(stat.S_IMODE(st.st_mode))
        in_cron = (base_name in cron_blob) or (base_name.replace(".py", "") in cron_blob)
        in_sc = (base_name in sc_txt) or (base_name.replace(".py", "") in sc_txt)
        if st.st_size == 0:
            tag = "ZERO_BYTE"
        elif in_cron or in_sc:
            tag = "LIVE_ON"
        elif age_s <= D7:
            tag = "ACTIVE_RECENT"
        elif age_s >= D30:
            tag = "ORPHAN_30D"
        else:
            tag = "IDLE_7D_30D"
        counts[tag] += 1
        entries.append({
            "kind": kind,
            "name": base_name,
            "size": st.st_size,
            "mode": mode,
            "age_d": round(age_s / 86400.0, 1),
            "in_cron": in_cron,
            "in_stats_core": in_sc,
            "tag": tag,
        })

    # 1. scripts/*.py
    for p in sorted(glob.glob(os.path.join(H, "scripts", "*.py"))):
        tag_file(p, "script_py", os.path.basename(p))

    # 2. scripts/ subfolders (non-archive/non-dunder)
    subdirs = []
    for p in sorted(glob.glob(os.path.join(H, "scripts", "*"))):
        if os.path.isdir(p):
            bn = os.path.basename(p)
            if not bn.startswith(("_", "__")) and bn != "archive_unused":
                nfiles = len([x for x in os.listdir(p) if not x.startswith("__")])
                subdirs.append({"name": bn, "entries": nfiles, "in_stats_core": bn in sc_txt})

    # 3. state/*.json
    for p in sorted(glob.glob(os.path.join(H, "state", "*.json"))):
        tag_file(p, "state_json", os.path.basename(p))

    # 4. ~/tools/* staging rooms
    tools_dir = os.path.join(HOME, "tools")
    stages = []
    if os.path.isdir(tools_dir):
        for bn in sorted(os.listdir(tools_dir)):
            fp = os.path.join(tools_dir, bn)
            if os.path.isdir(fp):
                st = os.stat(fp)
                counts["STAGED"] += 1
                stages.append({"name": bn, "age_d": round((now - st.st_mtime) / 86400.0, 1), "tag": "STAGED"})

    elapsed_ms = round((time.monotonic() - t0) * 1000.0, 1)
    out = {
        "schema": "n100_asset_registry.v1",
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "elapsed_ms": elapsed_ms,
        "coverage_pct": None,  # MUST be computed numerator/denominator, never hardcoded
        "delete_policy": "delete=0",
        "summary": {
            "total_indexed_files": len(entries),
            "script_py": sum(1 for e in entries if e["kind"] == "script_py"),
            "script_subdirs": len(subdirs),
            "state_json": sum(1 for e in entries if e["kind"] == "state_json"),
            "tools_stages": len(stages),
            "active_cron_lines": len(cron_lines),
            "active_systemd_units": len(active_units),
            "tags": counts,
        },
        "stages": stages,
        "subdirs": subdirs,
        "active_units": active_units,
        "entries": entries,
    }

    dst = os.path.join(H, "state", "n100_asset_registry.json")
    fd, tmp = tempfile.mkstemp(prefix=".asset_reg_", suffix=".json", dir=os.path.join(H, "state"))
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, 0o644)
    os.replace(tmp, dst)

    print(json.dumps({
        "status": "OK",
        "path": dst,
        "bytes": os.path.getsize(dst),
        "elapsed_ms": elapsed_ms,
        "summary": out["summary"],
    }, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
