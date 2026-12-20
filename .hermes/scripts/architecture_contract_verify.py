#!/usr/bin/env python3
"""Fail closed when Hermes ownership, services, and bot topology drift apart.

This verifier is read-only.  It turns the existing ownership design, service
registry, and Telegram topology into one deploy-time contract without adding
another runtime registry.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.gateway_topology import (  # noqa: E402
    ALL_BOT_PROFILES,
    ALL_BOT_UNITS,
    CANONICAL_GATEWAY_UNIT,
    DIRECT_BOT_UNITS,
    MULTIPLEX_PROFILES,
)

OWNERSHIP_PATH = Path("docs/architecture/2026-09-19-hermes-audit/OWNERSHIP.yaml")
SERVICES_PATH = Path("registry/services/services.yaml")
ROUTES_PATH = Path("resources/config/bots/jiwoo_hermes_bot.yaml")
DERIVED_REGISTRY_PATH = Path("cron/registry.yaml")
REQUIRED_RULES = {
    "one_fact_one_write_owner",
    "derived_status_is_read_only",
    "migrations_own_ddl",
    "outputs_are_not_source_of_truth",
}
REQUIRED_DOMAIN_SOURCES = {
    "desired_services": "registry/services/services.yaml",
    "bot_profiles": "scripts/gateway_topology.py",
}
LOCAL_SUFFIXES = {".yaml", ".yml", ".py", ".md", ".db"}


def _load_yaml(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"expected YAML mapping: {path}")
    return data


def _values(value: Any) -> list[Any]:
    return value if isinstance(value, list) else [value]


def _local_source_paths(source: Any) -> list[str]:
    paths: list[str] = []
    for item in _values(source):
        if not isinstance(item, str) or "://" in item or item.startswith("one_of("):
            continue
        candidate = Path(item)
        if candidate.suffix.lower() in LOCAL_SUFFIXES and "/" in item:
            paths.append(item)
        elif item == "AGENTS.md":
            paths.append(item)
    return paths


def validate_documents(
    ownership: dict[str, Any],
    registry: dict[str, Any],
    routes: dict[str, Any],
    derived_registry: dict[str, Any] | None = None,
    *,
    root: Path = ROOT,
) -> list[str]:
    errors: list[str] = []

    if ownership.get("status") != "active_contract":
        errors.append("OWNERSHIP.yaml status must be active_contract")
    if ownership.get("enforced_by") != "scripts/architecture_contract_verify.py":
        errors.append("OWNERSHIP.yaml must name the canonical contract verifier")

    rules = ownership.get("rules") or []
    missing_rules = sorted(REQUIRED_RULES - set(rules))
    if missing_rules:
        errors.append(f"ownership rules missing: {', '.join(missing_rules)}")

    domains = ownership.get("domains")
    if not isinstance(domains, dict) or not domains:
        errors.append("ownership domains must be a non-empty mapping")
        domains = {}
    for name, domain in domains.items():
        if not isinstance(domain, dict):
            errors.append(f"ownership domain {name} must be a mapping")
            continue
        for field in ("owner", "source_of_truth", "read", "write"):
            if not domain.get(field):
                errors.append(f"ownership domain {name} missing {field}")
        for relative in _local_source_paths(domain.get("source_of_truth")):
            path = Path(relative)
            resolved = path if path.is_absolute() else root / path
            if not resolved.exists():
                errors.append(f"ownership domain {name} points to missing source: {relative}")

    for name, expected_source in REQUIRED_DOMAIN_SOURCES.items():
        actual = (domains.get(name) or {}).get("source_of_truth")
        if actual != expected_source:
            errors.append(f"ownership domain {name} source must be {expected_source}, got {actual}")

    profiles = registry.get("profiles") or []
    duplicate_profiles = sorted(name for name, count in Counter(profiles).items() if count > 1)
    if duplicate_profiles:
        errors.append(f"service registry duplicates profiles: {', '.join(duplicate_profiles)}")
    expected_profiles = set(ALL_BOT_PROFILES)
    actual_profiles = set(profiles)
    if actual_profiles != expected_profiles:
        missing = sorted(expected_profiles - actual_profiles)
        extra = sorted(actual_profiles - expected_profiles)
        errors.append(f"service registry profile drift: missing={missing}, extra={extra}")
    if derived_registry is not None:
        derived_profiles = derived_registry.get("profiles") or []
        if derived_profiles != profiles:
            errors.append("derived cron registry profiles are stale; run scripts/registry_sync.py")

    services = registry.get("services")
    if not isinstance(services, dict):
        errors.append("service registry services must be a mapping")
        services = {}
    unit_rows: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    for name, service in services.items():
        if not isinstance(service, dict):
            errors.append(f"service {name} must be a mapping")
            continue
        unit = service.get("unit_name")
        if "status" in service:
            errors.append(f"service {name} must not store actual status in desired-services registry")
        desired_state = service.get("desired_state")
        if desired_state not in {"active", "inactive", "any"}:
            errors.append(f"service {name} has invalid desired_state: {desired_state}")
        if unit:
            unit_rows.setdefault(str(unit), []).append((name, service))
        source_files = service.get("source_files") or []
        if isinstance(source_files, str):
            source_files = [source_files]
        if not isinstance(source_files, list):
            errors.append(f"service {name} source_files must be a list")
            source_files = []
        for source_file in source_files:
            if not isinstance(source_file, str) or not source_file.strip():
                errors.append(f"service {name} has an invalid source_file")
                continue
            resolved = root / source_file
            if not resolved.is_file():
                errors.append(f"service {name} source_file is missing: {source_file}")
        source_roots = service.get("source_roots") or []
        if isinstance(source_roots, str):
            source_roots = [source_roots]
        if not isinstance(source_roots, list):
            errors.append(f"service {name} source_roots must be a list")
            source_roots = []
        for source_root in source_roots:
            if not isinstance(source_root, str) or not source_root.strip():
                errors.append(f"service {name} has an invalid source_root")
                continue
            resolved = root / source_root
            if not resolved.is_dir():
                errors.append(f"service {name} source_root is missing: {source_root}")
        if service.get("type") in {"service", "worker"} and not (source_files or source_roots):
            errors.append(f"service {name} has no declared code ownership")
    duplicate_units = sorted(unit for unit, rows in unit_rows.items() if len(rows) > 1)
    if duplicate_units:
        errors.append(f"service registry duplicates unit ownership: {', '.join(duplicate_units)}")
    actual_units = set(unit_rows)
    missing_units = sorted(set(ALL_BOT_UNITS) - actual_units)
    if missing_units:
        errors.append(f"service registry missing bot units: {', '.join(missing_units)}")
    if CANONICAL_GATEWAY_UNIT in unit_rows:
        gateway_service = unit_rows[CANONICAL_GATEWAY_UNIT][0][1]
        gateway_profile = gateway_service.get("profile")
        if gateway_profile not in MULTIPLEX_PROFILES:
            errors.append(f"canonical gateway profile is not multiplexed: {gateway_profile}")
        gateway_profiles = gateway_service.get("profiles") or []
        if list(gateway_profiles) != list(MULTIPLEX_PROFILES):
            errors.append("canonical gateway profiles do not match multiplex topology")
        if "hermes-agent/gateway" not in (gateway_service.get("source_roots") or []):
            errors.append("canonical gateway must own hermes-agent/gateway source root")
    for profile, unit in DIRECT_BOT_UNITS.items():
        rows = unit_rows.get(unit) or []
        if rows:
            direct_service = rows[0][1]
            if direct_service.get("profile") != profile:
                errors.append(f"direct bot unit {unit} must own profile {profile}")
            expected_root = f"profiles/{profile}"
            if expected_root not in (direct_service.get("source_roots") or []):
                errors.append(f"direct bot unit {unit} must own source root {expected_root}")

    legacy_cron_jobs = registry.get("cron_jobs") or {}
    if not isinstance(legacy_cron_jobs, dict):
        errors.append("service registry cron_jobs must be a mapping")
        legacy_cron_jobs = {}
    for name, job in legacy_cron_jobs.items():
        if not isinstance(job, dict):
            errors.append(f"legacy cron job {name} must be a mapping")
            continue
        if job.get("type") == "worker" and job.get("unit_name") and job.get("desired_state") == "active":
            errors.append(
                f"legacy cron worker {name} cannot claim active; "
                "move a verified unit into services or mark it unconfigured"
            )

    route_rows = ((routes.get("gateway") or {}).get("profile_routes") or [])
    route_profiles = [row.get("profile") for row in route_rows if isinstance(row, dict)]
    if set(route_profiles) != set(MULTIPLEX_PROFILES) or len(route_profiles) != len(MULTIPLEX_PROFILES):
        errors.append("gateway profile routes do not match canonical multiplex topology")

    for profile in ALL_BOT_PROFILES:
        profile_dir = root / "profiles" / profile
        if not profile_dir.is_dir():
            errors.append(f"canonical bot profile directory missing: {profile}")
            continue
        if not any((profile_dir / name).is_file() for name in ("config.yaml", "config.yml")):
            errors.append(f"canonical bot profile config missing: {profile}")

    return errors


def collect(root: Path = ROOT) -> dict[str, Any]:
    try:
        ownership = _load_yaml(root / OWNERSHIP_PATH)
        registry = _load_yaml(root / SERVICES_PATH)
        routes = _load_yaml(root / ROUTES_PATH)
        derived_registry = _load_yaml(root / DERIVED_REGISTRY_PATH)
        errors = validate_documents(
            ownership,
            registry,
            routes,
            derived_registry,
            root=root,
        )
    except (OSError, ValueError, yaml.YAMLError) as exc:
        errors = [f"contract unreadable: {exc}"]
    return {
        "ok": not errors,
        "status": "PASS" if not errors else "FAIL",
        "bot_profiles": len(ALL_BOT_PROFILES),
        "gateway_profiles": len(MULTIPLEX_PROFILES),
        "direct_profiles": len(DIRECT_BOT_UNITS),
        "errors": errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="emit the complete result as JSON")
    args = parser.parse_args()
    report = collect()
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    elif report["ok"]:
        print(
            "[architecture_contract_verify] PASS: "
            f"{report['bot_profiles']} bots "
            f"({report['gateway_profiles']} gateway + {report['direct_profiles']} direct), "
            "ownership and service registry aligned"
        )
    else:
        print("[architecture_contract_verify] FAIL", file=sys.stderr)
        for error in report["errors"]:
            print(f"  - {error}", file=sys.stderr)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
