"""TOC-first coverage map and honest Book release-scope classification."""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Iterable, Protocol
from urllib.parse import urlparse


class SourceLike(Protocol):
    url: str
    role: str
    confidence: str
    excerpt: str


_STOP = {"그리고", "그러나", "대한", "위한", "이야기", "법칙", "chapter", "part", "vs"}


def _tokens(value: object) -> set[str]:
    result: set[str] = set()
    for raw in re.findall(r"[0-9A-Za-z가-힣]{2,}", str(value or "")):
        token = raw.casefold()
        if len(token) >= 3 and token[-1] in "의에은는이가을를와과":
            token = token[:-1]
        if token not in _STOP and not token.isdigit():
            result.add(token)
    return result


def _has_substantive_chapter_anchor(title: str, text: str) -> bool:
    """Distinguish a chapter heading/body occurrence from a TOC-only occurrence."""
    compact_title = re.sub(r"\s+", "", title.casefold())
    compact_text = re.sub(r"\s+", "", text.casefold())
    if not compact_title or compact_title not in compact_text or len(text) < 500:
        return False
    has_toc = bool(re.search(r"(?:목차|차례|CONTENTS)", text, re.IGNORECASE))
    # In a full text the title normally appears once in the TOC and again as
    # the chapter heading. A single occurrence inside material containing a
    # TOC proves structure only, not the chapter's argument.
    return not has_toc or compact_text.count(compact_title) >= 2


def extract_toc_items(sources: Iterable[SourceLike]) -> list[str]:
    """Extract visible TOC labels from official/user material without inventing chapters."""
    found: list[str] = []
    for source in sources:
        if source.confidence not in {"official_excerpt", "user_material"}:
            continue
        text = re.sub(r"\s+", " ", str(source.excerpt or "")).strip()
        marker = re.search(r"(?:목차|차례|CONTENTS)", text, re.IGNORECASE)
        if not marker:
            continue
        segment = text[marker.end():marker.end() + 7000]
        segment = re.split(r"(?:책\s*속으로|저자\s*소개|출판사\s*서평|관련\s*도서)", segment, maxsplit=1)[0]
        marker_pattern = re.compile(
            r"(?:(?:bonus\s+)?story\s+|제\s*)?([0-9]{1,2})\s*(?:장|부|편|[.)])\s*",
            re.IGNORECASE,
        )
        markers = list(marker_pattern.finditer(segment))
        for offset, match in enumerate(markers):
            end = markers[offset + 1].start() if offset + 1 < len(markers) else min(len(segment), match.end() + 120)
            raw_item = segment[match.end():end]
            raw_item = re.split(r"더 알고 싶은 이야기|감사의 글|참고자료|펼쳐보기|접어보기", raw_item, maxsplit=1)[0]
            # If the inline TOC ends and body text starts immediately, the
            # first already-seen heading marks that boundary.
            repeated_heading = min(
                (position for known in found for position in [raw_item.find(known)] if position > 0),
                default=-1,
            )
            if repeated_heading > 0:
                raw_item = raw_item[:repeated_heading]
            item = re.sub(r"\s+", " ", raw_item).strip(" -–—·:|/")
            # Retailer TOCs often append a short description after a dash.
            # The chapter heading, not its marketing description, is the key.
            item = re.split(r"\s+[-–—]\s+", item, maxsplit=1)[0].strip()
            if 3 <= len(item) <= 100 and item not in found:
                found.append(item)
        if len(found) >= 80:
            break
    return found


def official_chapter_body(title: str, text: str) -> str:
    """Accept an explicit book-text section, never a TOC or publisher review."""
    marker = re.search(r"책\s*속으로|본문\s*발췌", text)
    if not marker:
        return ""
    body = re.split(r"출판사\s*서평|저자\s*소개|관련\s*도서|회원\s*리뷰|목차|차례", text[marker.end():], maxsplit=1)[0]
    # Retailers often put the chapter attribution AFTER each quotation. A
    # forward window from that title would feed the next chapter to the writer.
    attributions = list(re.finditer(r"-+\s*pp?\.[^「]{0,40}「([^」]+)」\s*중에서", body))
    if attributions:
        selected = []
        start = 0
        normalize = lambda value: re.sub(r"\s+", "", re.sub(r"^(?:bonus\s+)?story\s+\d+[.)]\s*", "", value, flags=re.I)).casefold()
        for match in attributions:
            if normalize(match.group(1)) == normalize(title):
                selected.append(body[start:match.start()].strip())
            start = match.end()
        excerpt = "\n\n".join(selected)
        return excerpt if len(excerpt) >= 160 and len(re.findall(r"[.!?]", excerpt)) >= 2 else ""
    return body if _has_substantive_chapter_anchor(title, body) else ""


@dataclass(frozen=True)
class CoverageAssessment:
    release_scope: str
    toc_items: tuple[str, ...]
    chapters: tuple[dict[str, Any], ...]
    confirmed: int
    partial: int
    unconfirmed: int
    coverage_ratio: float

    @property
    def chapter_grounded(self) -> int:
        return self.confirmed

    @property
    def topic_supported(self) -> int:
        return self.partial

    @property
    def toc_only(self) -> int:
        return self.unconfirmed

    def as_dict(self) -> dict[str, Any]:
        ready = sum(row.get("status") in {"chapter_grounded", "chapter_synthesized"} for row in self.chapters)
        return {
            "release_scope": self.release_scope,
            "toc_confirmed": bool(self.toc_items),
            "toc_count": len(self.toc_items),
            "confirmed": self.confirmed,
            "partial": self.partial,
            "unconfirmed": self.unconfirmed,
            "chapter_grounded": self.chapter_grounded,
            "chapter_ready": ready,
            "topic_supported": self.topic_supported,
            "toc_only": self.toc_only,
            "coverage_ratio": self.coverage_ratio,
            "chapters": list(self.chapters),
            "gap_queries": [row["title"] for row in self.chapters if row["status"] not in {"chapter_grounded", "chapter_synthesized"}][:6],
        }


def assess_book_coverage(sources: Iterable[SourceLike]) -> CoverageAssessment:
    rows = list(sources)
    toc_items = extract_toc_items(rows)
    chapters: list[dict[str, Any]] = []
    for index, title in enumerate(toc_items, 1):
        terms = _tokens(title)
        best = 0.0
        support_urls: list[str] = []
        support_publishers: set[str] = set()
        direct_public_urls: list[str] = []
        grounded_urls: list[str] = []
        grounded_tiers: set[str] = set()
        chapter_text_confirmed = False
        for source in rows:
            if source.confidence not in {"video_transcript", "public_excerpt", "user_material", "official_excerpt"}:
                continue
            text = str(source.excerpt or "").casefold()
            exact = re.sub(r"\s+", "", title.casefold()) in re.sub(r"\s+", "", text)
            score = len(terms & _tokens(text)) / max(1, len(terms))
            best = max(best, score)
            if exact or score >= 0.75:
                url = str(getattr(source, "url", "") or "").strip()
                if url and url not in support_urls:
                    support_urls.append(url)
                    if source.confidence in {"public_excerpt", "video_transcript"}:
                        publisher_key = str(getattr(source, "publisher_key", "") or "").strip()
                        host = urlparse(url).netloc.casefold().removeprefix("www.")
                        if publisher_key:
                            support_publishers.add(publisher_key)
                        elif host == "youtube.com":
                            support_publishers.add(url)
                        else:
                            support_publishers.add(host or url)
                        method = str(getattr(source, "collection_method", "") or "")
                        explanation_markers = sum(
                            text.count(marker) for marker in (
                                "때문", "따라서", "그러나", "반면", "사례", "예를",
                                "결국", "이유", "의미", "설명",
                            )
                        )
                        if (
                            method.startswith("chapter_video_search:")
                            and len(text) >= 700
                            and explanation_markers >= 3
                            and url not in direct_public_urls
                        ):
                            direct_public_urls.append(url)
                # Only readable book content may establish
                # that a chapter's reasoning/cases were actually inspected.
                # User originals and explicit official text sections qualify.
                # A video, synopsis, or TOC can support a topic but cannot turn
                # a discovered heading into an understood chapter.
                if source.confidence == "user_material" and _has_substantive_chapter_anchor(title, text):
                    grounded_urls.append(url)
                    grounded_tiers.add("A")
                    chapter_text_confirmed = True
                elif source.confidence == "official_excerpt" and official_chapter_body(title, text):
                    grounded_urls.append(url)
                    grounded_tiers.add("B")
        if grounded_urls:
            status = "chapter_grounded"
            basis = "장 제목과 사용자 원문 또는 공식 본문 발췌가 직접 연결됨"
            source_tier = "A" if "A" in grounded_tiers else "B"
        elif len(support_publishers) >= 2:
            status = "chapter_synthesized"
            basis = "서로 독립적인 공개 해설 2개 이상에서 장의 핵심 주제를 교차 확인함"
            source_tier = "C"
        elif direct_public_urls:
            status = "chapter_synthesized"
            basis = "해당 장을 직접 검색한 공개 자막에서 문제·이유·사례 설명을 확인했으나 독립 교차출처는 제한됨"
            source_tier = "C"
        elif support_urls:
            status = "topic_supported"
            basis = "공개 해설에서 주제는 확인했으나 장 본문·논증은 미확인"
            source_tier = "D"
        else:
            status = "toc_only"
            basis = "목차 제목과 순서만 확인"
            source_tier = "D"
        chapters.append({
            "index": index,
            "title": title,
            "status": status,
            "match_score": round(best, 2),
            "evidence_urls": list(dict.fromkeys([*grounded_urls, *support_urls])),
            "basis": basis,
            "source_tier": source_tier,
            "corroboration_count": len(support_publishers),
            "direct_public_support": bool(direct_public_urls),
            "evidence_extent": "chapter_text" if chapter_text_confirmed else ("excerpt" if grounded_urls else "topic"),
        })
    confirmed = sum(row["status"] in {"chapter_grounded", "chapter_synthesized"} for row in chapters)
    partial = sum(row["status"] == "topic_supported" for row in chapters)
    unconfirmed = sum(row["status"] == "toc_only" for row in chapters)
    ratio = round(confirmed / len(chapters), 3) if chapters else 0.0
    if chapters and confirmed == len(chapters):
        scope = "full_textbook"
    elif chapters and confirmed >= 1:
        scope = "partial_textbook"
    else:
        scope = "overview"
    return CoverageAssessment(scope, tuple(toc_items), tuple(chapters), confirmed, partial, unconfirmed, ratio)


def reconcile_bibliography_gaps(gaps: object, bibliography: dict[str, Any]) -> list[str]:
    """Remove writer gaps contradicted by already verified catalogue metadata."""
    verified = {
        "year": bool(str(bibliography.get("year") or "").strip()),
        "isbn": bool(str(bibliography.get("isbn") or "").strip()),
        "author": bool(str(bibliography.get("author") or "").strip()),
        "publisher": bool(str(bibliography.get("publisher") or "").strip()),
    }
    markers = {
        "year": ("출간 연도", "출판 연도", "발행 연도", "연도"),
        "isbn": ("isbn",),
        "author": ("저자",),
        "publisher": ("출판사",),
    }
    result: list[str] = []
    for gap in gaps if isinstance(gaps, list) else []:
        text = str(gap or "").strip()
        lower = text.casefold()
        contradicted = any(verified[key] and any(marker in lower for marker in values) for key, values in markers.items())
        if text and not contradicted and text not in result:
            result.append(text)
    return result
