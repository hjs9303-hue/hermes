#!/usr/bin/env python3

import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import yaml

try:
    from scripts.gateway_topology import INDIVIDUAL_GATEWAY_UNITS
except ModuleNotFoundError:
    from gateway_topology import INDIVIDUAL_GATEWAY_UNITS
try:
    from scripts.validation.output_contract import emit
except ModuleNotFoundError:
    from validation.output_contract import emit

"""
service_ownership_registry.py - Service Ownership Registry
각 systemd 서비스의 의도된 실행 상태를 정의하고, 현재 상태와 비교한다.

형식: YAML registry 또는 기본값.
기본값:
- desired_state=active  → 정상 실행 대상, inactive면 위반
- desired_state=inactive → 비활성 정상, active면 의도와 다름
- desired_state=any → 상태 무시

출력: findings[] JSON
"""

HERMES_HOME = Path(os.environ.get("HERMES_HOME", str(Path.home() / ".hermes"))).resolve()
SERVICES_PATH = HERMES_HOME / "registry" / "services" / "services.yaml"
INACTIVE_SERVICE_GUARDS = {
    **{
        unit: {
            "desired_state": "inactive",
            "criticality": "high",
            "reason": "profile worker is owned by shared gateway",
        }
        for unit in INDIVIDUAL_GATEWAY_UNITS
    },
    "hermes-telegram-dispatcher.service": {
        "desired_state": "inactive",
        "criticality": "medium",
        "reason": "outbound fallback only; dormant by architecture",
    },
    "hermes-state-verify.service": {
        "desired_state": "inactive",
        "criticality": "low",
        "reason": "replaced",
    },
    "telegram-youtube-db-watcher.service": {
        "desired_state": "inactive",
        "criticality": "low",
        "reason": "removed watcher; keep registry-only marker",
    },
}
ALLOWLIST_INACTIVE = [
        "archive-health-gate.service",
        "knowledge-index-refresh.service",
        "meta-loop-weekly.service",
        "service-ttl-archive.service",
        "state-db-retention.service",
        "state-db-wal-checkpoint.service",
        "scripts-symlink-verify.service",
        "skill-usage-tracker.service",
        "hermes-gateway-hermes_gpt12_bot.service",
        "hermes-gateway-hermes_gpt3_bot.service",
        "hermes-gateway-hermes_gpt4_bot.service",
        "hermes-gateway-jiwoo_investing_bot.service",
        "hermes-gateway-supervisor_bot.service",
        "hermes-cron-runner@hermes_gpt12_bot.service",
        "hermes-cron-runner@hermes_gpt3_bot.service",
        "hermes-cron-runner@hermes_gpt4_bot.service",
        "hermes-cron-runner@jiwoo_hermes_bot.service",
        "hermes-cron-runner@supervisor_bot.service",
]


def _run(cmd: list | str, **kwargs):
    if isinstance(cmd, str):
        cmd = ["bash", "-lc", cmd]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=kwargs.get("timeout", 60))


def _load_registry():
    data = yaml.safe_load(SERVICES_PATH.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("services"), dict):
        raise ValueError(f"invalid desired-services registry: {SERVICES_PATH}")

    services = {}
    for name, service in data["services"].items():
        if not isinstance(service, dict):
            continue
        unit = service.get("unit_name")
        if not isinstance(unit, str) or not unit.endswith((".service", ".timer")):
            continue
        desired = service.get("desired_state")
        if desired not in {"active", "inactive", "any"}:
            raise ValueError(f"service {name} has invalid desired_state: {desired}")
        services[unit] = {
            "desired_state": desired,
            "criticality": service.get("criticality", "medium"),
            "reason": service.get("reason"),
        }

    services.update(INACTIVE_SERVICE_GUARDS)
    return {
        "version": str(data.get("version", "1.0")),
        "owned_prefixes": ["hermes-", "phantom_service_alert@"],
        "services": services,
        "allowlist_inactive": ALLOWLIST_INACTIVE,
    }


def _collect_services():
    rc = _run([
        "systemctl", "--user", "list-units", "--type=service", "--type=timer",
        "--all", "--no-pager", "--plain",
    ])
    units = []
    if rc.returncode == 0:
        for line in rc.stdout.splitlines():
            if not line.strip() or line.strip().startswith("UNIT") or line.strip().startswith("JOB"):
                continue
            parts = line.split()
            if len(parts) >= 4:
                unit = parts[0]
                active = parts[2]
                sub = parts[3]
                description = " ".join(parts[4:]) if len(parts) > 4 else ""
                units.append({
                    "unit": unit,
                    "active": active,
                    "sub": sub,
                    "description": description,
                })
    return units


def check_ownership():
    registry = _load_registry()
    services = registry.get("services", {})
    live_units = _collect_services()
    live_map = {u["unit"]: u for u in live_units}

    findings = []
    checked = set()

    for unit_name, expected in services.items():
        desired = expected.get("desired_state", "any")
        live = live_map.get(unit_name)
        actual_active = live["active"] if live else "unknown"
        actual_sub = live["sub"] if live else "unknown"
        checked.add(unit_name)

        if desired == "active" and actual_active != "active":
            findings.append({
                "type": "service_down",
                "unit": unit_name,
                "desired": desired,
                "actual": actual_active,
                "actual_sub": actual_sub,
                "criticality": expected.get("criticality", "medium"),
                "reason": expected.get("reason"),
            })
        elif desired == "inactive" and actual_active == "active":
            findings.append({
                "type": "unexpected_active",
                "unit": unit_name,
                "desired": desired,
                "actual": actual_active,
                "actual_sub": actual_sub,
                "criticality": expected.get("criticality", "low"),
                "reason": expected.get("reason"),
            })

    # 미등록 활성 서비스 탐지. 비활성 unit은 설치 흔적일 뿐 shadow runtime이 아니다.
    allow = set(services.keys()) | set(registry.get("allowlist_inactive", []))
    owned_prefixes = registry.get("owned_prefixes", [])
    for unit_name, live in live_map.items():
        if unit_name in allow:
            continue
        if not any(unit_name.startswith(pref) for pref in owned_prefixes):
            continue
        if not unit_name.endswith(".service"):
            continue
        if live.get("active") == "active":
            findings.append({
                "type": "unregistered_active",
                "unit": unit_name,
                "actual": live.get("active"),
                "actual_sub": live.get("sub"),
            })

    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "registry_version": registry.get("version"),
        "registry_path": str(SERVICES_PATH),
        "findings": findings,
    }


def main():
    data = check_ownership()
    status = "pass" if not data["findings"] else "fail"
    out = {
        "command": "service-ownership-registry",
        "status": status,
        **data,
    }
    return emit(out)


if __name__ == "__main__":
    raise SystemExit(main())
