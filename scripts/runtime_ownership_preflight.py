#!/usr/bin/env python3
"""Read-only preflight for Hermes service ownership and canonical paths."""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

try:
    from scripts.gateway_topology import CANONICAL_GATEWAY_UNIT, INDIVIDUAL_GATEWAY_UNITS
except ModuleNotFoundError:
    from gateway_topology import CANONICAL_GATEWAY_UNIT, INDIVIDUAL_GATEWAY_UNITS

ROOT = Path(__file__).resolve().parents[1]
CANONICAL_UNIT_DIR = ROOT / "systemd" / "user"
_cand_installed = ROOT.parent / ".config" / "systemd" / "user"
INSTALLED_USER_UNIT_DIR = _cand_installed if _cand_installed.is_dir() else Path.home() / ".config" / "systemd" / "user"
PORT = 18081
USER_PROXY = "hermes-llm-proxy.service"
USER_GATEWAYS = (CANONICAL_GATEWAY_UNIT,)


def _run(args: list[str], timeout: float = 3.0) -> tuple[int, str, str]:
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "").strip(), (p.stderr or "").strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 125, "", str(exc)


def _service_state(scope: str, unit: str) -> dict[str, str]:
    prefix = ["systemctl"] if scope == "system" else ["systemctl", "--user"]
    rc, out, err = _run(prefix + ["is-active", unit])
    return {"scope": scope, "unit": unit, "state": out or ("unknown" if rc == 125 else "inactive"), "rc": str(rc), "detail": err}


def _unit_file_state(unit: str) -> str:
    """Return the user-unit policy state without changing systemd state."""
    rc, out, _ = _run(["systemctl", "--user", "is-enabled", unit])
    return out or ("unknown" if rc == 125 else "disabled")


def _port_owners(port: int = PORT) -> list[dict[str, str]]:
    rc, out, _ = _run(["ss", "-ltnp", "(", "sport", "=", f":{port}", ")"])
    if rc != 0:
        return []
    owners: list[dict[str, str]] = []
    for match in re.finditer(r'users:\(\("([^"]+)",pid=(\d+)', out):
        pid = match.group(2)
        _, cmd, _ = _run(["ps", "-p", pid, "-o", "args="], timeout=1.0)
        owners.append({"process": match.group(1), "pid": pid, "command": cmd})
    return owners


def _check(name: str, status: str, message: str, **details: object) -> dict[str, object]:
    result: dict[str, object] = {"name": name, "status": status, "message": message}
    if details:
        result["details"] = details
    return result


def _inline_profile_secret_files() -> list[str]:
    """Find profile config files carrying a literal Telegram bot token.

    This is an audit-only warning. Migration is intentionally separate so a
    preflight cannot break a working gateway by moving credentials implicitly.
    """
    findings = []
    profiles_dir = ROOT / "profiles"
    pattern = re.compile(r"^\s*token:\s*\d{8,}:[A-Za-z0-9_-]{20,}\s*$", re.MULTILINE)
    for path in sorted(profiles_dir.glob("*/config.y*ml")) if profiles_dir.exists() else []:
        try:
            if pattern.search(path.read_text(encoding="utf-8", errors="ignore")):
                findings.append(str(path.relative_to(ROOT)))
        except OSError:
            continue
    return findings


def _unit_definition_drift(
    canonical_dir: Path = CANONICAL_UNIT_DIR,
    installed_dir: Path = INSTALLED_USER_UNIT_DIR,
) -> list[str]:
    """Return canonical user units whose installed definitions differ."""
    if not canonical_dir.is_dir():
        return []
    drifted = []
    for canonical in sorted(canonical_dir.glob("*.service")):
        installed = installed_dir / canonical.name
        if not installed.is_file() or canonical.read_bytes() != installed.read_bytes():
            drifted.append(canonical.name)
    return drifted


def collect() -> dict[str, object]:
    env_home = Path(os.environ.get("HERMES_HOME", str(ROOT))).expanduser().resolve()
    checks: list[dict[str, object]] = []
    checks.append(_check(
        "canonical_home", "pass" if env_home == ROOT else "fail",
        "HERMES_HOME canonical path check", expected=str(ROOT), actual=str(env_home),
    ))

    for path in [ROOT / "scripts" / "llm_proxy.py", ROOT / "scripts" / "triage_gate.py", ROOT / "scripts" / "roi_calculator.py"]:
        checks.append(_check("required_file", "pass" if path.is_file() else "fail", str(path), path=str(path)))

    system_proxy = _service_state("system", USER_PROXY)
    user_proxy = _service_state("user", USER_PROXY)
    gateway_services = [_service_state("user", unit) for unit in USER_GATEWAYS]
    individual_services = [_service_state("user", unit) for unit in INDIVIDUAL_GATEWAY_UNITS]
    individual_unit_states = {unit: _unit_file_state(unit) for unit in INDIVIDUAL_GATEWAY_UNITS}
    user_gateway = gateway_services[0]
    owners = _port_owners()
    proxy_owners = [o for o in owners if "llm_proxy" in o.get("command", "") or "uvicorn" in o.get("command", "")]
    # 사용자 프록시 unit이 inactive일 때만 gateway 자식 프록시로 판정한다.
    # 두 unit이 모두 active인 경우에는 unit 자체가 포트를 소유한 것으로 본다.
    embedded_proxy = user_gateway["state"] == "active" and user_proxy["state"] != "active" and len(proxy_owners) == 1
    proxy_status = "pass" if user_proxy["state"] == "active" or embedded_proxy else "fail"
    proxy_message = "user proxy is active" if user_proxy["state"] == "active" else "gateway-owned proxy is active" if embedded_proxy else f"user proxy is {user_proxy['state']} and no gateway-owned proxy found"
    checks.append(_check("user_proxy_service", proxy_status, proxy_message, service=user_proxy, embedded_in_gateway=embedded_proxy))
    checks.append(_check("user_gateway_service", "pass" if any(item["state"] == "active" for item in gateway_services) else "warn", "named gateway service is active" if any(item["state"] == "active" for item in gateway_services) else "named gateway services are inactive", services=gateway_services))
    active_individual = [item["unit"] for item in individual_services if item["state"] == "active"]
    checks.append(_check(
        "individual_gateway_units_retired",
        "fail" if active_individual else "pass",
        "shared gateway owns profile workers; individual units must be inactive",
        active=active_individual,
    ))
    unmasked_individual = [unit for unit, state in individual_unit_states.items() if state != "masked"]
    checks.append(_check(
        "individual_gateway_units_masked",
        "fail" if unmasked_individual else "pass",
        "individual gateway units must remain masked under shared-gateway ownership",
        states=individual_unit_states,
        unmasked=unmasked_individual,
    ))
    duplicate = system_proxy["state"] == "active" or (user_proxy["state"] == "active" and embedded_proxy)
    checks.append(_check("duplicate_service_scope", "fail" if duplicate else "pass", "single proxy owner", system=system_proxy, user=user_proxy, embedded_in_gateway=embedded_proxy))
    # 2026-12-11: 같은 PID가 docker bridge IP(172.17/172.28)와 loopback에 동시에 바인딩하면
    # ss 결과에 같은 프로세스가 여러 줄로 나와 owner 수가 부풀려진다. PID 기준으로 중복을 제거한다.
    distinct = {}
    for o in owners:
        distinct.setdefault(o.get("pid"), o)
    owners = list(distinct.values())
    proxy_owners = [o for o in owners if "llm_proxy" in o.get("command", "") or "uvicorn" in o.get("command", "")]
    # 2026-12-11: docker_forwarder는 같은 포트를 docker bridge IP(172.17/172.28)로 노출하는
    # 정규 구성요소다(컨테이너가 127.0.0.1에 닿지 못하기 때문). 프록시 소유자는 1개,
    # 나머지는 docker_forwarder만 허용한다.
    others = [o for o in owners if o not in proxy_owners]
    stray = [o for o in others if "docker_forwarder" not in o.get("command", "")]
    status = "pass" if len(proxy_owners) == 1 and not stray else ("warn" if not owners else "fail")
    checks.append(_check("port_ownership", status, f"port {PORT} ownership", owners=owners))

    inline_secrets = _inline_profile_secret_files()
    checks.append(_check(
        "profile_secret_reference",
        "warn" if inline_secrets else "pass",
        "profile config should reference canonical secret storage",
        files=inline_secrets,
    ))

    unit_drift = _unit_definition_drift()
    checks.append(_check(
        "canonical_user_unit_definitions",
        "fail" if unit_drift else "pass",
        "installed user units match canonical definitions",
        drifted=unit_drift,
    ))

    failures = sum(c["status"] == "fail" for c in checks)
    warnings = sum(c["status"] == "warn" for c in checks)
    return {"ok": failures == 0, "status": "FAIL" if failures else ("WARN" if warnings else "PASS"), "canonical_root": str(ROOT), "checks": checks, "summary": {"fail": failures, "warn": warnings, "pass": len(checks) - failures - warnings}}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = collect()
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"[runtime_ownership_preflight] {report['status']}")
        for check in report["checks"]:
            print(f"{check['status'].upper():5} {check['name']}: {check['message']}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
