#!/usr/bin/env python3
"""
duplicate_process_guard.py - Duplicate Process Guard
동일 실행 파일이 systemd와 직접 실행으로 동시에 떠 있을 때 alert-only로 보고한다.

판정:
- 동일 실행 파일 + 동일 목적 + 서로 다른 supervisor + 동시 실행 = Candidate
"""

import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


def _run(cmd: list | str, **kwargs):
    if isinstance(cmd, str):
        cmd = ["bash", "-lc", cmd]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=kwargs.get("timeout", 60))


def _collect_processes():
    rc = _run(["ps", "-eo", "pid,ppid,etime,cmd"])
    procs = []
    if rc.returncode == 0:
        for line in rc.stdout.splitlines()[1:]:
            parts = line.split(None, 3)
            if len(parts) != 4:
                continue
            procs.append({"pid": parts[0], "ppid": parts[1], "etime": parts[2], "cmd": parts[3]})
    return procs


def _collect_services():
    rc = _run(["systemctl", "--user", "list-units", "--type=service", "--all", "--no-pager"])
    units = []
    if rc.returncode == 0:
        for line in rc.stdout.splitlines():
            m = re.match(r"\s*(\S+\.service)\s+(\S+)\s+(\S+)\s+(\S+)", line)
            if m:
                units.append({
                    "unit": m.group(1),
                    "active": m.group(2),
                    "sub": m.group(3),
                    "description": m.group(4),
                })
    return units


def _service_pids():
    rc = _run(["systemctl", "--user", "show", "-p", "MainPID,ExecMainStartTimestamp,FragmentPath", "--no-pager"])
    out = {}
    if rc.returncode == 0:
        for line in rc.stdout.splitlines():
            parts = line.split("=", 1)
            if len(parts) == 2:
                out[parts[0].strip()] = parts[1].strip()
    return out


def _is_systemd_child(pid):
    try:
        with open(f"/proc/{pid}/cgroup", "r") as f:
            cg = f.read()
        return "system.slice" in cg or "user.slice" in cg
    except Exception:
        return False


def detect_duplicates():
    procs = _collect_processes()
    services = _collect_services()
    svc_info = _service_pids()

    candidates = []
    seen = {}

    for p in procs:
        cmd = p["cmd"]
        if not any(k in cmd for k in ["python", "python3"]):
            continue
        pid = p["pid"]
        supervisor = "systemd" if _is_systemd_child(pid) else "direct"
        key = cmd

        if key not in seen:
            seen[key] = []
        seen[key].append({"pid": pid, "ppid": p["ppid"], "etime": p["etime"], "supervisor": supervisor})

    for cmd, entries in seen.items():
        supervisors = sorted({e["supervisor"] for e in entries})
        if len(supervisors) <= 1:
            continue
        if len(entries) < 2:
            continue
        candidates.append({
            "command": cmd,
            "instances": entries,
            "supervisors": supervisors,
            "count": len(entries),
        })

    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "duplicate_candidates": candidates,
        "services_running": [u["unit"] for u in services if u["active"] == "active"],
        "services_inactive_dead": [u["unit"] for u in services if u["active"] == "inactive" and u["sub"] == "dead"],
    }


def main():
    data = detect_duplicates()
    out = {
        "command": "duplicate-process-guard",
        "status": "PASS" if not data["duplicate_candidates"] else "ALERT",
        "data": data,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    sys.exit(0 if out["status"] == "PASS" else 1)


if __name__ == "__main__":
    main()
