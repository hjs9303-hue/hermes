"""공통 근거 묶음 계약.

YouTube 교재와 독서 리포트가 같은 원천자료를 사용하도록 하는 경계 객체다.
출력 형식은 소유하지 않고 URL·역할·수집 방식·발췌만 정규화한다.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class EvidenceBundle:
    sources: tuple[object, ...]
    bundle_type: str = "public_evidence"

    @classmethod
    def from_sources(cls, sources: Iterable[object], bundle_type: str = "public_evidence") -> "EvidenceBundle":
        unique: dict[str, object] = {}
        for source in sources:
            url = str(getattr(source, "url", "") or "").strip()
            if url and url not in unique:
                unique[url] = source
        return cls(tuple(unique.values()), bundle_type)

    @property
    def urls(self) -> tuple[str, ...]:
        return tuple(str(getattr(item, "url", "")) for item in self.sources)

    @property
    def transcript_sources(self) -> tuple[object, ...]:
        return tuple(item for item in self.sources if str(getattr(item, "confidence", "")) == "video_transcript")

    def context(self, limit: int = 8) -> str:
        lines: list[str] = []
        for source in self.sources[:limit]:
            role = str(getattr(source, "role", "unknown"))
            confidence = str(getattr(source, "confidence", "unknown"))
            method = str(getattr(source, "collection_method", "unknown"))
            title = str(getattr(source, "title", ""))
            url = str(getattr(source, "url", ""))
            # Provenance stays in structured fields; internal tokens must not
            # enter model-facing prose where they can leak into the report.
            role_label = {
                "video_explainer": "영상 해설",
                "blog_explainer": "공개 해설",
                "official_excerpt": "공식 미리보기",
                "edition_fact": "서지 정보",
                "user_material": "사용자 제공 자료",
            }.get(role, "공개 자료")
            lines.append(f"- {role_label}: {title}: {url}")
            excerpt = str(getattr(source, "excerpt", "") or "").strip()
            if excerpt:
                lines.append(f"  발췌: {excerpt}")
        return "\n".join(lines)
