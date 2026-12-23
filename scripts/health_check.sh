#!/usr/bin/env bash
set -euo pipefail
export HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
STATE_DIR="$HERMES_HOME/state/changelog"
REPORT="$HERMES_HOME/state/health_report.json"
mkdir -p "$HERMES_HOME/state" "$STATE_DIR"
ts=$(date -u +"%Y-%m-%dT%H:%M:%SZ")

python3 - <<PY
import json, os, subprocess, pathlib, datetime
hermes_home = os.environ.get("HERMES_HOME", str(pathlib.Path.home()/".hermes"))
state_dir = pathlib.Path(hermes_home) / "state" / "changelog"
report_path = pathlib.Path(hermes_home) / "state" / "health_report.json"
now = datetime.datetime.now(datetime.timezone.utc).isoformat()
checks = []

def check(name, ok, detail=""):
    checks.append({"check": name, "ok": bool(ok), "detail": detail or ""})

try:
    home = pathlib.Path(hermes_home)
    check("hermes_home", home.is_dir(), str(home))
except Exception as e:
    check("hermes_home", False, str(e))

config = pathlib.Path(hermes_home) / "config.yaml"
check("config_file", config.is_file(), str(config))

venv_py = pathlib.Path(hermes_home) / "hermes-agent" / ".venv" / "bin" / "python3"
check("python3_venv", venv_py.is_file(), str(venv_py))

# profile-local to canonical symlink rule: report broken symlinks under profiles
broken = []
try:
    for p in (pathlib.Path(hermes_home) / "profiles").rglob("*"):
        if p.is_symlink() and not p.exists():
            broken.append(str(p))
except Exception:
    pass
check("broken_profile_symlinks", len(broken) == 0, f"count={len(broken)}" if broken else "")

# legacy hardcoded path audit in resources/scripts/supervisor.
# The current HERMES_HOME is canonical and must not be counted as legacy.
# exclude memory archives: those are historical records, not active refs
exclude_dirs = {"memory_retired", "archive", "memories"}
targets = []
for base in [pathlib.Path(hermes_home) / "resources", pathlib.Path(hermes_home) / "scripts", pathlib.Path(hermes_home) / "supervisor"]:
    if not base.exists():
        continue
    for path in base.rglob("*"):
        if path.is_dir() and path.name in exclude_dirs:
            continue
        targets.append(path)
hits = 0
for base in targets:
    if not base.exists():
        continue
    try:
        for path in base.rglob("*"):
            if path.is_file() and path.suffix in {".sh", ".py", ".yaml", ".yml", ".service"}:
                try:
                    text = path.read_text(errors="ignore")
                    hits += text.count("/opt/stacks") + text.count("/home/fred9303/bot")
                except Exception:
                    pass
    except Exception:
        pass
check("hardcoded_path_audit", hits == 0, f"legacy_path_hits={hits}")

check("change_log", (state_dir / "changes.jsonl").exists(), str(state_dir / "changes.jsonl"))
systemd_template = pathlib.Path(hermes_home) / "resources/config/systemd/hermes-gateway@.service"
systemd_unit = pathlib.Path(hermes_home).parent / ".config/systemd/user/hermes-gateway.service"
check("systemd_gateway_contract", systemd_template.exists() or systemd_unit.exists(), str(systemd_unit if systemd_unit.exists() else systemd_template))

report = {
    "ts": now,
    "ok": all(c["ok"] for c in checks),
    "checks": checks,
    "meta": {
        "source": "health_check.sh",
        "version": "0.1.0"
    }
}
report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=2))
raise SystemExit(0 if report["ok"] else 1)
PY
