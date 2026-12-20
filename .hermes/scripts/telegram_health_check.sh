#!/usr/bin/env bash
# 통합 헬스체크 — 정본 토폴로지의 전체 12개 봇
# Usage: bash /home/fred9303/.hermes/scripts/telegram_health_check.sh
set -uo pipefail

HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
LOG_DIR="$HERMES_HOME/logs"
mkdir -p "$LOG_DIR"
REPORT="$LOG_DIR/telegram_health_$(date +%Y%m%d_%H%M%S).json"

python3 - <<'PY'
import json, subprocess, sys, os, pathlib, datetime

sys.path.insert(0, str(pathlib.Path(os.environ.get("HERMES_HOME", pathlib.Path.home() / ".hermes"))))
from scripts.gateway_topology import ALL_BOT_PROFILES, DIRECT_BOT_UNITS, MULTIPLEX_PROFILES

hermes = pathlib.Path(os.environ.get("HERMES_HOME", str(pathlib.Path.home() / ".hermes")))
services = {"gateway": "hermes-gateway.service", **DIRECT_BOT_UNITS}

# 실제 활성화된 unit만 확인 (enabled + active)
result = subprocess.run(
    ["systemctl", "--user", "list-units", "--type=service", "--state=active", "--no-legend"],
    capture_output=True, text=True, timeout=10
)
active_units = {line.split()[0] for line in result.stdout.strip().splitlines() if line.strip()}

checks = []
for name, unit in services.items():
    enabled = unit in active_units
    # 추가로 프로세스 존재 여부 확인
    # 프로필명으로 프로세스 존재 여부 확인 (unit名은 worker 프로필명과 다를 수 있음)
    profile_map = {"gateway": "gateway.main", **{profile: f"profiles/{profile}/bot.py" for profile in DIRECT_BOT_UNITS}}
    pattern = profile_map.get(name, unit.replace(".service", ""))
    pid_result = subprocess.run(
        ["pgrep", "-f", pattern],
        capture_output=True, text=True, timeout=5
    )
    has_process = pid_result.returncode == 0
    checks.append({
        "service": name,
        "unit": unit,
        "enabled": enabled,
        "process_alive": has_process,
        "status": "OK" if enabled and has_process else ("UNMANAGED" if has_process else ("NO_PROCESS" if enabled else "DOWN")),
    })

# 멀티플렉스 구조 확인
gateway_proc = subprocess.run(
    ["pgrep", "-f", "gateway.main"],
    capture_output=True, text=True, timeout=5
)
multiplex_ok = gateway_proc.returncode == 0

report = {
    "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    "multiplex_active": multiplex_ok,
    "topology_profiles": list(ALL_BOT_PROFILES),
    "gateway_profiles": list(MULTIPLEX_PROFILES),
    "total_profiles": len(ALL_BOT_PROFILES),
    "total_services": len(services),
    "up": sum(1 for c in checks if c["status"] == "OK"),
    "unmanaged": sum(1 for c in checks if c["status"] == "UNMANAGED"),
    "down": sum(1 for c in checks if c["status"] == "DOWN"),
    "checks": checks,
}

report_path = pathlib.Path(os.environ.get("HERMES_HOME", str(pathlib.Path.home() / ".hermes"))) / "logs" / "telegram_health_latest.json"
report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=2))
sys.exit(0 if report["down"] == 0 else 1)
PY
