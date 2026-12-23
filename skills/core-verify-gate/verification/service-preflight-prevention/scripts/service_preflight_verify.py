#!/usr/bin/env python3
"""Service dependency preflight verification.

Checks active/loaded systemd user services for:
- ExecStart/ExecStartPre binary/script existence
- Python module file existence and importability
- Wrapper/module target resolution for python -m uvicorn services

Exit codes: pass=0, warning=2, fail=1
Output: JSON stdout via print once
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path


def emit(result: dict) -> None:
    sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")


def run(cmd: list[str]) -> tuple[int, str, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        return p.returncode, p.stdout, p.stderr
    except Exception as e:
        return 1, "", str(e)


def list_user_services() -> list[str]:
    rc, out, _ = run(["systemctl", "--user", "list-units", "--type=service", "--state=loaded,failed", "--no-pager", "--all"])
    if rc != 0:
        return []
    units = []
    for line in out.splitlines():
        line = line.strip()
        if not line or line.startswith("Legend") or line.startswith("To show") or line.startswith("UNIT "):
            continue
        if ".service" in line:
            parts = line.split()
            if parts:
                units.append(parts[0])
    return units


def parse_unit(unit: str) -> dict:
    rc, out, _ = run(["systemctl", "--user", "cat", unit])
    if rc != 0:
        return {"unit": unit, "exists": False}
    return {"unit": unit, "exists": True, "raw": out}


def extract_exec_paths(raw: str) -> list[str]:
    paths = []
    for line in raw.splitlines():
        stripped = line.strip()
        if stripped.startswith("ExecStart=") or stripped.startswith("ExecStartPre="):
            m = re.match(r'^(?:ExecStartPre|ExecStart)=(\S+)', stripped)
            if m:
                paths.append(m.group(1))
    return paths


def extract_module_targets(raw: str, cwd: str | None = None) -> list[str]:
    targets = []
    cwd = Path(cwd) if cwd else None
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped.startswith("ExecStart="):
            continue
        m = re.search(r'(?:^|[\s=])(?:(?:/usr/bin/python3?)|(?:/home/.+?/bin/python(?:3|\.\d+)?)|(?:python(?:3|\.\d+)?))\s+-m\s+uvicorn\s+([A-Za-z0-9_./]+):[A-Za-z0-9_]+', stripped)
        if m:
            module_path = m.group(1).replace(".", "/") + ".py"
            candidates = []
            if cwd:
                candidates.append(cwd / module_path)
            candidates.append(Path("/home/fred9303/.hermes/scripts") / module_path)
            found = False
            for cand in candidates:
                if cand.exists():
                    targets.append(str(cand))
                    found = True
            if not found:
                targets.append(str(candidates[-1]))
            continue
        m = re.search(r'(?:^|[\s=])(?:(?:/usr/bin/python3?)|(?:/home/.+?/bin/python(?:3|\.\d+)?)|(?:python(?:3|\.\d+)?))\s+-m\s+([A-Za-z0-9_./]+)', stripped)
        if m:
            module_path = m.group(1).replace(".", "/") + ".py"
            candidates = []
            if cwd:
                candidates.append(cwd / module_path)
            candidates.append(Path("/home/fred9303/.hermes/scripts") / module_path)
            found = False
            for cand in candidates:
                if cand.exists():
                    targets.append(str(cand))
                    found = True
            if not found:
                targets.append(str(candidates[-1]))
    return targets


def resolve_active_path(path_str: str, cwd: str | None = None) -> str | None:
    if not path_str:
        return None
    if path_str.startswith("/"):
        p = Path(path_str)
        return str(p) if p.exists() else None
    resolved = shutil.which(path_str)
    if resolved:
        return resolved
    if cwd:
        candidate = Path(cwd) / path_str
        return str(candidate) if candidate.exists() else None
    return None


def check_python_import(path_str: str) -> dict:
    path = Path(path_str)
    result = {"path": path_str, "type": "unknown"}
    if not path.exists():
        return {"path": path_str, "type": "missing"}
    if path.suffix == ".py":
        result["type"] = "python"
        rc, out, err = run([sys.executable, "-m", "py_compile", str(path)])
        result["py_compile_rc"] = rc
        result["py_compile_err"] = (err or out).strip().splitlines()[-1] if (err or out) else ""
        rc2, out2, err2 = run([
            sys.executable, "-c",
            "import importlib.util,sys;"
            f"spec=importlib.util.spec_from_file_location('preflight_target','{path}');"
            "mod=importlib.util.module_from_spec(spec);"
            "spec.loader.exec_module(mod);"
            "getattr(mod, 'app', None)"
        ])
        result["import_rc"] = rc2
        result["import_err"] = (err2 or out2).strip().splitlines()[-1] if (err2 or out2) else ""
    return result


def check_service(unit: str) -> dict:
    unit_info = parse_unit(unit)
    if not unit_info.get("exists"):
        return {"unit": unit, "status": "skip", "reason": "unit file missing"}

    raw = unit_info["raw"]
    cwd_match = re.search(r'^WorkingDirectory=(.+)$', raw, re.MULTILINE)
    cwd = cwd_match.group(1).strip() if cwd_match else None
    env_match = re.search(r'^Environment=HERMES_HOME=(.+)$', raw, re.MULTILINE)
    herm_home = env_match.group(1).strip() if env_match else os.path.expanduser("~/.hermes")

    exec_paths = extract_exec_paths(raw)
    module_targets = extract_module_targets(raw, cwd)
    findings = []
    status = "pass"
    checked_paths = set()
    for path_str in exec_paths + module_targets:
        if path_str in checked_paths:
            continue
        checked_paths.add(path_str)
        active_path = resolve_active_path(path_str, cwd)
        if active_path is None:
            findings.append({"exec": path_str, "result": "missing", "detail": "not found"})
            status = "fail"
            continue
        check = check_python_import(active_path)
        findings.append({"exec": path_str, "resolved": active_path, "result": check})
        if isinstance(check, dict) and check.get("type") == "python":
            if check.get("py_compile_rc") not in (0, None) or check.get("import_rc") not in (0, None):
                status = "fail"
    return {
        "unit": unit,
        "status": status,
        "findings": findings,
        "cwd": cwd,
        "hermes_home": herm_home,
    }


def main() -> None:
    units = list_user_services()
    results = []
    for unit in units:
        if "hermes-" not in unit and "telegram-youtube-db-watcher" not in unit:
            continue
        results.append(check_service(unit))

    fail = [r for r in results if r["status"] == "fail"]
    warn = [r for r in results if r["status"] == "warning"]
    pass_ = [r for r in results if r["status"] == "pass"]

    emit({
        "version": "1.0",
        "summary": {
            "total": len(results),
            "pass": len(pass_),
            "warn": len(warn),
            "fail": len(fail),
        },
        "details": results,
    })
    if fail:
        raise SystemExit(1)
    if warn:
        raise SystemExit(2)
    raise SystemExit(0)


if __name__ == "__main__":
    main()
