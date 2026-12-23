"""Validate that a cited evidence card is meaningfully related to a Book claim.

Citation identity and semantic support are separate concerns.  The writer
contract prevents invented URLs; this module detects a real but unrelated URL.
It deliberately does not repair, reassign, or invent citations.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

from .evidence_snapshot import EvidenceSnapshot


_TOKEN_RE = re.compile(r"[0-9A-Za-z가-힣]{2,}")
_STOP = {
    "그리고", "그러나", "때문", "대한", "통해", "있는", "없는", "한다", "했다",
    "것이다", "저자는", "책에서", "사례", "주장", "설명", "내용", "이것", "그것",
}


@dataclass(frozen=True)
class ClaimEvidenceCheck:
    claim_index: int
    status: str
    score: int
    source_urls: tuple[str, ...]
    matched_terms: tuple[str, ...]


@dataclass(frozen=True)
class ClaimEvidenceValidation:
    passed: bool
    checks: tuple[ClaimEvidenceCheck, ...]
    errors: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "supported": sum(check.status == "supported" for check in self.checks),
            "weak": sum(check.status == "weak" for check in self.checks),
            "unsupported": sum(check.status == "unsupported" for check in self.checks),
            "checks": [
                {
                    "claim_index": check.claim_index,
                    "status": check.status,
                    "score": check.score,
                    "source_urls": list(check.source_urls),
                    "matched_terms": list(check.matched_terms),
                }
                for check in self.checks
            ],
            "errors": list(self.errors),
        }


def _tokens(text: object) -> set[str]:
    return {token.casefold() for token in _TOKEN_RE.findall(str(text or "")) if token.casefold() not in _STOP}


def _bigrams(text: object) -> set[str]:
    compact = re.sub(r"[^0-9A-Za-z가-힣]", "", str(text or "").casefold())
    return {compact[index:index + 2] for index in range(max(0, len(compact) - 1))}


def _support_score(query: str, excerpt: str) -> tuple[int, tuple[str, ...]]:
    query_tokens = _tokens(query)
    excerpt_tokens = _tokens(excerpt)
    matched = sorted(query_tokens & excerpt_tokens, key=lambda value: (-len(value), value))
    token_score = len(matched) / max(1, min(20, len(query_tokens)))
    query_pairs = _bigrams(query)
    excerpt_pairs = _bigrams(excerpt)
    pair_score = len(query_pairs & excerpt_pairs) / max(1, min(80, len(query_pairs)))
    return min(100, round((token_score * 0.65 + pair_score * 0.35) * 100)), tuple(matched[:8])


def validate_claim_evidence(claims: object, snapshot: EvidenceSnapshot) -> ClaimEvidenceValidation:
    """Check claim/evidence/reason text against the cards behind its URLs."""
    cards_by_url = {card.url: card for card in snapshot.cards}
    checks: list[ClaimEvidenceCheck] = []
    errors: list[str] = []
    rows = claims if isinstance(claims, list) else []
    for index, item in enumerate(rows, 1):
        if not isinstance(item, dict) or not str(item.get("claim") or "").strip():
            continue
        urls = tuple(str(url) for url in item.get("sources", []) if str(url) in cards_by_url)
        query = " ".join(str(item.get(key) or "") for key in ("claim", "reason", "evidence", "scope", "exception"))
        results = [_support_score(query, cards_by_url[url].excerpt) for url in urls]
        score, terms = max(results, default=(0, ()), key=lambda result: result[0])
        status = "supported" if score >= 18 else "weak" if score >= 8 else "unsupported"
        checks.append(ClaimEvidenceCheck(index, status, score, urls, terms))
        if status == "unsupported":
            errors.append(f"핵심 주장 {index}의 인용 근거가 주장 내용과 연결되지 않음")
    verified = sum(check.status in {"supported", "weak"} for check in checks)
    if verified < 1:
        errors.append("의미가 확인된 핵심 주장이 없음")
    return ClaimEvidenceValidation(not errors, tuple(checks), tuple(errors))
