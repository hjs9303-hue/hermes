#!/usr/bin/env python3
"""리눅스 기반 0토큰 종합 작업보조 도우미 (에러·포트·변경·디스크·DB·JS·링크·diff·메모리)"""
import argparse, json, shutil, sqlite3, subprocess, sys
from pathlib import Path

def cmd_errlog():
    r = subprocess.run(["journalctl", "--user", "-p", "err", "-n", "10", "--no-pager"], capture_output=True, text=True, timeout=60)
    print(r.stdout.strip() or "NO_RECENT_ERR")

def cmd_ports():
    r = subprocess.run(["ss", "-tln"], capture_output=True, text=True, timeout=60)
    for ln in r.stdout.splitlines():
        if any(p in ln for p in (":8082", ":5434", ":6379", ":8096", ":8443")):
            print(ln)

def cmd_changed():
    r = subprocess.run(["find", str(Path.home() / ".hermes/scripts"), str(Path.home() / ".hermes/services/runtime/dashboard"), "-maxdepth", "3", "-mmin", "-15", "-type", "f"], capture_output=True, text=True, timeout=60)
    lines = [l for l in r.stdout.splitlines() if "_archive" not in l and "backup" not in l][:15]
    print("\n".join(lines) or "NO_RECENT_CHANGE")

def cmd_disk():
    r = subprocess.run(["df", "-h", "/", "/mnt/nas_10tb"], capture_output=True, text=True, timeout=60)
    print(r.stdout.strip())

def cmd_dbcheck():
    for db in Path.home().glob(".hermes/services/runtime/dashboard/*.db"):
        con = sqlite3.connect(str(db), timeout=15)
        res = con.execute("PRAGMA integrity_check").fetchone()[0]
        con.close()
        print(f"{db.name}: {res}")

def cmd_jscheck(path=None):
    node = shutil.which("node")
    if not node:
        print("NODE_NOT_FOUND")
        return
    targets = [Path(path)] if path else list((Path.home() / ".hermes/services/runtime/dashboard").glob("*_src/modules/*.js"))[:20]
    bad = 0
    for f in targets:
        r = subprocess.run([node, "--check", str(f)], capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            bad += 1
            print(f"JS_ERR {f.name}: {r.stderr.strip()[:120]}")
    print(f"JS_CHECK checked={len(targets)} bad={bad}")

def cmd_brokenlinks():
    r = subprocess.run(["find", str(Path.home() / ".hermes"), "-maxdepth", "3", "-xtype", "l"], capture_output=True, text=True, timeout=60)
    lines = r.stdout.splitlines()[:15]
    print(f"BROKEN_LINKS={len(lines)}")
    for l in lines:
        print(" ", l)

def cmd_diff(f1, f2):
    r = subprocess.run(["diff", "-u", f1, f2], capture_output=True, text=True, timeout=60)
    print("\n".join(r.stdout.splitlines()[:30]) or "NO_DIFF")

def cmd_mem():
    r = subprocess.run(["ps", "-eo", "pid,pmem,pcpu,comm", "--sort=-pmem"], capture_output=True, text=True, timeout=60)
    print("\n".join(r.stdout.splitlines()[:8]))

ap = argparse.ArgumentParser()
ap.add_argument("cmd", choices=["errlog", "ports", "changed", "disk", "dbcheck", "jscheck", "brokenlinks", "diff", "mem", "all"])
ap.add_argument("args", nargs="*")
a = ap.parse_args()

if a.cmd == "errlog": cmd_errlog()
elif a.cmd == "ports": cmd_ports()
elif a.cmd == "changed": cmd_changed()
elif a.cmd == "disk": cmd_disk()
elif a.cmd == "dbcheck": cmd_dbcheck()
elif a.cmd == "jscheck": cmd_jscheck(a.args[0] if a.args else None)
elif a.cmd == "brokenlinks": cmd_brokenlinks()
elif a.cmd == "diff": cmd_diff(a.args[0], a.args[1])
elif a.cmd == "mem": cmd_mem()
elif a.cmd == "all":
    print("== PORTS =="); cmd_ports()
    print("== DISK =="); cmd_disk()
    print("== DB =="); cmd_dbcheck()
    print("== JS =="); cmd_jscheck()
    print("== BROKEN_LINKS =="); cmd_brokenlinks()
    print("== MEM =="); cmd_mem()
