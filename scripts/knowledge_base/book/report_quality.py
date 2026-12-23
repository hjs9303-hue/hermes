"""Reader-value quality gate independent from writer provider and JSON shape."""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

from scripts.knowledge_base.book.chapter_contract import validate_chapter_units


@dataclass(frozen=True)
class ReportQuality:
    passed: bool
    total: int
    dimensions: dict[str, int]
    errors: tuple[str, ...]
    mastery_score: int = 0
    mastery_dimensions: dict[str, int] | None = None


def assess_report_quality(sections: dict[str, Any], summary_detail: str) -> ReportQuality:
    claims = [x for x in sections.get("claims", []) if isinstance(x, dict) and str(x.get("claim") or "").strip()]
    cited = [x for x in claims if x.get("sources")]
    logic = [x for x in sections.get("logic_map", []) if isinstance(x, dict) and x.get("what")]
    cases = [x for x in sections.get("cases", []) if isinstance(x, dict) and len(str(x.get("what_happened") or "")) >= 25]
    background = [
        x for x in sections.get("learning_context", [])
        if isinstance(x, dict)
        and x.get("kind") in {"book_evidence", "educational_explanation", "hypothetical_example"}
        and len(str(x.get("explanation") or "").strip()) >= 40
    ]
    limits = [str(x) for x in sections.get("coverage_gaps", []) if str(x).strip()] + [str(x) for x in sections.get("caveats", []) if str(x).strip()]
    review = [x for x in sections.get("review_items", []) if isinstance(x, dict) and x.get("question") and x.get("answer")]
    if (sections.get("release_scope") == "overview"
            and sections.get("guide_kind") == "catalogue_starter"):
        errors = []
        if not cited:
            errors.append("판본 안내에 출처가 연결되지 않음")
        if not review:
            errors.append("입문 학습 질문이 없음")
        if not limits:
            errors.append("입문 가이드의 확인 한계가 없음")
        if len(summary_detail.strip()) < 120:
            errors.append("입문 가이드 설명이 너무 짧음")
        dimensions = {
            "grounding": 25 if cited else 0,
            "argument": 15 if len(summary_detail.strip()) >= 120 else 0,
            "examples": 0,
            "background": 10 if sections.get("learning_context") else 0,
            "limits": 10 if limits else 0,
            "learning": 15 if review else 0,
        }
        return ReportQuality(not errors, sum(dimensions.values()), dimensions, tuple(errors), 0, {})
    chapter_units = [x for x in sections.get("chapter_units", []) if isinstance(x, dict)]
    deep_units = [
        unit for unit in chapter_units
        if all(len(str(unit.get(field) or "").strip()) >= 30 for field in (
            "problem", "reasoning", "explanation", "limitations", "application", "review_question",
        ))
    ]
    chapter_cases = sum(
        len(unit.get("actual_cases") or []) for unit in chapter_units
        if isinstance(unit.get("actual_cases"), list)
    )
    deep_claims = [
        item for item in claims
        if len(str(item.get("reason") or "")) >= 30
        and len(str(item.get("evidence") or "")) >= 30
        and len(str(item.get("exception") or item.get("scope") or "")) >= 15
    ]
    dimensions = {
        "grounding": min(25, (len(cited) + len(deep_units)) * 8),
        "argument": min(25, len(logic) * 6 + len(deep_units) * 4 + (7 if len(summary_detail.strip()) >= 800 else 0)),
        "examples": min(15, (len(cases) + chapter_cases) * 3),
        "background": min(10, len(background) * 3),
        "limits": min(10, len(limits) * 3),
        "learning": min(15, (len(review) + len(deep_units)) * 3 + min(6, len(sections.get("takeaways", [])) * 2)),
    }
    errors = []
    if not cited and not deep_units:
        errors.append("근거가 연결된 주장 또는 장별 학습 단위가 없음")
    if dimensions["argument"] < 18:
        errors.append("핵심 논지의 연결 구조가 부족")
    if len(deep_claims) + len(deep_units) < 2:
        errors.append("주장 또는 장 단위의 심층 설명이 2개 미만")
    if any(re.search(r"핵심\s*주장\s*\d+.*무엇", str(item.get("question") or "")) for item in review):
        errors.append("핵심 주장 번호를 되묻는 단순 재생형 복습 문항이 포함됨")
    normalized_claims = [
        re.sub(r"[^0-9A-Za-z가-힣]", "", str(item.get("claim") or "").casefold())
        for item in claims
    ]
    # One claim cannot be a duplicate of itself.  The previous threshold used
    # max(2, ...), which therefore labelled every single-claim response as
    # duplicate while missing some larger exact-duplicate sets.
    if len(normalized_claims) >= 2 and len(set(normalized_claims)) < len(normalized_claims):
        errors.append("서로 다른 학습 단위로 보기 어려운 중복 주장이 많음")
    if len(summary_detail.strip()) < 400:
        errors.append("책 전체를 이해하기 위한 심층 설명이 400자 미만")
    release_scope = str(sections.get("release_scope") or "overview")
    coverage = sections.get("coverage_map") if isinstance(sections.get("coverage_map"), dict) else {}
    grounded_count = sum(
        row.get("status") in {"chapter_grounded", "chapter_synthesized"}
        for row in coverage.get("chapters", []) if isinstance(row, dict)
    )
    if release_scope in {"partial_textbook", "full_textbook"} and grounded_count == 0:
        errors.append("장 내용 직접근거가 확인된 장이 없어 교재 범위를 발행할 수 없음")
    if release_scope in {"partial_textbook", "full_textbook"} and len(summary_detail.strip()) < 800:
        errors.append("확인된 장을 연결하는 전체 통합 해설이 800자 미만")
    if release_scope in {"partial_textbook", "full_textbook"}:
        chapter_check = validate_chapter_units(
            sections.get("chapter_units"),
            coverage,
        )
        errors.extend(chapter_check.errors)
    if dimensions["limits"] < 3:
        errors.append("확인하지 못한 범위가 표시되지 않음")
    total = sum(dimensions.values())
    if total < 55:
        errors.append(f"독서 교재 품질 점수 부족({total}/100)")
    coverage_rows = [row for row in coverage.get("chapters", []) if isinstance(row, dict)]
    publication_exclusions = coverage.get("publication_exclusions") if isinstance(coverage.get("publication_exclusions"), dict) else {}
    excluded_indices = {
        int(index) for index, reason in publication_exclusions.items()
        if str(index).isdigit() and str(reason).strip()
    }
    ready_rows = [
        row for row in coverage_rows
        if row.get("status") in {"chapter_grounded", "chapter_synthesized"}
        and int(row.get("index")) not in excluded_indices
    ]
    coverage_ratio = len(chapter_units) / max(1, len(coverage_rows)) if coverage_rows else 0.0
    unique_problems = {
        re.sub(r"[^0-9A-Za-z가-힣]", "", str(unit.get("problem") or "").casefold())
        for unit in chapter_units if str(unit.get("problem") or "").strip()
    }
    connected_units = sum(bool(unit.get("connection") or unit.get("chapter_connection")) for unit in chapter_units)
    mastery_dimensions = {
        "coverage": min(30, round(coverage_ratio * 30)),
        "chapter_depth": min(25, round((len(deep_units) / max(1, len(chapter_units))) * 25)),
        "evidence": min(15, round((sum(bool(unit.get("source_cards")) for unit in chapter_units) / max(1, len(chapter_units))) * 15)),
        "examples": min(10, round((sum(bool(unit.get("actual_cases")) for unit in chapter_units) / max(1, len(chapter_units))) * 10)),
        "connections": min(10, round((connected_units / max(1, len(chapter_units))) * 10)),
        "review": min(10, round((sum(bool(unit.get("review_question")) for unit in chapter_units) / max(1, len(chapter_units))) * 10)),
    }
    mastery_score = sum(mastery_dimensions.values())
    if release_scope in {"partial_textbook", "full_textbook"}:
        if len(unique_problems) < max(1, len(chapter_units) * 3 // 4):
            errors.append("장별 고유 문제의식이 부족하거나 반복됨")
        if len(ready_rows) != len(chapter_units):
            errors.append("근거가 준비된 장과 실제 학습 단위 수가 일치하지 않음")
        if mastery_score < 60:
            errors.append(f"독자 학습 완성도 부족({mastery_score}/100)")
    return ReportQuality(not errors, total, dimensions, tuple(errors), mastery_score, mastery_dimensions)
