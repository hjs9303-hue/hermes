from pathlib import Path
import json


ROOT = Path(__file__).resolve().parents[3]


def test_compounding_architecture_has_single_source_rules():
    document = (ROOT / "docs/investment/COMPOUNDING_ARCHITECTURE.md").read_text()
    assert "`news_feedback`만 사용" in document
    assert "현재가·실시간 가격은 과거 평가에 사용하지 않는다" in document
    assert "관계" in document and "인과" in document


def test_relationship_artifact_has_guardrails():
    artifact = ROOT / "runtime/state/investment_relationship_graph.json"
    data = json.loads(artifact.read_text())
    guards = data["guardrails"]
    assert guards["current_price_excluded_from_historical_learning"] is True
    assert guards["no_inferred_causality"] is True
