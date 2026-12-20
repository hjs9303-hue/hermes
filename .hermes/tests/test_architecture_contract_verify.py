from copy import deepcopy
from pathlib import Path

import yaml

from scripts import architecture_contract_verify as contract


ROOT = Path(__file__).resolve().parents[1]


def _documents():
    ownership = yaml.safe_load((ROOT / contract.OWNERSHIP_PATH).read_text(encoding="utf-8"))
    registry = yaml.safe_load((ROOT / contract.SERVICES_PATH).read_text(encoding="utf-8"))
    routes = yaml.safe_load((ROOT / contract.ROUTES_PATH).read_text(encoding="utf-8"))
    derived = yaml.safe_load((ROOT / contract.DERIVED_REGISTRY_PATH).read_text(encoding="utf-8"))
    return ownership, registry, routes, derived


def test_live_architecture_contract_is_consistent():
    report = contract.collect(ROOT)
    assert report == {
        "ok": True,
        "status": "PASS",
        "bot_profiles": 12,
        "gateway_profiles": 7,
        "direct_profiles": 5,
        "errors": [],
    }


def test_contract_rejects_missing_profile_and_unit():
    ownership, registry, routes, derived = _documents()
    registry = deepcopy(registry)
    registry["profiles"].remove("hermes_codex_bot")
    registry["services"].pop("hermes-codex-bot")

    errors = contract.validate_documents(ownership, registry, routes, derived, root=ROOT)

    assert any("missing=['hermes_codex_bot']" in error for error in errors)
    assert any("hermes-codex-bot.service" in error for error in errors)


def test_contract_rejects_duplicate_unit_owner():
    ownership, registry, routes, derived = _documents()
    registry = deepcopy(registry)
    registry["services"]["duplicate-codex"] = deepcopy(registry["services"]["hermes-codex-bot"])

    errors = contract.validate_documents(ownership, registry, routes, derived, root=ROOT)

    assert any("duplicates unit ownership" in error for error in errors)


def test_contract_rejects_document_only_ownership_target():
    ownership, registry, routes, derived = _documents()
    ownership = deepcopy(ownership)
    ownership["status"] = "target_design"
    ownership["domains"]["bot_profiles"]["source_of_truth"] = "profile_config_and_parent_routes"

    errors = contract.validate_documents(ownership, registry, routes, derived, root=ROOT)

    assert "OWNERSHIP.yaml status must be active_contract" in errors
    assert any("bot_profiles source must be scripts/gateway_topology.py" in error for error in errors)


def test_contract_rejects_stale_derived_registry():
    ownership, registry, routes, derived = _documents()
    derived = deepcopy(derived)
    derived["profiles"] = derived["profiles"][:-1]

    errors = contract.validate_documents(ownership, registry, routes, derived, root=ROOT)

    assert "derived cron registry profiles are stale; run scripts/registry_sync.py" in errors


def test_contract_rejects_gateway_ownership_drift():
    ownership, registry, routes, derived = _documents()
    registry = deepcopy(registry)
    gateway = registry["services"]["hermes-gateway"]
    gateway["profiles"] = gateway["profiles"][:-1]
    gateway["source_roots"] = ["missing-gateway-source"]

    errors = contract.validate_documents(ownership, registry, routes, derived, root=ROOT)

    assert "canonical gateway profiles do not match multiplex topology" in errors
    assert "canonical gateway must own hermes-agent/gateway source root" in errors
    assert any("source_root is missing" in error for error in errors)


def test_contract_rejects_direct_bot_without_isolated_source_root():
    ownership, registry, routes, derived = _documents()
    registry = deepcopy(registry)
    registry["services"]["hermes-antigravity2-bot"].pop("source_roots")

    errors = contract.validate_documents(ownership, registry, routes, derived, root=ROOT)

    assert "service hermes-antigravity2-bot has no declared code ownership" in errors
    assert any("profiles/hermes_antigravity2_bot" in error for error in errors)


def test_contract_rejects_unverified_legacy_worker_claiming_running():
    ownership, registry, routes, derived = _documents()
    registry = deepcopy(registry)
    registry["cron_jobs"]["hermes-nas-ocr-pipeline"]["desired_state"] = "active"

    errors = contract.validate_documents(ownership, registry, routes, derived, root=ROOT)

    assert any("hermes-nas-ocr-pipeline cannot claim active" in error for error in errors)


def test_contract_rejects_actual_status_in_desired_registry():
    ownership, registry, routes, derived = _documents()
    registry = deepcopy(registry)
    registry["services"]["hermes-gateway"]["status"] = "running"

    errors = contract.validate_documents(ownership, registry, routes, derived, root=ROOT)

    assert "service hermes-gateway must not store actual status in desired-services registry" in errors
