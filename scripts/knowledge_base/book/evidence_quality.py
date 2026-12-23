"""Deterministic content-depth assessment for Book evidence."""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Iterable, Protocol
from urllib.parse import urlparse


class EvidenceSource(Protocol):
    url: str
    role: str
    excerpt: str
    confidence: str


@dataclass(frozen=True)
class EvidenceQuality:
    ready: bool
    tier: str
    depth_score: int
    content_count: int
    independent_domains: int
    substantive_chars: int
    sentence_count: int
    structural_signals: int
    reason: str

    def as_dict(self) -> dict:
        return {
            "ready": self.ready, "tier": self.tier, "depth_score": self.depth_score,
            "content_count": self.content_count, "independent_domains": self.independent_domains,
            "substantive_chars": self.substantive_chars, "sentence_count": self.sentence_count,
            "structural_signals": self.structural_signals, "reason": self.reason,
        }


def assess_content_depth(sources: Iterable[EvidenceSource]) -> EvidenceQuality:
    rows = list(sources)
    bodies = [re.sub(r"\s+", " ", str(row.excerpt or "")).strip() for row in rows]
    total = sum(len(body) for body in bodies)
    sentences = sum(len([part for part in re.split(r"(?<=[.!?。！？])\s+|\n+", body) if len(part.strip()) >= 30]) for body in bodies)
    markers = ("원인", "결과", "사례", "예외", "한계", "주장", "근거", "반론", "적용", "장", "해설 흐름")
    signals = sum(1 for marker in markers if any(marker in body for body in bodies))
    domains = {urlparse(str(row.url)).netloc.casefold().removeprefix("www.") for row in rows if urlparse(str(row.url)).netloc}
    original_chars = sum(len(body) for row, body in zip(rows, bodies) if row.confidence == "user_material")
    official_chars = sum(len(body) for row, body in zip(rows, bodies)
                         if row.role == "official_excerpt" and re.search(r"책\s*속으로|본문\s*발췌", row.excerpt))
    score = min(100, min(45, total // 180) + min(30, sentences * 2) + min(15, signals * 3) + min(10, len(domains) * 5))
    # One rich source can support a clearly bounded C-tier report. Multiple
    # thin introductions cannot support a deep report merely by URL count.
    ready = bool(rows) and total >= 1600 and sentences >= 6 and score >= 45
    if original_chars >= 5000 and score >= 70:
        tier = "A"
    elif official_chars >= 1600 and score >= 60:
        tier = "B"
    elif ready:
        tier = "C"
    else:
        tier = "D"
    reason = "content_depth_sufficient" if ready else "content_depth_insufficient"
    return EvidenceQuality(ready, tier, score, len(rows), len(domains), total, sentences, signals, reason)
