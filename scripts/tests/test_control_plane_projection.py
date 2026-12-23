import json
from datetime import datetime, timedelta, timezone

from scripts import control_plane_projection
from scripts.runtime_manifest import EXPECTED_RUNTIME_UNITS


def _unit(name: str, active: str = "active") -> dict:
    return {
        "unit": name,
        "ActiveState": active,
        "SubState": "running" if active == "active" else "failed",
        "Result": "success" if active == "active" else "exit-code",
        "query_rc": 0,
    }


def _write_manifest(path, *, captured_at: str, units: list[dict]) -> None:
    path.write_text(json.dumps({
        "schema": "hermes.runtime-manifest.v1",
        "captured_at": captured_at,
        "units": units,
        "processes": [],
    }), encoding="utf-8")


def test_terminal_failed_final_is_reported_without_blocking(monkeypatch):
    monkeypatch.setattr(
        control_plane_projection,
        "latest_jobs",
        lambda **_: {
            "closed": {"state": "FAILED_FINAL", "occurred_at": "2026-09-16T00:00:00+00:00"},
            "done": {"state": "SUCCEEDED", "occurred_at": "2026-09-16T00:00:00+00:00"},
        },
    )
    result = control_plane_projection.execution_projection()
    assert result["status"] == "OK"
    assert result["blocking_count"] == 0
    assert result["terminal_failed_final"] == 1


def test_invalid_ledger_rows_require_manual_review(monkeypatch):
    monkeypatch.setattr(
        control_plane_projection,
        "latest_jobs",
        lambda **_: ({}, {"invalid_row_count": 1, "invalid_rows": [{"line": 9, "error": "JSONDecodeError"}]}),
    )

    result = control_plane_projection.execution_projection()

    assert result["status"] == "DEGRADED"
    assert result["blocking_count"] == 1
    assert result["ledger_integrity"]["invalid_rows"][0]["line"] == 9
    assert result["review_required"][0]["reason"] == "ledger_row_invalid"


def test_manifest_expiry_has_grace_beyond_refresh_schedule():
    assert (
        control_plane_projection.RUNTIME_MANIFEST_MAX_AGE_SECONDS
        > control_plane_projection.RUNTIME_MANIFEST_REFRESH_INTERVAL_SECONDS
    )


def test_fresh_complete_manifest_is_valid_time_bounded_evidence(tmp_path, monkeypatch):
    manifest = tmp_path / "runtime_manifest.json"
    captured_at = datetime.now(timezone.utc).isoformat()
    _write_manifest(manifest, captured_at=captured_at, units=[_unit(name) for name in EXPECTED_RUNTIME_UNITS])
    monkeypatch.setattr(control_plane_projection, "MANIFEST_PATH", manifest)

    result = control_plane_projection.runtime_projection()

    assert result["status"] == "OK"
    assert result["observed_at"] == captured_at
    assert result["valid_until"] is not None
    assert result["is_fresh"] is True
    assert result["missing_units"] == []
    assert result["unhealthy_units"] == []


def test_manifest_missing_expected_unit_fails_closed(tmp_path, monkeypatch):
    manifest = tmp_path / "runtime_manifest.json"
    _write_manifest(
        manifest,
        captured_at=datetime.now(timezone.utc).isoformat(),
        units=[_unit(name) for name in EXPECTED_RUNTIME_UNITS[:-1]],
    )
    monkeypatch.setattr(control_plane_projection, "MANIFEST_PATH", manifest)

    result = control_plane_projection.runtime_projection()

    assert result["status"] == "DEGRADED"
    assert result["missing_units"] == [EXPECTED_RUNTIME_UNITS[-1]]


def test_manifest_with_inactive_expected_unit_fails_closed(tmp_path, monkeypatch):
    manifest = tmp_path / "runtime_manifest.json"
    units = [_unit(name) for name in EXPECTED_RUNTIME_UNITS]
    units[0] = _unit(EXPECTED_RUNTIME_UNITS[0], active="failed")
    _write_manifest(manifest, captured_at=datetime.now(timezone.utc).isoformat(), units=units)
    monkeypatch.setattr(control_plane_projection, "MANIFEST_PATH", manifest)

    result = control_plane_projection.runtime_projection()

    assert result["status"] == "DEGRADED"
    assert result["unhealthy_units"][0]["unit"] == EXPECTED_RUNTIME_UNITS[0]


def test_expired_manifest_is_stale_not_complete(tmp_path, monkeypatch):
    manifest = tmp_path / "runtime_manifest.json"
    captured_at = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    _write_manifest(manifest, captured_at=captured_at, units=[_unit(name) for name in EXPECTED_RUNTIME_UNITS])
    monkeypatch.setattr(control_plane_projection, "MANIFEST_PATH", manifest)

    result = control_plane_projection.runtime_projection()

    assert result["status"] == "STALE"
    assert result["is_fresh"] is False
    assert "runtime manifest freshness expired" in result["reasons"]
