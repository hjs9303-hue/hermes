from pathlib import Path


ROOT = Path(__file__).parents[1]


def test_chart_delivery_claims_before_engine_execution():
    source = (ROOT / "scripts" / "chart_delivery.py").read_text(encoding="utf-8")
    assert "from scripts.execution_ledger import (" in source
    assert "claim_job, complete_delivery, create_job, delivery_receipt_id" in source
    assert "def _claim_chart_job(" in source
    assert "return claim_job(job[\"job_id\"])" in source
    assert 'job, claimed = _claim_chart_job(resolved_sym, "single", request_id)' in source
    assert 'job, claimed = _claim_chart_job(resolved_sym, "multi", request_id)' in source
    assert 'transition(job["job_id"], "RECEIVED")' not in source


def test_chart_delivery_reports_existing_execution_instead_of_overwriting_artifacts():
    source = (ROOT / "scripts" / "chart_delivery.py").read_text(encoding="utf-8")
    assert "async def _report_unclaimed_chart_job" in source
    assert 'state == "RUNNING"' in source
    assert 'state == "SUCCEEDED"' in source


def test_multi_chart_path_uses_canonical_artifact_and_delivery_states():
    source = (ROOT / "scripts" / "chart_delivery.py").read_text(encoding="utf-8")
    multi = source[source.index("async def _deliver_multi("):]
    assert 'artifact_check = validate_chart_artifacts(resolved_sym)' in multi
    assert 'failure_class="artifact_missing"' in multi
    assert 'def _artifact_failure_class(' in source
    assert 'return "artifact_invalid"' in source
    assert 'return "artifact_stale"' in source
    assert 'failure_class="delivery_partial"' in multi
    assert "complete_delivery(" in multi
    assert 'detail="multi_ticker_artifact_delivered"' in multi
    assert "receipt_ids=delivery_receipts" in multi
    assert "expected_count=len(chart_files) + 1" in multi
