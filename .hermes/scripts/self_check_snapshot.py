#!/usr/bin/env python3
"""Zero-token 3s self-check, pre-edit snapshot, and 1-line regression registry (261216-50)."""
import argparse, datetime, json, os, py_compile, shutil, subprocess, sys, time

SNAP_DIR = os.path.expanduser("~/.hermes/backups/auto_snapshots")
REG_PATH = os.path.expanduser("~/.hermes/state/regression_checks.jsonl")


def snapshot(target_path, snap_dir=SNAP_DIR):
    os.makedirs(snap_dir, exist_ok=True)
    if not os.path.exists(target_path):
        raise FileNotFoundError(target_path)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    dst = os.path.join(snap_dir, f"{os.path.basename(target_path)}.{ts}.bak")
    shutil.copy2(target_path, dst)
    return dst


def add_regression(ticket_id, check_line, reg_path=REG_PATH):
    os.makedirs(os.path.dirname(reg_path), exist_ok=True)
    entry = {
        "ts": datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).isoformat(timespec="seconds"),
        "ticket": str(ticket_id),
        "check": str(check_line).strip(),
    }
    line = json.dumps(entry, ensure_ascii=False) + "\n"
    existing = open(reg_path, encoding="utf-8").read() if os.path.exists(reg_path) else ""
    tmp = reg_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(existing + line)
    os.replace(tmp, reg_path)
    return entry


def self_check(paths, timeout_sec=3.0):
    t0 = time.time()
    results = []
    ok_all = True
    for p in paths:
        if time.time() - t0 > timeout_sec:
            results.append({"path": p, "ok": False, "error": "timeout"})
            ok_all = False
            break
        if not os.path.exists(p):
            results.append({"path": p, "ok": False, "error": "missing"})
            ok_all = False
            continue
        try:
            if p.endswith(".py"):
                py_compile.compile(p, doraise=True)
            elif p.endswith(".js"):
                r = subprocess.run(["node", "--check", p], capture_output=True, text=True, timeout=2)
                if r.returncode != 0:
                    raise RuntimeError(r.stderr.strip()[:200])
            elif p.endswith(".json"):
                json.load(open(p, encoding="utf-8"))
            results.append({"path": p, "ok": True})
        except Exception as e:
            results.append({"path": p, "ok": False, "error": str(e)[:200]})
            ok_all = False
    return {"ok": ok_all, "elapsed_ms": int((time.time() - t0) * 1000), "checks": results}


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_s = sub.add_parser("snapshot")
    p_s.add_argument("path")
    p_r = sub.add_parser("add-regression")
    p_r.add_argument("--ticket", required=True)
    p_r.add_argument("--check", required=True)
    p_c = sub.add_parser("check")
    p_c.add_argument("paths", nargs="+")
    p_c.add_argument("--timeout", type=float, default=3.0)
    a = ap.parse_args()
    if a.cmd == "snapshot":
        print(json.dumps({"ok": True, "backup": snapshot(a.path)}, ensure_ascii=False))
    elif a.cmd == "add-regression":
        print(json.dumps({"ok": True, "entry": add_regression(a.ticket, a.check)}, ensure_ascii=False))
    elif a.cmd == "check":
        res = self_check(a.paths, a.timeout)
        print(json.dumps(res, ensure_ascii=False))
        sys.exit(0 if res["ok"] else 1)


if __name__ == "__main__":
    main()
