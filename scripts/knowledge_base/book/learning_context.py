"""Normalize educational context without confusing it with book evidence."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .claim_evidence_validator import validate_claim_evidence
from .evidence_snapshot import EvidenceSnapshot


KINDS = {"book_evidence", "educational_explanation", "hypothetical_example"}
LABELS = {
    "book_evidence": "책 근거 해설",
    "educational_explanation": "교육용 풀이",
    "hypothetical_example": "AI 가상 예시",
}


@dataclass(frozen=True)
class LearningContextResult:
    cards: tuple[dict[str, Any], ...]
    errors: tuple[str, ...]

    @property
    def passed(self) -> bool:
        return len(self.cards) >= 2 and not self.errors


def normalize_learning_context(value: object, snapshot: EvidenceSnapshot) -> LearningContextResult:
    cards: list[dict[str, Any]] = []
    errors: list[str] = []
    for index, item in enumerate(value if isinstance(value, list) else [], 1):
        if not isinstance(item, dict):
            continue
        kind = str(item.get("kind") or "").strip()
        title = str(item.get("title") or "").strip()
        explanation = str(item.get("explanation") or "").strip()
        raw_ids = [str(card_id) for card_id in item.get("source_cards", []) if str(card_id).startswith("S")]
        if kind not in KINDS or not title or len(explanation) < 40:
            errors.append(f"교육 맥락 카드 {index}의 종류·제목·설명이 불완전함")
            continue
        source_urls: list[str] = []
        hypothetical = kind == "hypothetical_example"
        if kind == "book_evidence":
            source_urls = snapshot.urls_for(raw_ids)
            check = validate_claim_evidence(
                [{"claim": title, "reason": explanation, "evidence": explanation, "sources": source_urls}] * 3,
                snapshot,
            )
            if not source_urls or not check.passed:
                errors.append(f"책 근거 해설 {index}이 실제 근거 발췌와 연결되지 않음")
                continue
        elif raw_ids:
            errors.append(f"교육 맥락 카드 {index}이 AI 설명에 책 근거 ID를 혼합함")
            continue
        if bool(item.get("hypothetical")) != hypothetical:
            errors.append(f"교육 맥락 카드 {index}의 가상 예시 표시가 종류와 일치하지 않음")
            continue
        cards.append({
            "kind": kind,
            "label": LABELS[kind],
            "title": title,
            "explanation": explanation,
            "source_urls": source_urls,
            "hypothetical": hypothetical,
            "counts_as_book_evidence": kind == "book_evidence",
        })
    return LearningContextResult(tuple(cards), tuple(errors))
