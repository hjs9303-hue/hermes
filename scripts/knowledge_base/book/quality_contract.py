"""Book report quality contract.

The contract separates learning quality from section presence.  A report is
only allowed to use the depth of structure supported by its evidence tier.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class TierPolicy:
    minimum_claims: int
    minimum_summary_chars: int
    chapters: bool
    concepts: bool
    cases: bool
    relations: bool
    practice: bool


POLICIES = {
    # Gold-equivalent reading reports: source text or reliable chapter-level
    # material is available.
    "A": TierPolicy(6, 1500, True, True, True, True, True),
    "B": TierPolicy(5, 1200, True, True, True, True, True),
    # Public explainers can support claims and applications, and structured
    # understanding when explicitly anchored to verified public explainers.
    "C": TierPolicy(1, 400, True, False, True, True, True),
    "D": TierPolicy(0, 0, False, False, False, False, False),
}


def policy_for(level: str) -> TierPolicy:
    return POLICIES.get(str(level or "").upper(), POLICIES["D"])


def validate_learning_contract(sections: dict[str, Any]) -> list[str]:
    """Validate semantic depth without rewarding empty template fields."""
    assessment = sections.get("material_assessment") or {}
    level = str(assessment.get("level") or "D").upper()
    policy = policy_for(level)
    errors: list[str] = []
    claims = [x for x in sections.get("claims", []) if isinstance(x, dict) and str(x.get("claim") or "").strip()]
    summary = str(sections.get("summary_detail") or "")
    if len(claims) < policy.minimum_claims:
        errors.append(f"{level}등급 핵심 주장 {policy.minimum_claims}개 미만")
    if len(summary) < policy.minimum_summary_chars:
        errors.append(f"{level}등급 핵심 흐름 설명 {policy.minimum_summary_chars}자 미만")
    for field, enabled, label in (
        ("chapters", policy.chapters, "논지 단계"),
        ("concept_dictionary", policy.concepts, "개념 사전"),
        ("cases", policy.cases, "사례"),
        ("claim_relations", policy.relations, "주장 관계"),
    ):
        rows = sections.get(field) if isinstance(sections.get(field), list) else []
        if enabled and not rows:
            errors.append(f"{level}등급 {label} 구조가 비어 있음")
        elif not enabled and level == "D" and rows:
            errors.append(f"{level}등급에서 확인되지 않은 {label}을 생성함")
    return errors
