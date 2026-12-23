#!/usr/bin/env python3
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

import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERMES_HOME = Path(os.environ.get("HERMES_HOME", str(Path.home() / ".hermes"))).resolve()
REGISTRY_PATH = HERMES_HOME / "governance" / "verification" / "service_ownership.yaml"
DEFAULT_REGISTRY = {
    "version": "1.0",
    "owned_prefixes": ["hermes-", "phantom_service_alert@"],
    "services": {
        "hermes-gateway.service": {"desired_state": "active", "criticality": "high"},
        "hermes-telegram-dispatcher.service": {"desired_state": "active", "criticality": "high"},
        "hermes-llm-proxy.service": {"desired_state": "active", "criticality": "high"},
        "hermes-gate-watch.service": {"desired_state": "active", "criticality": "high"},
        "hermes-executor-poller.service": {"desired_state": "active", "criticality": "high"},
        "hermes-watcher.service": {"desired_state": "active", "criticality": "high"},
        "hermes-dailybrief-worker.service": {"desired_state": "active", "criticality": "medium"},
        "hermes-dashboard-web.service": {"desired_state": "active", "criticality": "medium"},
        "hermes-postgres.service": {"desired_state": "active", "criticality": "high"},
        "hermes-news-consumer.service": {"desired_state": "inactive", "criticality": "low", "reason": "replaced"},
        "hermes-state-verify.service": {"desired_state": "inactive", "criticality": "low", "reason": "replaced"},
    },
    "allowlist_inactive": [
        "archive-health-gate.service",
        "knowledge-index-refresh.service",
        "meta-loop-weekly.service",
        "service-ttl-archive.service",
        "state-db-retention.service",
        "state-db-wal-checkpoint.service",
        "scripts-symlink-verify.service",
        "skill-usage-tracker.service",
    ],
}


def _run(cmd: list | str, **kwargs):
    if isinstance(cmd, str):
        cmd = ["bash", "-lc", cmd]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=kwargs.get("timeout", 60))


def _load_registry():
    if not REGISTRY_PATH.exists():
        return DEFAULT_REGISTRY
    import yaml
    try:
        data = yaml.safe_load(REGISTRY_PATH.read_text())
        return data if isinstance(data, dict) else DEFAULT_REGISTRY
    except Exception:
        return DEFAULT_REGISTRY


def _collect_services():
    rc = _run(["systemctl", "--user", "list-units", "--type=service", "--all", "--no-pager", "--plain"])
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

    # 미등록 서비스 탐지: owned prefix만 + allowlist 예외
    allow = set(services.keys()) | set(registry.get("allowlist_inactive", []))
    owned_prefixes = registry.get("owned_prefixes", [])
    for unit_name, live in live_map.items():
        if unit_name in allow:
            continue
        if not any(unit_name.startswith(pref) for pref in owned_prefixes):
            continue
        if live.get("active") == "inactive" and live.get("sub") == "dead":
            findings.append({
                "type": "unregistered_inactive",
                "unit": unit_name,
                "actual": "inactive",
                "actual_sub": "dead",
            })

    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "registry_version": registry.get("version"),
        "registry_path": str(REGISTRY_PATH),
        "findings": findings,
    }


def main():
    data = check_ownership()
    status = "PASS" if not data["findings"] else "FAIL"
    out = {
        "command": "service-ownership-registry",
        "status": status,
        **data,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    sys.exit(0 if status == "PASS" else 1)


if __name__ == "__main__":
    main()
