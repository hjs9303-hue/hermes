from pathlib import Path

import yaml

from scripts.gateway_topology import (
    ALL_BOT_PROFILES,
    ALL_BOT_UNITS,
    DIRECT_BOT_PROFILES,
    DIRECT_BOT_UNITS,
    MULTIPLEX_PROFILES,
)


ROOT = Path(__file__).resolve().parents[1]


def test_configured_gateway_routes_match_topology_ssot():
    config = yaml.safe_load(
        (ROOT / "resources/config/bots/jiwoo_hermes_bot.yaml").read_text(encoding="utf-8")
    )
    routes = {row["profile"] for row in config["gateway"]["profile_routes"]}
    assert routes == set(MULTIPLEX_PROFILES)


def test_operational_scripts_do_not_duplicate_profile_lists():
    for relative in (
        "scripts/gateway_restart_verify.sh",
        "scripts/telegram_409_verify.sh",
        "scripts/gateway_preflight.py",
    ):
        text = (ROOT / relative).read_text(encoding="utf-8")
        assert "gateway_topology" in text, relative


def test_gateway_start_preflight_enforces_architecture_contract():
    text = (ROOT / "scripts/gateway_preflight.py").read_text(encoding="utf-8")
    assert "architecture_contract_verify" in text
    assert "collect_architecture_contract" in text


def test_complete_telegram_topology_has_seven_gateway_and_five_direct_profiles():
    assert len(MULTIPLEX_PROFILES) == 7
    assert len(DIRECT_BOT_PROFILES) == 5
    assert len(ALL_BOT_PROFILES) == 12
    assert len(set(ALL_BOT_PROFILES)) == 12
    assert set(DIRECT_BOT_PROFILES) == set(DIRECT_BOT_UNITS)
    assert len(ALL_BOT_UNITS) == 6


def test_fleet_health_checks_consume_complete_topology_ssot():
    for relative in (
        "scripts/hermes_doctor.py",
        "scripts/telegram_health_check.py",
        "scripts/telegram_health_check.sh",
    ):
        text = (ROOT / relative).read_text(encoding="utf-8")
        assert "gateway_topology" in text, relative
        assert "ALL_BOT_" in text, relative


def test_obsolete_topology_rollbacks_fail_before_systemctl():
    for relative in (
        "scripts/multiplex-rollback.sh",
        "scripts/rollback-to-per-bot-services.sh",
    ):
        text = (ROOT / relative).read_text(encoding="utf-8")
        assert "exit 2" in text
        assert "systemctl" not in text
