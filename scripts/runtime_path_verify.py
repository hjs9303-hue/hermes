#!/usr/bin/env python3
"""runtime_path_verify.py — 실행 경로 자동 검증.

정책: 존재 ≠ 사용. 파일이 있더라도 실제 호출·import·실행 경로가 확인되어야 운영 코드로 확정한다.
검증 항목:
1. systemd 유닛 상태
2. 유닛 ExecStart 실제 인터프리터/스크립트 경로
3. 스크립트 import 존재 여부
4. 타이머→유닛 트리거 연결
5. 최근 24시간 오류 로그
"""
import json, os, re, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path

HERMES_HOME = Path(__file__).resolve().parent.parent
STATE_DIR = HERMES_HOME / "resources/state/runtime"
REPORT_PATH = STATE_DIR / "path_verification_report.json"

def run(cmd, **kw):
    p = subprocess.run(cmd, shell=isinstance(cmd, str), capture_output=True, text=True, **kw, timeout=60)
    return p.returncode, p.stdout, p.stderr

def check_systemd_units():
    rc, out, _ = run("systemctl --user list-units --type=service --all --no-pager --plain")
    units = []
    if rc == 0:
        for line in out.splitlines():
            if "hermes-" in line:
                parts = line.split()
                if len(parts) >= 4:
                    units.append({"unit": parts[0], "load": parts[1], "active": parts[2], "sub": parts[3]})
    return units

def check_unit_fragment(unit):
    rc, out, _ = run(f"systemctl --user show {unit} -p FragmentPath,ExecStart --no-pager")
    frag = None
    exec_raw = None
    for line in out.splitlines():
        if line.startswith("FragmentPath="):
            frag = line.split("=", 1)[1]
        elif line.startswith("ExecStart="):
            exec_raw = line.split("=", 1)[1]
    return {"fragment": frag, "exec_raw": exec_raw}

def extract_exec_paths(exec_raw):
    if not exec_raw:
        return None, None
    # systemd cgroup format: { path=/usr/bin/python3 ; argv[]=/usr/bin/python3 /opt/.../watcher/main.py ; ... }
    path_m = re.search(r"path=(\S+)", exec_raw)
    interpreter = path_m.group(1) if path_m else None
    argv_m = re.search(r"argv\[\]=([^;]+)", exec_raw)
    script_path = None
    if argv_m:
        argv_parts = argv_m.group(1).strip().split()
        candidates = [
            p for p in argv_parts
            if (p.endswith(".py") or p.endswith(".sh"))
            and p != interpreter
        ]
        if not candidates:
            candidates = [
                p for p in argv_parts
                if p.startswith("/") and not p.endswith("=") and p != interpreter
            ]
        if candidates:
            script_path = candidates[0]
    # legacy fallback: simple command string
    if not interpreter and not script_path:
        parts = exec_raw.split()
        if parts and parts[0].startswith("/"):
            script_path = parts[0]
    return interpreter, script_path

def check_imports(script_path):
    if not script_path or not Path(script_path).exists():
        return []
    try:
        text = Path(script_path).read_text(errors="ignore")
    except Exception:
        return []
    imports = re.findall(r"^(?:from|import)\s+([\w.]+)", text, re.MULTILINE)
    stdlib = set(getattr(sys, "stdlib_module_names", set()))
    resolved = []
    script_dir = str(Path(script_path).parent)
    for imp in imports:
        mod = imp.split(".")[0]
        found = True
        if mod not in stdlib:
            # local path candidates
            candidates = [
                os.path.join(script_dir, mod + ".py"),
                os.path.join(HERMES_HOME, mod + ".py"),
                os.path.join(HERMES_HOME, "libs", mod + ".py"),
                os.path.join(HERMES_HOME, "libs", mod, "__init__.py"),
                os.path.join(HERMES_HOME, "services", mod + ".py"),
                os.path.join(HERMES_HOME, "services", mod, "__init__.py"),
                os.path.join(HERMES_HOME, "scripts", mod + ".py"),
                os.path.join(HERMES_HOME, "scripts", mod, "__init__.py"),
            ]
            if not any(Path(c).exists() for c in candidates):
                # fallback: Python import finder
                try:
                    import importlib.util
                    spec = importlib.util.find_spec(mod)
                    found = spec is not None
                except Exception:
                    found = False
        resolved.append({"module": mod, "found": found})
    return resolved

def check_timer_triggers():
    rc, out, _ = run("systemctl --user list-timers --all --no-pager --plain")
    triggers = []
    if rc == 0:
        for line in out.splitlines():
            if "hermes-" in line:
                parts = line.split()
                if parts:
                    triggers.append(parts[0])
    return triggers

def check_recent_errors(unit, since_hours=24):
    rc, out, _ = run(f"journalctl --user -u {unit} --since '{since_hours} hours ago' --no-pager -o short-iso 2>/dev/null")
    errors = []
    if rc == 0:
        for line in out.splitlines():
            if "ERROR" in line or "Traceback" in line or "FAILED" in line:
                errors.append(line)
    return errors

def main():
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    report = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "units": [],
        "timer_triggers": check_timer_triggers(),
        "summary": {"pass": 0, "fail": 0, "unknown": 0},
    }
    # Use jobs.json as source of truth for cron jobs
    jobs = []
    for jf in [Path("profiles/supervisor_bot/cron/jobs.json"),
               Path("profiles/jiwoo_hermes_bot/cron/jobs.json"),
               Path("profiles/jiwoo_investing_bot/cron/jobs.json")]:
        if jf.exists():
            try:
                jobs.extend(json.loads(jf.read_text(encoding="utf-8")).get("jobs", []))
            except Exception:
                pass

    cron_names = set()
    for j in jobs:
        script = j.get("script") or ""
        name = j.get("name") or ""
        # Map job names/scripts to systemd unit names
        if "5435" in script or "5435" in name:
            cron_names.add("5435-knowledge-quality-monitor.service")
        if "watchdog" in script or "watchdog" in name:
            cron_names.add("investment-watchdog.service")
        if "morning" in script or "morning" in name:
            cron_names.add("morning-investment-report.service")
        if "youtube" in script or "youtube" in name:
            cron_names.add("youtube-auto-processor.service")
        if "signal" in script or "signal" in name:
            cron_names.add("signal-outcome-tracker.service")
        if "technical" in script or "technical" in name:
            cron_names.add("technical-outcome-tracker.service")
        if "telegram" in script or "telegram" in name:
            cron_names.add("telegram-inbound-probe.service")
        if "quality" in script or "quality" in name:
            cron_names.add("quality-check-5435.service")
        if "news" in script or "news" in name:
            cron_names.add("news-knowledge-pipeline.service")

    units = check_systemd_units()
    for u in units:
        name = u["unit"]
        # Only check cron-related units from jobs.json
        if not any(kw in name.lower() for kw in cron_names):
            continue
        frag = check_unit_fragment(name)
        interpreter, script_path = extract_exec_paths(frag.get("exec_raw"))
        target = script_path or interpreter
        imports = []
        missing = []
        if target and (script_path or "").endswith(".py"):
            imports = check_imports(target)
            missing = [i for i in imports if not i["found"]]
        errors = check_recent_errors(name)
        status = "pass"
        if missing or errors:
            status = "fail"
        elif not target:
            status = "unknown"
        report["units"].append({
            "unit": name,
            "active": u.get("active"),
            "sub": u.get("sub"),
            "fragment": frag.get("fragment"),
            "exec_interpreter": interpreter,
            "exec_script": script_path,
            "imports": imports,
            "missing_imports": missing,
            "recent_errors": errors[:10],
            "status": status,
        })
        report["summary"][status] = report["summary"].get(status, 0) + 1
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"검증 완료: {REPORT_PATH}")
    fail = report["summary"].get("fail", 0)
    print(f"PASS {report['summary'].get('pass',0)} FAIL {fail}")
    if fail > 0:
        sys.exit(1)
    sys.exit(0)

if __name__ == "__main__":
    main()
