#!/usr/bin/env python3
"""auto_inventory_scan.py — 0-token full N100 asset registry builder (delete=0, read-only scan)."""
import os, json, time, glob, stat, subprocess, tempfile, datetime, re
from pathlib import Path


def _honest():
    return os.environ.get("AUTO_INV_HONEST_V1", "1").strip() != "0"


def _rc(errors, hits):
    # 261231-786 체크2: 못 본 것(NOT_SEEN)=rc2, 오류·적발=rc1, 정상=rc0
    if not _honest():
        return 0
    if any(e.startswith("NOT_SEEN") for e in errors):
        return 2
    return 1 if (errors or hits) else 0


def _orphan_module_folders(H, cron_blob, active_units):
    """scripts/*_modules/ 중 폴더 밖 외부 호출자가 0건인 폴더 목록(읽기 전용, 이동·삭제 0).

    외부 호출자 근거 = scripts 트리의 .py/.sh 코드(아카이브·백업·__pycache__ 제외),
    crontab 줄, ~/.config/systemd/user 유닛 파일에서 폴더 이름이 나오는 경우.
    같은 *_modules 폴더 안의 파일끼리 부르는 것은 그 폴더 입장에선 외부 호출자가 아니다.
    주석·문자열의 이름도 호출자로 보수적으로 인정한다(거짓 경보 방지).
    롤백(1초): AUTO_INV_ORPHAN_MOD_V1=0 → 호출 자체를 건너뛴다.
    """
    root = os.path.join(H, "scripts")
    try:
        mods = sorted(d for d in os.listdir(root)
                      if d.endswith("_modules") and os.path.isdir(os.path.join(root, d)))
    except OSError:
        return [], "NOT_SEEN:scripts_dir"
    if not mods:
        return [], None
    unreadable = 0
    called = set(m for m in mods if m in cron_blob or any(m in u for u in active_units))
    pat = re.compile(r"(?<![A-Za-z0-9_])(?:" + "|".join(re.escape(m) for m in mods) + r")(?![A-Za-z0-9_])")
    skip = {"__pycache__", "_archive", "archive_unused", "backups", "split_drafts_261229", "_staging"}
    roots = [(root, (".py", ".sh"))]
    unit_dir = os.path.expanduser("~/.config/systemd/user")
    if os.path.isdir(unit_dir):
        roots.append((unit_dir, (".service", ".timer", ".conf")))
    for base, exts in roots:
        for dp, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if d not in skip and not d.startswith("__")]
            for fn in files:
                if not fn.endswith(exts):
                    continue
                p = os.path.join(dp, fn)
                try:
                    if os.path.getsize(p) > 2_000_000:
                        continue
                    with open(p, encoding="utf-8", errors="ignore") as f:
                        t = f.read()
                except OSError:
                    unreadable += 1  # 호출자를 못 읽으면 고립 판정이 거짓일 수 있다
                    continue
                for mt in pat.finditer(t):
                    name = mt.group(0)
                    if base != root or not p.startswith(os.path.join(root, name) + os.sep):
                        called.add(name)
    err = ("UNREADABLE_CALLER_FILES:%d" % unreadable) if unreadable else None
    return sorted(m for m in mods if m not in called), err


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

    errors = []

    # Read crontab once (for LIVE_ON tagging, never storing secrets)
    _cron = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
    if _cron.returncode != 0:
        errors.append("CRONTAB_FAIL:rc%d" % _cron.returncode)
    cron_txt = _cron.stdout
    cron_lines = [l.strip() for l in cron_txt.splitlines() if l.strip() and not l.strip().startswith("#")]
    cron_blob = "\n".join(cron_lines)

    # Read stats_core once (read-only)
    sc_path = os.path.join(H, "scripts", "stats_core.py")
    if not os.path.exists(sc_path):
        errors.append("NOT_SEEN:stats_core")
    sc_txt = open(sc_path, encoding="utf-8", errors="ignore").read() if os.path.exists(sc_path) else ""

    # Read systemd user units once (active names)
    _su = subprocess.run(["systemctl", "--user", "list-units", "--type=service,timer", "--state=active", "--no-legend", "--plain"],
                        capture_output=True, text=True)
    if _su.returncode != 0:
        errors.append("SYSTEMCTL_FAIL:rc%d" % _su.returncode)
    su = _su.stdout
    active_units = sorted([ln.split()[0] for ln in su.splitlines() if ln.strip()])

    entries = []
    counts = {"LIVE_ON": 0, "ACTIVE_RECENT": 0, "STAGED": 0, "ORPHAN_30D": 0, "ZERO_BYTE": 0, "IDLE_7D_30D": 0}

    def tag_file(p, kind, base_name):
        try:
            st = os.stat(p)
        except OSError as e:
            errors.append("STAT_FAIL:%s:%s" % (base_name, type(e).__name__))
            return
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
    if not os.path.isdir(os.path.join(H, "scripts")):
        errors.append("NOT_SEEN:scripts_dir")
    for p in sorted(glob.glob(os.path.join(H, "scripts", "*.py"))):
        tag_file(p, "script_py", os.path.basename(p))

    # 2. scripts/ subfolders (non-archive/non-dunder)
    subdirs = []
    for p in sorted(glob.glob(os.path.join(H, "scripts", "*"))):
        if os.path.isdir(p):
            bn = os.path.basename(p)
            if not bn.startswith(("_", "__")) and bn != "archive_unused":
                try:
                    nfiles = len([x for x in os.listdir(p) if not x.startswith("__")])
                except OSError as e:
                    errors.append("LISTDIR_FAIL:%s:%s" % (bn, type(e).__name__))
                    continue
                subdirs.append({"name": bn, "entries": nfiles, "in_stats_core": bn in sc_txt})

    # 3. state/*.json
    if not os.path.isdir(os.path.join(H, "state")):
        errors.append("NOT_SEEN:state_dir")
    for p in sorted(glob.glob(os.path.join(H, "state", "*.json"))):
        tag_file(p, "state_json", os.path.basename(p))

    # 4. ~/tools/* staging rooms
    tools_dir = os.path.join(HOME, "tools")
    stages = []
    if os.path.isdir(tools_dir):
        for bn in sorted(os.listdir(tools_dir)):
            fp = os.path.join(tools_dir, bn)
            if os.path.isdir(fp):
                try:
                    st = os.stat(fp)
                except OSError as e:
                    errors.append("STAT_FAIL:%s:%s" % (bn, type(e).__name__))
                    continue
                counts["STAGED"] += 1
                stages.append({"name": bn, "age_d": round((now - st.st_mtime) / 86400.0, 1), "tag": "STAGED"})

    # 270101 고립 *_modules/ 경보 합승 — 새 감시기·데몬 0개. 목록만 남긴다(이동·삭제 0).
    orphan_on = os.environ.get("AUTO_INV_ORPHAN_MOD_V1", "1").strip() != "0"
    if orphan_on:
        orphan_mods, _oerr = _orphan_module_folders(H, cron_blob, active_units)
        if _oerr and _oerr not in errors:
            errors.append(_oerr)
    else:
        orphan_mods = []

    seen = {
        "script_py": sum(1 for e in entries if e["kind"] == "script_py"),
        "state_json": sum(1 for e in entries if e["kind"] == "state_json"),
        "script_subdirs": len(subdirs),
        "tools_stages": len(stages),
        "cron_lines": len(cron_lines),
        "systemd_units": len(active_units),
    }
    if seen["script_py"] == 0 and "NOT_SEEN:scripts_dir" not in errors:
        errors.append("NOT_SEEN:scripts_py")  # 빈 색인을 정상으로 덮어쓰지 않는다
    hits = len(orphan_mods)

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
            "orphan_module_folders": len(orphan_mods),
            "tags": counts,
        },
        "orphan_module_scan_enabled": orphan_on,
        "orphan_module_folders": orphan_mods,
        "ok": not errors and hits == 0,
        "errors": errors,
        "hits": hits,
        "seen": seen,
        "stages": stages,
        "subdirs": subdirs,
        "active_units": active_units,
        "entries": entries,
    }

    # --- [NEON-3AXIS-HONEST-261231] Honest OS-Walk Accounting V2 Hook (270101-403 / 261231-681) ---
    # active_indexed + bulk_zone + error_or_excluded == os_walk_total, unaccounted == 0.
    # Rollback (1s): AUTO_INVENTORY_V2=0 or ENV=0 → no walk, registry keeps honest status.
    _inv_v2_flag = os.environ.get("AUTO_INVENTORY_V2", "1").strip().lower()
    if os.environ.get("ENV", "").strip() == "0" or _inv_v2_flag in ("0", "false", "off", "no"):
        out["honest_accounting_v2"] = {"status": "DISABLED_BY_ENV", "rollback": True}
    else:
        try:
            import inventory_accounting_v2 as _inv_v2
            _acc = _inv_v2.run_honest_os_walk_accounting(Path(H))
            _acc.pop("active_index_sample", None)  # keep registry slim (count only)
            out["honest_accounting_v2"] = _acc
            for _k in ("os_walk_total_files", "active_indexed_files", "bulk_zone_files",
                       "error_or_excluded_files", "unaccounted_files", "dashboard_2lines"):
                out[_k] = _acc.get(_k)
        except Exception as _e:  # fail-open: main registry still written with explicit error mark
            out["honest_accounting_v2"] = {"status": "ERROR", "error": type(_e).__name__}
            errors.append("HONEST_ACCOUNTING_FAIL:%s" % type(_e).__name__)

    dst = os.path.join(H, "state", "n100_asset_registry.json")
    wrote = False
    if any(e.startswith("NOT_SEEN") for e in errors):
        pass  # 소비자(inbox_classifier)가 쓰는 레지스트리를 빈 색인으로 오염시키지 않는다
    else:
        try:
            fd, tmp = tempfile.mkstemp(prefix=".asset_reg_", suffix=".json", dir=os.path.join(H, "state"))
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
                f.flush()
                os.fsync(f.fileno())
            os.chmod(tmp, 0o644)
            os.replace(tmp, dst)
            wrote = True
        except OSError as e:
            errors.append("WRITE_FAIL:%s" % type(e).__name__)

    ok = not errors and hits == 0
    status = "OK" if ok else ("NOT_SEEN" if any(e.startswith("NOT_SEEN") for e in errors) else "HITS_OR_ERRORS")
    print(json.dumps({
        "status": status,
        "ok": ok,
        "errors": errors,
        "hits": hits,
        "seen": seen,
        "wrote": wrote,
        "path": dst,
        "bytes": os.path.getsize(dst) if os.path.exists(dst) else 0,
        "elapsed_ms": elapsed_ms,
        "summary": out["summary"],
        "orphan_module_scan_enabled": orphan_on,
        "orphan_module_folders": orphan_mods,
    }, ensure_ascii=False))
    return _rc(errors, hits)

if __name__ == "__main__":
    raise SystemExit(main())
