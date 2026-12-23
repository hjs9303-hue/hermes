#!/usr/bin/env python3
"""Mechanical textbook chapter contract and release gate.

This validator does not author or score a chapter.  It checks that the
existing mechanical-textbook workflow keeps evidence, pedagogy, holdout
problems, internal QA, and the student PDF as separate responsibilities.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any


PEDAGOGY_REQUIREMENTS = {
    "calculation_principle": (
        "physical_meaning",
        "conditions",
        "units",
        "independent_calculations",
        "condition_variations",
    ),
    "comparison_concept": (
        "comparison_basis",
        "causal_explanation",
        "selection_context",
        "distractor_differences",
    ),
    "structure_operation": (
        "component_diagram",
        "transmission_path",
        "operation_sequence",
        "failure_modes",
    ),
}

LEARNING_FIELDS = (
    "core_concepts",
    "prerequisites",
    "definitions_and_conditions",
    "visuals_and_examples",
    "exam_problem_types",
    "transfer_decisions",
    "misconceptions",
)

STUDENT_QA_MARKERS = (
    "이 단원의 현재 판정",
    "사람 대상 학습효과 미검증",
    "회귀검사:",
    "SHA-256",
    "PARTIAL —",
    "내부 품질",
)

FINAL_PROBLEM_HEADING = re.compile(r"^##[ \t]+(?:전이)?문제[ \t]+\d+[ \t]*(.*)$", re.MULTILINE)
FORMULA_HINT = re.compile(
    r"(?:단위 체계|중공봉|이중전단|단일전단|최소 지름|펀칭전단|"
    r"순단면|지압응력|베르누이|엔트로피|카르노|레이놀즈|공식)"
)


@dataclass
class Finding:
    level: str
    code: str
    message: str


def _nonempty(value: Any) -> bool:
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, dict)):
        return bool(value)
    return value is not None


def _resolve(root: Path, raw: str) -> Path:
    path = Path(raw).expanduser()
    return path if path.is_absolute() else root / path


def _paragraphs(text: str) -> list[str]:
    blocks = re.split(r"\n\s*\n", text)
    result = []
    for block in blocks:
        cleaned = re.sub(r"<[^>]+>", " ", block)
        cleaned = re.sub(r"[#*_`|]", " ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if len(cleaned) >= 100 and not cleaned.startswith("http"):
            result.append(cleaned)
    return result


def _duplicate_findings(text: str) -> list[Finding]:
    paras = _paragraphs(text)
    findings: list[Finding] = []
    for i, left in enumerate(paras):
        for j in range(i + 1, len(paras)):
            right = paras[j]
            length_ratio = min(len(left), len(right)) / max(len(left), len(right))
            if length_ratio < 0.8:
                continue
            ratio = SequenceMatcher(None, left, right).ratio()
            if ratio >= 0.92:
                findings.append(
                    Finding(
                        "error",
                        "repeated_explanation",
                        f"비슷한 긴 설명이 반복됨: 문단 {i + 1}·{j + 1} (유사도 {ratio:.2f})",
                    )
                )
    return findings


def _final_problem_block(text: str) -> str:
    start = re.search(r"^#\s+\d+\.\s+.*(?:전이|실전).*점검.*$", text, re.MULTILINE)
    if not start:
        return ""
    rest = text[start.end():]
    end = re.search(r"^#\s+\d+\.", rest, re.MULTILINE)
    return rest[:end.start()] if end else rest


def _validate_pdf(path: Path) -> list[Finding]:
    findings: list[Finding] = []
    try:
        import pymupdf

        doc = pymupdf.open(path)
        if len(doc) < 1:
            findings.append(Finding("error", "empty_pdf", "PDF 페이지가 없음"))
            return findings
        blanks = [i + 1 for i, page in enumerate(doc) if len(page.get_text("text").strip()) < 20]
        if blanks:
            findings.append(Finding("error", "blank_pdf_page", f"빈 PDF 페이지: {blanks}"))
    except Exception as exc:
        findings.append(Finding("error", "unreadable_pdf", f"PDF를 열 수 없음: {exc}"))
    return findings


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_semantic_review(root: Path, chapter_id: str, path: Path) -> list[Finding]:
    """Require independent meaning review and bind it to the reviewed bytes.

    This deliberately does not pretend to understand engineering semantics.
    A reviewer records the meaning checks, and hashes make that review stale as
    soon as the student text or a reviewed diagram changes.
    """
    findings: list[Finding] = []
    if not path.is_file():
        return [Finding("error", "semantic_review_missing", f"독립 의미 검토 파일이 없음: {path}")]
    try:
        review = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [Finding("error", "semantic_review_unreadable", f"독립 의미 검토를 읽을 수 없음: {exc}")]

    if review.get("chapter_id") != chapter_id:
        findings.append(Finding("error", "semantic_review_chapter", "독립 의미 검토의 chapter_id가 다름"))
    if review.get("reviewer_role") != "independent_engineering_review":
        findings.append(Finding("error", "semantic_review_independence", "독립 공학 검토 역할이 확인되지 않음"))

    required = (
        "formulas_and_conditions",
        "answer_consistency",
        "diagram_physics",
        "comparison_causality",
        "unsupported_claims",
    )
    checks = review.get("checks", {})
    for key in required:
        item = checks.get(key, {})
        state = item.get("state")
        if state != "passed":
            findings.append(Finding("error", "semantic_review_not_passed", f"{key} 의미 검토 상태: {state or 'missing'}"))
        if not _nonempty(item.get("evidence")):
            findings.append(Finding("error", "semantic_review_evidence", f"{key} 의미 검토 근거가 비어 있음"))

    reviewed = review.get("reviewed_artifacts", [])
    if not reviewed:
        findings.append(Finding("error", "semantic_review_artifacts", "독립 검토한 산출물 목록이 없음"))
    for artifact in reviewed:
        artifact_path = _resolve(root, artifact.get("path", ""))
        expected = artifact.get("sha256", "")
        if not artifact_path.is_file():
            findings.append(Finding("error", "semantic_review_artifact_missing", f"검토 산출물이 없음: {artifact_path}"))
            continue
        actual = _sha256(artifact_path)
        if not expected or actual != expected:
            findings.append(Finding("error", "semantic_review_stale", f"독립 검토 뒤 변경된 산출물: {artifact_path}"))
    return findings


def validate_contract(contract_path: Path) -> dict[str, Any]:
    data = json.loads(contract_path.read_text(encoding="utf-8"))
    root = Path(data.get("project_root", contract_path.parent.parent)).expanduser().resolve()
    findings: list[Finding] = []

    if data.get("schema_version") != 1:
        findings.append(Finding("error", "schema_version", "schema_version은 1이어야 함"))

    outline = _resolve(root, data.get("canonical_outline", ""))
    if not outline.is_file():
        findings.append(Finding("error", "canonical_outline", "목차 정본이 존재하지 않음"))

    modes = data.get("pedagogy_modes", [])
    if not modes:
        findings.append(Finding("error", "pedagogy_missing", "장별 교수법이 선택되지 않음"))
    for mode in modes:
        if mode not in PEDAGOGY_REQUIREMENTS:
            findings.append(Finding("error", "unknown_pedagogy", f"알 수 없는 교수법: {mode}"))
            continue
        section = data.get("mode_contract", {}).get(mode, {})
        for field in PEDAGOGY_REQUIREMENTS[mode]:
            if not _nonempty(section.get(field)):
                findings.append(
                    Finding("error", "pedagogy_contract", f"{mode}.{field}가 비어 있음")
                )

    learning = data.get("learning_design", {})
    for field in LEARNING_FIELDS:
        if not _nonempty(learning.get(field)):
            findings.append(Finding("error", "learning_contract", f"learning_design.{field}가 비어 있음"))

    sources = data.get("source_evidence", [])
    if not sources:
        findings.append(Finding("error", "source_evidence", "원본 근거가 없음"))
    for source in sources:
        for field in ("source_id", "asset", "page", "purpose"):
            if not _nonempty(source.get(field)):
                findings.append(Finding("error", "source_traceability", f"근거의 {field}가 비어 있음"))
        if source.get("asset_kind") == "ocr_text":
            findings.append(Finding("error", "ocr_as_final_evidence", "OCR 텍스트를 최종 근거로 사용함"))
        asset = _resolve(root, source.get("asset", ""))
        if not asset.is_file():
            findings.append(Finding("error", "missing_source_asset", f"원본 근거 파일이 없음: {asset}"))

    artifacts = data.get("artifacts", {})
    student_path = _resolve(root, artifacts.get("student_markdown", ""))
    qa_path = _resolve(root, artifacts.get("qa_report", ""))
    pdf_path = _resolve(root, artifacts.get("student_pdf", ""))
    holdout_path = _resolve(root, artifacts.get("holdout", ""))
    semantic_review_path = _resolve(root, artifacts.get("semantic_review", ""))

    for label, path in (
        ("student_markdown", student_path),
        ("qa_report", qa_path),
        ("student_pdf", pdf_path),
        ("holdout", holdout_path),
        ("semantic_review", semantic_review_path),
    ):
        if not path.is_file():
            findings.append(Finding("error", "missing_artifact", f"{label} 파일이 없음: {path}"))

    if student_path == qa_path:
        findings.append(Finding("error", "qa_not_separated", "학습 원고와 내부 검증 보고서가 같은 파일임"))
    if student_path == holdout_path:
        findings.append(Finding("error", "holdout_not_separated", "학습 원고와 독립 문제가 같은 파일임"))

    if student_path.is_file():
        student_text = student_path.read_text(encoding="utf-8")
        for marker in STUDENT_QA_MARKERS:
            if marker in student_text:
                findings.append(Finding("error", "qa_leak", f"학습 원고에 내부 검증 문구가 있음: {marker}"))
        for suffix in FINAL_PROBLEM_HEADING.findall(_final_problem_block(student_text)):
            suffix = suffix.strip(" ·:-")
            if suffix and FORMULA_HINT.search(suffix):
                findings.append(Finding("error", "answer_hint_heading", f"실전 문제 제목이 풀이를 암시함: {suffix}"))
        findings.extend(_duplicate_findings(student_text))

    if holdout_path.is_file():
        holdout = json.loads(holdout_path.read_text(encoding="utf-8"))
        if holdout.get("used_in_writing") is not False:
            findings.append(Finding("error", "holdout_contaminated", "독립 문제가 집필에 사용되지 않았다는 표시가 없음"))
        if holdout.get("chapter_id") != data.get("chapter_id"):
            findings.append(Finding("error", "holdout_chapter", "독립 문제의 chapter_id가 다름"))
        if len(holdout.get("items", [])) < 2:
            findings.append(Finding("error", "holdout_size", "독립 문제는 최소 2개여야 함"))
        for item in holdout.get("items", []):
            if FORMULA_HINT.search(item.get("title", "")):
                findings.append(Finding("error", "holdout_hint", f"독립 문제 제목이 풀이를 암시함: {item.get('id')}"))

    findings.extend(_validate_semantic_review(root, data.get("chapter_id"), semantic_review_path))

    verification = data.get("verification", {})
    required_states = {
        "fact_accuracy": {"passed"},
        "educational_completeness": {"proxy_passed", "human_reviewed"},
        "artifact_integrity": {"passed"},
        "human_learning_effect": {"unverified", "measured"},
    }
    for key, allowed in required_states.items():
        state = verification.get(key, {}).get("state")
        if state not in allowed:
            findings.append(Finding("error", "verification_state", f"{key}.state 값이 부적절함: {state}"))
        if not _nonempty(verification.get(key, {}).get("evidence")):
            findings.append(Finding("error", "verification_evidence", f"{key}의 근거가 비어 있음"))

    if pdf_path.is_file():
        findings.extend(_validate_pdf(pdf_path))

    errors = [f for f in findings if f.level == "error"]
    return {
        "chapter_id": data.get("chapter_id"),
        "passed": not errors,
        "release_state": (
            "content_pdf_verified_human_effect_unverified"
            if not errors and verification.get("human_learning_effect", {}).get("state") == "unverified"
            else "human_effect_measured" if not errors else "blocked"
        ),
        "findings": [f.__dict__ for f in findings],
    }


def render_student_pdf(contract_path: Path) -> Path:
    data = json.loads(contract_path.read_text(encoding="utf-8"))
    root = Path(data.get("project_root", contract_path.parent.parent)).expanduser().resolve()
    artifacts = data.get("artifacts", {})
    source = _resolve(root, artifacts.get("student_markdown", ""))
    output = _resolve(root, artifacts.get("student_pdf", ""))
    converter = Path(__file__).with_name("textbook_pdf.py")
    if not source.is_file():
        raise FileNotFoundError(source)
    subprocess.run(
        [sys.executable, str(converter), str(source), "--output", str(output)],
        check=True,
     timeout=60)
    return output


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("contract", type=Path)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--render", action="store_true", help="기존 정본 변환기로 PDF를 만든 뒤 계약을 검사")
    args = parser.parse_args()
    contract = args.contract.resolve()
    rendered = render_student_pdf(contract) if args.render else None
    result = validate_contract(contract)
    if rendered:
        result["rendered_pdf"] = str(rendered)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"{result['chapter_id']}: {result['release_state']}")
        for finding in result["findings"]:
            print(f"[{finding['level']}] {finding['code']}: {finding['message']}")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
