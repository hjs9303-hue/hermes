import json
from pathlib import Path

from mechanical_textbook_quality import validate_contract


PROJECT = Path(__file__).resolve().parents[2] / "nas_learnings/study/부산교통공사_운전직/textbooks/헤르메스_기계일반_완전기초_기본서"
CONTRACT = PROJECT / "chapter_contracts/03-02.json"


def test_reference_chapter_passes_contract():
    result = validate_contract(CONTRACT)
    assert result["passed"], result["findings"]
    assert result["release_state"] == "content_pdf_verified_human_effect_unverified"


def _mutated_contract(tmp_path, mutate):
    data = json.loads(CONTRACT.read_text(encoding="utf-8"))
    data["project_root"] = str(PROJECT)
    mutate(data)
    target = tmp_path / "chapter_contracts/contract.json"
    target.parent.mkdir(parents=True)
    target.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return target


def test_missing_pedagogy_is_blocked(tmp_path):
    path = _mutated_contract(tmp_path, lambda d: d.update(pedagogy_modes=[]))
    result = validate_contract(path)
    assert not result["passed"]
    assert any(f["code"] == "pedagogy_missing" for f in result["findings"])


def test_calculation_only_cannot_claim_full_verification(tmp_path):
    def mutate(data):
        data["verification"]["educational_completeness"] = {"state": "passed", "evidence": ["계산 통과"]}

    result = validate_contract(_mutated_contract(tmp_path, mutate))
    assert not result["passed"]
    assert any(f["code"] == "verification_state" for f in result["findings"])


def test_ocr_cannot_be_final_evidence(tmp_path):
    def mutate(data):
        data["source_evidence"][0]["asset_kind"] = "ocr_text"

    result = validate_contract(_mutated_contract(tmp_path, mutate))
    assert not result["passed"]
    assert any(f["code"] == "ocr_as_final_evidence" for f in result["findings"])


def test_holdout_used_in_writing_is_blocked(tmp_path):
    data = json.loads(CONTRACT.read_text(encoding="utf-8"))
    data["project_root"] = str(PROJECT)
    holdout = json.loads((PROJECT / data["artifacts"]["holdout"]).read_text(encoding="utf-8"))
    holdout["used_in_writing"] = True
    holdout_path = tmp_path / "holdout.json"
    holdout_path.write_text(json.dumps(holdout, ensure_ascii=False), encoding="utf-8")
    data["artifacts"]["holdout"] = str(holdout_path)
    contract_path = tmp_path / "chapter_contracts/contract.json"
    contract_path.parent.mkdir(parents=True)
    contract_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    result = validate_contract(contract_path)
    assert not result["passed"]
    assert any(f["code"] == "holdout_contaminated" for f in result["findings"])


def _contract_with_student(tmp_path, text):
    data = json.loads(CONTRACT.read_text(encoding="utf-8"))
    data["project_root"] = str(PROJECT)
    student = tmp_path / "student.md"
    student.write_text(text, encoding="utf-8")
    data["artifacts"]["student_markdown"] = str(student)
    contract = tmp_path / "chapter_contracts/student-contract.json"
    contract.parent.mkdir(parents=True)
    contract.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return contract


def test_final_problem_heading_cannot_reveal_method(tmp_path):
    text = "# 17. 시험 수준 전이 점검\n\n## 문제 1 · 이중전단 핀의 최소 지름\n\n하중을 검토하라.\n\n# 18. 해설\n"
    result = validate_contract(_contract_with_student(tmp_path, text))
    assert not result["passed"]
    assert any(f["code"] == "answer_hint_heading" for f in result["findings"])


def test_internal_qa_cannot_enter_student_text(tmp_path):
    result = validate_contract(_contract_with_student(tmp_path, "# 학습 본문\n\nSHA-256: abc"))
    assert not result["passed"]
    assert any(f["code"] == "qa_leak" for f in result["findings"])


def test_repeated_long_explanation_is_blocked(tmp_path):
    repeated = "같은 현상을 설명하지만 뒤로 갈수록 새로운 판단이나 조건을 더하지 않고 같은 문장을 되풀이하는 것은 학습 흐름을 늘릴 뿐 문제 해결 능력을 높이지 못한다. " * 2
    text = f"# 본문\n\n{repeated}\n\n중간에는 다른 짧은 설명을 둔다.\n\n{repeated}"
    result = validate_contract(_contract_with_student(tmp_path, text))
    assert not result["passed"]
    assert any(f["code"] == "repeated_explanation" for f in result["findings"])


def _changed_reviewed_student(tmp_path, mutation):
    data = json.loads(CONTRACT.read_text(encoding="utf-8"))
    data["project_root"] = str(PROJECT)
    original = (PROJECT / data["artifacts"]["student_markdown"]).read_text(encoding="utf-8")
    mutated = mutation(original)
    assert mutated != original, "오류 주입이 실제 원고를 바꾸지 못함"
    changed = tmp_path / "changed-student.md"
    changed.write_text(mutated, encoding="utf-8")
    data["artifacts"]["student_markdown"] = str(changed)

    review = json.loads((PROJECT / data["artifacts"]["semantic_review"]).read_text(encoding="utf-8"))
    reviewed_student = next(
        item for item in review["reviewed_artifacts"] if item["path"].endswith(".md")
    )
    reviewed_student["path"] = str(changed)
    changed_review = tmp_path / "semantic-review.json"
    changed_review.write_text(json.dumps(review, ensure_ascii=False), encoding="utf-8")
    data["artifacts"]["semantic_review"] = str(changed_review)

    contract = tmp_path / "chapter_contracts/changed.json"
    contract.parent.mkdir(parents=True)
    contract.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return validate_contract(contract)


def test_injected_wrong_formula_invalidates_independent_review(tmp_path):
    result = _changed_reviewed_student(tmp_path, lambda text: text.replace("σ = P / A", "σ = P × A", 1))
    assert not result["passed"]
    assert any(f["code"] == "semantic_review_stale" for f in result["findings"])


def test_injected_answer_mismatch_invalidates_independent_review(tmp_path):
    result = _changed_reviewed_student(tmp_path, lambda text: text.replace("75 MPa", "57 MPa", 1))
    assert not result["passed"]
    assert any(f["code"] == "semantic_review_stale" for f in result["findings"])


def test_injected_wrong_causality_invalidates_independent_review(tmp_path):
    result = _changed_reviewed_student(tmp_path, lambda text: text.replace("면적이 힘을 나누어", "면적이 힘을 증폭시켜", 1))
    assert not result["passed"]
    assert any(f["code"] == "semantic_review_stale" for f in result["findings"])


def test_injected_unsupported_claim_invalidates_independent_review(tmp_path):
    result = _changed_reviewed_student(tmp_path, lambda text: text + "\n\n모든 강재는 예외 없이 같은 허용응력을 사용한다.\n")
    assert not result["passed"]
    assert any(f["code"] == "semantic_review_stale" for f in result["findings"])


def test_injected_wrong_diagram_direction_invalidates_independent_review(tmp_path):
    data = json.loads(CONTRACT.read_text(encoding="utf-8"))
    data["project_root"] = str(PROJECT)
    review = json.loads((PROJECT / data["artifacts"]["semantic_review"]).read_text(encoding="utf-8"))
    visual = next(item for item in review["reviewed_artifacts"] if item["path"].endswith(".svg"))
    source = PROJECT / visual["path"]
    changed = tmp_path / "reversed-direction.svg"
    changed.write_text(source.read_text(encoding="utf-8").replace("marker-end", "marker-start", 1), encoding="utf-8")
    visual["path"] = str(changed)
    changed_review = tmp_path / "semantic-review.json"
    changed_review.write_text(json.dumps(review, ensure_ascii=False), encoding="utf-8")
    data["artifacts"]["semantic_review"] = str(changed_review)
    contract = tmp_path / "chapter_contracts/diagram.json"
    contract.parent.mkdir(parents=True)
    contract.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    result = validate_contract(contract)
    assert not result["passed"]
    assert any(f["code"] == "semantic_review_stale" for f in result["findings"])


def test_unknown_semantic_check_is_blocked(tmp_path):
    data = json.loads(CONTRACT.read_text(encoding="utf-8"))
    data["project_root"] = str(PROJECT)
    review = json.loads((PROJECT / data["artifacts"]["semantic_review"]).read_text(encoding="utf-8"))
    review["checks"]["diagram_physics"]["state"] = "unknown"
    changed_review = tmp_path / "semantic-review.json"
    changed_review.write_text(json.dumps(review, ensure_ascii=False), encoding="utf-8")
    data["artifacts"]["semantic_review"] = str(changed_review)
    contract = tmp_path / "chapter_contracts/unknown.json"
    contract.parent.mkdir(parents=True)
    contract.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    result = validate_contract(contract)
    assert not result["passed"]
    assert any(f["code"] == "semantic_review_not_passed" for f in result["findings"])
