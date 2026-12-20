from pathlib import Path

import yaml

from scripts import service_ownership_registry as ownership


def test_registry_derives_desired_service_state_from_services_ssot(tmp_path, monkeypatch):
    path = tmp_path / "services.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "version": "2.0",
                "services": {
                    "gateway": {
                        "unit_name": "gateway.service",
                        "desired_state": "active",
                        "criticality": "high",
                    },
                    "timer": {
                        "unit_name": "refresh.timer",
                        "desired_state": "active",
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(ownership, "SERVICES_PATH", path)

    registry = ownership._load_registry()

    assert registry["services"]["gateway.service"]["desired_state"] == "active"
    assert registry["services"]["refresh.timer"]["desired_state"] == "active"
    assert registry["version"] == "2.0"


def test_ownership_compares_desired_state_with_live_systemd_state(tmp_path, monkeypatch):
    path = tmp_path / "services.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "services": {
                    "worker": {
                        "unit_name": "worker.service",
                        "desired_state": "active",
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(ownership, "SERVICES_PATH", path)
    monkeypatch.setattr(ownership, "INACTIVE_SERVICE_GUARDS", {})
    monkeypatch.setattr(ownership, "ALLOWLIST_INACTIVE", [])
    monkeypatch.setattr(ownership, "_collect_services", lambda: [])

    report = ownership.check_ownership()

    assert report["registry_path"] == str(path)
    assert report["findings"] == [
        {
            "type": "service_down",
            "unit": "worker.service",
            "desired": "active",
            "actual": "unknown",
            "actual_sub": "unknown",
            "criticality": "medium",
            "reason": None,
        }
    ]


def test_inactive_unregistered_unit_is_not_reported(tmp_path, monkeypatch):
    path = tmp_path / "services.yaml"
    path.write_text("services: {}\n", encoding="utf-8")
    monkeypatch.setattr(ownership, "SERVICES_PATH", path)
    monkeypatch.setattr(ownership, "INACTIVE_SERVICE_GUARDS", {})
    monkeypatch.setattr(ownership, "ALLOWLIST_INACTIVE", [])
    monkeypatch.setattr(
        ownership,
        "_collect_services",
        lambda: [{"unit": "hermes-old.service", "active": "inactive", "sub": "dead"}],
    )

    assert ownership.check_ownership()["findings"] == []


def test_active_unregistered_service_is_reported(tmp_path, monkeypatch):
    path = tmp_path / "services.yaml"
    path.write_text("services: {}\n", encoding="utf-8")
    monkeypatch.setattr(ownership, "SERVICES_PATH", path)
    monkeypatch.setattr(ownership, "INACTIVE_SERVICE_GUARDS", {})
    monkeypatch.setattr(ownership, "ALLOWLIST_INACTIVE", [])
    monkeypatch.setattr(
        ownership,
        "_collect_services",
        lambda: [{"unit": "hermes-shadow.service", "active": "active", "sub": "running"}],
    )

    assert ownership.check_ownership()["findings"] == [{
        "type": "unregistered_active",
        "unit": "hermes-shadow.service",
        "actual": "active",
        "actual_sub": "running",
    }]


def test_main_returns_failure_exit_code(monkeypatch):
    monkeypatch.setattr(
        ownership,
        "check_ownership",
        lambda: {"findings": [{"type": "service_down"}]},
    )
    emitted = []
    monkeypatch.setattr(
        ownership,
        "emit",
        lambda result: emitted.append(result) or (1 if result["status"] == "fail" else 0),
    )

    assert ownership.main() == 1
    assert emitted[0]["status"] == "fail"
