from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]


def test_learning_report_exposes_separate_evaluation_sets():
    source = (ROOT / "scripts/investment/compound_learning_loop.py").read_text()
    assert '"evaluation_coverage"' in source
    assert '"signal_outcome"' in source
    assert '"news_feedback"' in source
    assert "서로 다른 평가 집합" in source
