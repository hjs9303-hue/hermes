import json

import yaml

from libs.core.change_impact_analyzer import ChangeImpactAnalyzer


def test_null_script_does_not_abort_remaining_job_analysis(tmp_path):
    target = tmp_path / "worker.py"
    target.write_text("# test target\n", encoding="utf-8")

    jobs_path = tmp_path / "jobs.json"
    jobs_path.write_text(
        json.dumps(
            {
                "jobs": [
                    {"name": "metadata-only", "script": None},
                    {"name": "matching-job", "script": "/opt/hermes/worker.py"},
                ]
            }
        ),
        encoding="utf-8",
    )

    analyzer = ChangeImpactAnalyzer()
    analyzer.services_path = tmp_path / "missing-services.yaml"
    analyzer.jobs_path = jobs_path

    result = analyzer.analyze_file_impact(target)

    assert result["affected_jobs"] == ["matching-job"]
    assert result["risk_level"] == "L2"
    assert result["summary"] == "Detected impact on 0 services and 1 jobs."


def test_service_source_root_maps_shared_code_to_all_owned_profiles(tmp_path):
    hermes_root = tmp_path / ".hermes"
    target = hermes_root / "hermes-agent" / "gateway" / "slash_commands.py"
    target.parent.mkdir(parents=True)
    target.write_text("# shared gateway code\n", encoding="utf-8")

    services_path = tmp_path / "services.yaml"
    services_path.write_text(
        yaml.safe_dump(
            {
                "profiles": ["alpha", "beta"],
                "services": {
                    "shared-gateway": {
                        "unit_name": "gateway.service",
                        "profiles": ["alpha", "beta"],
                        "source_roots": ["hermes-agent/gateway"],
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    analyzer = ChangeImpactAnalyzer()
    analyzer.hermes_root = hermes_root
    analyzer.services_path = services_path
    analyzer.jobs_path = tmp_path / "missing-jobs.json"

    result = analyzer.analyze_file_impact(target)

    assert result["affected_services"] == ["shared-gateway"]
    assert result["affected_profiles"] == ["alpha", "beta"]
    assert result["risk_level"] == "L2"


def test_service_map_only_returns_canonical_services_section(tmp_path):
    services_path = tmp_path / "services.yaml"
    services_path.write_text(
        yaml.safe_dump({"profiles": ["alpha"], "services": {"gateway": {"type": "service"}}}),
        encoding="utf-8",
    )
    analyzer = ChangeImpactAnalyzer()
    analyzer.services_path = services_path

    assert analyzer.get_service_map() == {"gateway": {"type": "service"}}


def test_service_source_file_maps_exact_entrypoint_only(tmp_path):
    hermes_root = tmp_path / ".hermes"
    entrypoint = hermes_root / "services" / "worker.py"
    sibling = hermes_root / "services" / "other.py"
    similarly_named = hermes_root / "services" / "dailybrief_worker.py"
    entrypoint.parent.mkdir(parents=True)
    entrypoint.write_text("# worker\n", encoding="utf-8")
    sibling.write_text("# other\n", encoding="utf-8")
    similarly_named.write_text("# daily brief\n", encoding="utf-8")

    services_path = tmp_path / "services.yaml"
    services_path.write_text(
        yaml.safe_dump(
            {
                "services": {
                    "worker": {
                        "source_files": ["services/worker.py"],
                    },
                    "dailybrief": {
                        "source_files": ["services/dailybrief_worker.py"],
                    },
                }
            }
        ),
        encoding="utf-8",
    )

    analyzer = ChangeImpactAnalyzer()
    analyzer.hermes_root = hermes_root
    analyzer.services_path = services_path
    analyzer.jobs_path = tmp_path / "missing-jobs.json"

    assert analyzer.analyze_file_impact(entrypoint)["affected_services"] == ["worker"]
    assert analyzer.analyze_file_impact(sibling)["affected_services"] == []
    assert analyzer.analyze_file_impact(similarly_named)["affected_services"] == ["dailybrief"]
