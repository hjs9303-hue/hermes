"""독서 리포트 검증 게이트 및 저장 유틸리티.

저장 전에 필수 필드를 검사하고, 폴더명을 정규화하며,
기존 리포트와의 중복을 감지한다.
"""
from __future__ import annotations

import json
import hashlib
import uuid
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional


LOCAL_BASE = Path("/home/fred9303/.hermes/nas_learnings/study/독서리포트")
NAS_BASE = Path("/mnt/nas_10tb/hermes/헤르메스 학습 자료/독서리포트")

GENRE_TEMPLATES = {
    "investment": (("투자 원칙과 분석 프레임", "investment_framework"), ("전제 · 리스크 · 실패 조건", "risk_conditions"), ("적용 전 체크리스트", "application_checklist")),
    "fiction": (("주요 인물과 관계", "characters_or_concepts"), ("서사 구조와 결말", "plot_and_ending"), ("상징 · 주제 · 해석", "themes")),
    "business": (("핵심 프레임워크", "frameworks"), ("주장과 근거", "claims_and_evidence"), ("현업 적용과 한계", "application_limits")),
    "humanities_history": (("시대와 맥락", "context"), ("핵심 논지", "arguments"), ("해석 쟁점", "interpretation_issues")),
    "science_technology": (("핵심 원리", "core_principles"), ("증거와 한계", "evidence_and_limits"), ("실생활 연결", "practical_connections")),
    "self_development": (("변화 프레임", "change_framework"), ("실천 설계", "practice_design"), ("오해와 한계", "limitations")),
    "general": (("인물 · 개념 지도", "characters_or_concepts"), ("핵심 주제와 주장", "themes"), ("읽지 않아도 가져갈 통찰", "insights")),
}


@dataclass
class BookMeta:
    """리포트 메타데이터."""
    title: str = ""
    author: str = ""
    publisher: str = ""
    year: str = ""
    pages: str = ""
    category: str = ""
    summary: str = ""
    summary_detail: str = ""
    takeaways: list[str] = field(default_factory=list)
    actions: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    report_sections: dict = field(default_factory=dict)
    evidence_level: str = "catalog_brief"
    evidence_note: str = ""
    source: str = ""
    saved_at: str = ""


@dataclass
class ValidationResult:
    """검증 결과."""
    passed: bool
    errors: list[str] = field(default_factory=list)


def validate_report(meta: BookMeta, report_text: str) -> ValidationResult:
    """리포트 저장 전 필수 조건을 검사한다.

    필수 조건:
      - title이 비어 있지 않음
      - author가 비어 있지 않음
      - 요약(summary)에 실질 내용 존재
      - 배울점(takeaways)이 1개 이상
      - 리포트 본문이 100자 이상
    """
    errors: list[str] = []

    if not meta.title.strip():
        errors.append("제목(title)이 비어 있음")
    if not meta.author.strip():
        errors.append("저자(author)가 비어 있음")
    if not meta.summary.strip():
        errors.append("한 줄 요약(summary)이 비어 있음")
    if len(meta.summary_detail.strip()) < 40:
        errors.append("핵심 흐름(summary_detail)이 너무 짧음")

    real_takeaways = [t for t in meta.takeaways if t.strip() and "정보 없음" not in t]
    if len(real_takeaways) < 1:
        errors.append("배울점(takeaways)이 1개 이상 필요")

    source_lines = [
        line for line in meta.source.splitlines()
        if "http://" in line or "https://" in line or "book-source://" in line
    ]
    evidence_quality = meta.report_sections.get("evidence_quality") if isinstance(meta.report_sections, dict) else {}
    is_starter_guide = bool(
        isinstance(meta.report_sections, dict)
        and meta.report_sections.get("release_scope") == "overview"
        and meta.report_sections.get("guide_kind") == "catalogue_starter"
    )
    if not source_lines:
        errors.append("검증 가능한 출처(source)가 없음")
    elif not bool((evidence_quality or {}).get("ready")) and not is_starter_guide:
        errors.append("출처 내용의 충실도가 집필 기준에 미달")

    body = report_text.strip()
    if len(body) < 100:
        errors.append(f"리포트 본문이 너무 짧음 ({len(body)}자, 최소 100자)")

    return ValidationResult(passed=len(errors) == 0, errors=errors)


def normalize_folder_name(author: str, title: str) -> str:
    """폴더명을 '<저자>_<책제목>' 형식으로 정규화한다.

    공백은 언더스코어로 변환하고, 파일시스템에 부적합한 특수문자를 제거한다.
    """
    author_clean = re.sub(r"[^\w가-힣a-zA-Z0-9]", "", author.strip().replace(" ", "_"))
    title_clean = re.sub(r"[^\w가-힣a-zA-Z0-9]", "", title.strip().replace(" ", "_"))
    if not author_clean:
        author_clean = "미상"
    return f"{author_clean}_{title_clean}"


def normalize_takeaways(takeaways: list[str]) -> list[str]:
    """takeaways에서 선행 번호를 제거한다.

    '1. 자아 탐색은...' → '자아 탐색은...'
    '1. 1. 자아 탐색은...' → '자아 탐색은...'
    """
    result = []
    for t in takeaways:
        cleaned = re.sub(r"^(\d+\.\s*)+", "", t.strip())
        if cleaned:
            result.append(cleaned)
    return result


def find_duplicate(author: str, title: str, base_dir: Path = LOCAL_BASE, book_id: str = "") -> Optional[Path]:
    """기존 독서리포트 폴더에서 같은 책(제목+저자)이 있는지 찾는다."""
    if not base_dir.exists():
        return None

    title_lower = title.strip().lower()
    author_lower = author.strip().lower()

    for folder in base_dir.iterdir():
        if not folder.is_dir():
            continue
        meta_file = folder / "메타.json"
        if not meta_file.exists():
            continue
        try:
            data = json.loads(meta_file.read_text(encoding="utf-8"))
            if (data.get("report_sections") or {}).get("publication"):
                continue  # immutable publications are never legacy overwrite targets
            existing_book_id = str(((data.get("report_sections") or {}).get("book_identity") or {}).get("book_id") or "")
            if book_id and existing_book_id == book_id:
                return folder
            existing_title = data.get("title", "").strip().lower()
            existing_author = data.get("author", "").strip().lower()
            if existing_title == title_lower:
                if not author_lower or not existing_author or existing_author == author_lower:
                    return folder
        except (OSError, json.JSONDecodeError):
            continue
    return None


def render_report_md(meta: BookMeta) -> str:
    """BookMeta에서 리포트 마크다운을 생성한다.

    번호는 마크다운 렌더링 시에만 부여하고, meta.takeaways에는 번호 없이 저장한다.
    """
    source_urls = list(dict.fromkeys(re.findall(r"https?://[^\s)]+", meta.source or "")))
    source_count = len(source_urls)
    report_sections = meta.report_sections or {}
    source_quality = report_sections.get("source_quality") if isinstance(report_sections.get("source_quality"), dict) else {}
    edition = str(report_sections.get("edition") or "").strip()
    bibliography = report_sections.get("bibliography") if isinstance(report_sections.get("bibliography"), dict) else {}
    material_level = str((report_sections.get("material_assessment") or {}).get("level") or "").strip()
    # A URL is an identity candidate, not proof that the selected edition is
    # fixed.  Require ISBN plus author/publisher evidence before showing a
    # confident edition card.  A model-generated coverage label is similarly
    # ignored unless the structured assessment exists.
    edition_confirmed = bool(
        edition and bibliography.get("isbn") and bibliography.get("author")
        and bibliography.get("publisher")
    )
    coverage = {
        "A": "A · 원문·제공 자료 확인",
        "B": "B · 구조 복원 가능",
        "C": "C · 핵심 주장만 확인",
        "D": "D · 자료 부족",
    }.get(material_level, "미판정 · 자료 수준 검증 필요")
    safe_title = meta.title.replace('"', '\\"')
    def visual_blocks(visuals: list[object], placement: str) -> list[str]:
        blocks: list[str] = []
        for visual in visuals:
            if not isinstance(visual, dict) or str(visual.get("placement") or "intro") != placement:
                continue
            image_path = str(visual.get("path") or "").strip()
            caption = str(visual.get("caption") or "").strip()
            if image_path:
                blocks.extend([
                    '<figure class="report-visual">',
                    f'<img src="{image_path}" alt="{caption or "학습 개념 일러스트"}">',
                    f'<figcaption>{caption}</figcaption>' if caption else "",
                    "</figure>",
                    "",
                ])
        return blocks

    bibliographic = " / ".join(part for part in (
        meta.author.strip(), meta.publisher.strip(), meta.year.strip(),
        f"{meta.pages.strip()}쪽" if meta.pages.strip() else "", meta.category.strip(),
    ) if part)
    sections = meta.report_sections or {}
    release_scope = str(sections.get("release_scope") or (sections.get("coverage_map") or {}).get("release_scope") or "overview")
    release_label = {
        "full_textbook": "전체 범위 심층 독서 교재",
        "partial_textbook": "확인된 범위의 부분 학습 교재",
        "overview": "공개 근거 기반 도서 개요",
    }.get(release_scope, "공개 근거 기반 도서 개요")
    cover = sections.get("cover") if isinstance(sections.get("cover"), dict) else {}
    cover_path = str(cover.get("path") or "").strip()
    cover_subtitle = str(cover.get("subtitle") or "돈 앞에서 흔들리지 않기 위해, 이 책의 생각을 내 언어로 풀어 보는 시간").strip()
    cover_lines = []
    if cover_path:
        cover_lines = [
            '<section class="cover-page">',
            f'<img src="{cover_path}" alt="{meta.title} 교재 표지">',
            '<div class="cover-copy">',
            '<p class="cover-kicker">CONVERSATIONAL LEARNING EDITION</p>',
            f'<h1>{meta.title}</h1>',
            f'<p class="cover-subtitle">{cover_subtitle}</p>',
            '</div>',
            '</section>',
            '',
        ]
    lines = [
        "---",
        f'title: "{safe_title}"',
        f'format: "{release_scope}"',
        f'evidence_level: "{meta.evidence_level}"',
        f'generated_at: "{meta.saved_at}"',
        "---",
        "",
        *cover_lines,
        f"# {meta.title}",
        "",
        f"> {release_label}",
        "",
        f"> {bibliographic}",
        f"> 저장일: {meta.saved_at}",
        "",
        "## 신뢰도 카드",
        f"- 발행 범위: {release_label}",
        f"- 내용 커버리지: {coverage}",
        f"- 판본 확인: {'확정' if edition_confirmed else '미확정 · ISBN·저자·출판사 교차확인 필요'}",
        f"- 확인 출처: {source_count}개",
        f"- 독립 도메인: {source_quality.get('independent_domains', '미확인')}개",
        f"- 수집 자료: 본문성 자료 {source_quality.get('content_count', '미확인')}개 · 수집 충실도 {source_quality.get('content_tier', '미판정')} (장별 근거 수준과 별개)",
        "",
        "## 근거 안내",
        "공개 도서 소개와 해설을 바탕으로 핵심을 이해하도록 만든 교재입니다. 긴 인용문이나 확인되지 않은 세부 장면은 넣지 않았습니다.",
        "",
        "## 리포트 근거 수준",
        meta.evidence_note or "공개 자료를 바탕으로 핵심 흐름을 재구성했습니다.",
        "",
        "## 먼저 1분만에 잡아보자",
        meta.summary,
        "",
    ]
    if release_scope != "overview":
        lines.extend(["## 핵심 흐름과 주장", meta.summary_detail, ""])
    coverage_map = sections.get("coverage_map") if isinstance(sections.get("coverage_map"), dict) else {}
    chapter_rows = coverage_map.get("chapters") if isinstance(coverage_map.get("chapters"), list) else []
    publication_exclusions = coverage_map.get("publication_exclusions") if isinstance(coverage_map.get("publication_exclusions"), dict) else {}
    completed_chapter_count = len([
        unit for unit in sections.get("chapter_units", [])
        if isinstance(unit, dict)
    ]) if isinstance(sections.get("chapter_units"), list) else 0
    if release_scope == "partial_textbook":
        lines.extend([
            "## 부분 교재 범위 안내",
            f"현재 교재 본문은 확인과 검증을 마친 {completed_chapter_count}개 장으로 구성됩니다. "
            f"보류된 장 {len(publication_exclusions)}개와 주제만 확인된 장은 완성 범위에 포함하지 않았습니다.",
        ])
        if publication_exclusions:
            lines.append("")
            for index, reason in publication_exclusions.items():
                lines.append(f"- {index}장 교재 본문 보류: {reason}")
        lines.append("")
    if chapter_rows:
        labels = {
            "chapter_grounded": "A/B · 원문 또는 공식 발췌 확인",
            "chapter_synthesized": "C · 독립 공개 자료 교차확인",
            "topic_supported": "주제 보조근거만 확인",
            "toc_only": "목차만 확인",
        }
        lines.extend(["## 전체 목차와 확인 상태", ""])
        for row in chapter_rows:
            if isinstance(row, dict):
                index = str(row.get('index', '-'))
                exclusion = str(publication_exclusions.get(index) or "").strip()
                suffix = f" · 교재 본문 보류: {exclusion}" if exclusion else ""
                lines.append(
                    f"{index}. {row.get('title', '제목 미확인')} — "
                    f"{labels.get(str(row.get('status') or ''), '미확인')}{suffix}"
                )
        lines.append("")
    chapter_units = sections.get("chapter_units") if isinstance(sections.get("chapter_units"), list) else []
    if chapter_units:
        lines.extend(["## 장별 심층 학습", ""])
        for unit in chapter_units:
            if not isinstance(unit, dict):
                continue
            lines.extend([
                f"### {unit.get('chapter_index', '-')}. {unit.get('title') or '장 제목'}", "",
                f"문제: {unit.get('problem', '')}", "",
                f"왜 그런가: {unit.get('reasoning', '')}", "",
            ])
            for case in unit.get("actual_cases", []) if isinstance(unit.get("actual_cases"), list) else []:
                if isinstance(case, dict) and case.get("case"):
                    lines.append(f"- 근거에서 확인한 사례: {case['case']}")
            lines.extend([
                "", f"쉽게 풀면: {unit.get('explanation', '')}", "",
                f"책 전체와의 연결: {unit.get('connection', '')}", "",
                f"적용 한계: {unit.get('limitations', '')}", "",
                f"내 삶에 적용: {unit.get('application', '')}", "",
            ])
            if unit.get("educational_example"):
                lines.extend([f"AI 교육용 가상 사례: {unit['educational_example']}", ""])
            lines.extend([f"확인 질문: {unit.get('review_question', '')}", ""])
    if release_scope == "overview":
        claims = sections.get("claims") if isinstance(sections.get("claims"), list) else []
        distinct_claims: list[dict] = []
        seen_claims: set[str] = set()
        for item in claims:
            if not isinstance(item, dict) or not str(item.get("claim") or "").strip():
                continue
            key = re.sub(r"[^0-9a-z가-힣]", "", str(item.get("claim") or "").casefold())
            if not key or key in seen_claims:
                continue
            seen_claims.add(key)
            distinct_claims.append(item)
            if len(distinct_claims) >= 3:
                break
        if distinct_claims:
            lines.extend(["## 공개 근거에서 확인된 핵심", ""])
            for index, item in enumerate(distinct_claims, 1):
                lines.extend([
                    f"### {index}. {item.get('claim')}",
                    str(item.get("reason") or item.get("evidence") or ""),
                ])
                boundary = str(item.get("limit") or item.get("exception") or item.get("scope") or "").strip()
                if boundary:
                    lines.append(f"- 확인 한계: {boundary}")
                lines.append("")
        learning_context = sections.get("learning_context") if isinstance(sections.get("learning_context"), list) else []
        educational = next((item for item in learning_context if isinstance(item, dict) and str(item.get("explanation") or "").strip()), None)
        if educational:
            lines.extend([
                "## 이해를 돕는 보충 설명",
                str(educational.get("explanation") or ""),
            ])
            if educational.get("hypothetical"):
                lines.append("- 위 예시는 이해를 돕기 위한 가상 상황이며 책의 실제 사례가 아닙니다.")
            lines.append("")
        gaps = sections.get("coverage_gaps") if isinstance(sections.get("coverage_gaps"), list) else []
        if gaps:
            lines.extend(["## 아직 확인하지 못한 범위", *[f"- {str(gap)}" for gap in gaps[:8] if str(gap).strip()], ""])
        genre = str(sections.get("genre") or "general")
        for heading, key in GENRE_TEMPLATES.get(genre, ()):
            values = sections.get(key) if isinstance(sections.get(key), list) else []
            if values:
                lines.extend([f"## {heading}", *[f"- {str(value)}" for value in values[:5] if str(value).strip()], ""])
        if genre == "investment":
            lines.extend(["## 투자 유의사항", "이 개요는 책의 관점과 논리를 정리한 자료이며, 종목 추천·매매 신호·수익 보장이 아닙니다.", ""])
        lines.extend([
            "## 다음에 무엇을 보내면 깊어질까",
            "현재는 도서 개요입니다. 본문 PDF·전자책에서 내보낸 텍스트·장별 발췌·독서 메모를 보내면 확인된 장만 심층 학습 단원으로 승격하고, 이미 확인한 자료는 다시 조사하지 않습니다.",
            "",
        ])
        return "\n".join(lines)
    if sections:
        genre = str(sections.get("genre") or "general")
        visuals = sections.get("visuals") or []
        lines.extend(visual_blocks(visuals, "intro"))
        # The 12 machine-readable learning roles remain in metadata for audit
        # and reuse. Rendering them before the reader-facing narrative repeated
        # the same claims, examples and review questions without adding depth.
        chapters = sections.get("chapters") or []
        learning_map = sections.get("learning_map") or []
        if not learning_map:
            learning_map = [
                {"step": str(item.get("title") or f"핵심 {index}"), "why_now": str(item.get("connects_to") or ""), "takeaway": str(item.get("understanding") or "").split(".", 1)[0]}
                for index, item in enumerate(chapters[:6], 1) if isinstance(item, dict)
            ]
        if learning_map:
            lines.extend(["## 이 책의 큰 지도", "지금부터는 이 순서만 기억하면 된다.", "", "| 순서 | 왜 이 얘기를 먼저 할까 | 여기서 챙길 한 줄 |", "| --- | --- | --- |"])
            for index, item in enumerate(learning_map[:6], 1):
                if isinstance(item, dict):
                    lines.append(f"| {index}. {item.get('step') or '핵심 단계'} | {item.get('why_now') or ''} | {item.get('takeaway') or ''} |")
            lines.append("")
        if chapters:
            lines.extend(["## 이제 이 책을 같이 걸어보자"])
            for index, item in enumerate(chapters, 1):
                if isinstance(item, dict):
                    chapter_title = re.sub(r"^\s*\d+\.\s*", "", str(item.get("title") or "핵심 단락"))
                    lines.extend([f"### {index}. {chapter_title}", str(item.get("understanding") or "")])
                    reading_points = []
                    if item.get("connects_to"):
                        reading_points.append(f"연결: {item['connects_to']}")
                    if item.get("common_misunderstanding"):
                        reading_points.append(f"오해 바로잡기: {item['common_misunderstanding']}")
                    if item.get("reader_question"):
                        reading_points.append(f"나에게 묻기: {item['reader_question']}")
                    # Every chapter used to repeat the same three callouts.
                    # Alternate the emphasis so the reader sees useful pauses,
                    # not a mechanical form.
                    if len(reading_points) > 2:
                        reading_points = (reading_points[::2] if index % 2 else reading_points[1::2])[:2]
                    if reading_points:
                        lines.extend(["", "**읽기 포인트**", "", *[f"- {point}" for point in reading_points], ""])
                    lines.append("")
        learning_context = sections.get("learning_context") or []
        if learning_context:
            lines.extend(["## 책의 내용과 보충 설명을 구분해서 읽자"])
            for item in learning_context:
                if not isinstance(item, dict):
                    continue
                lines.extend([
                    f"### {item.get('label') or '보충 설명'} · {item.get('title') or ''}",
                    str(item.get("explanation") or ""),
                ])
                if item.get("hypothetical"):
                    lines.append("- 이 예시는 이해를 돕기 위해 만든 가상 상황이며 책의 실제 사례가 아닙니다.")
                elif item.get("source_urls"):
                    lines.append("- 연결 근거: " + ", ".join(str(url) for url in item.get("source_urls") or []))
                lines.append("")
        claims = sections.get("claims") or []
        everyday_examples = sections.get("everyday_examples") or []
        if not everyday_examples and material_level != "C":
            everyday_examples = [
                {
                    "situation": str(item.get("example") or item.get("claim") or "일상에서 판단이 흔들릴 때"),
                    "common_reaction": str(item.get("claim") or "결과만 보고 빠르게 결론을 내린다."),
                    "book_lens": str(item.get("reason") or "결과 뒤에 있는 경험·운·위험을 함께 본다."),
                    "next_move": str(item.get("application") or "내 상황에서 감당할 수 있는 범위를 먼저 확인한다."),
                }
                for item in claims[:5] if isinstance(item, dict)
            ]
        if everyday_examples:
            lines.extend(visual_blocks(visuals, "before_claims"))
            lines.extend(["## 이런 상황이라면, 이 책은 이렇게 보라고 말한다"])
            for index, item in enumerate(everyday_examples[:5], 1):
                if isinstance(item, dict):
                    lines.extend([
                        f"### 장면 {index}. {item.get('situation') or '일상에서 판단이 흔들릴 때'}",
                        f"- 보통은: {item.get('common_reaction') or ''}",
                        f"- 이 책의 시선: {item.get('book_lens') or ''}",
                        f"- 그래서 해 볼 일: {item.get('next_move') or ''}",
                        "",
                    ])
        concepts = sections.get("concept_dictionary") or []
        if concepts:
            lines.extend(["## 막히는 말은 여기서 끝내자"])
            for item in concepts:
                if isinstance(item, dict) and item.get("term") and item.get("definition"):
                    lines.append(f"- {item['term']}: {item['definition']}")
            lines.append("")
            lines.extend(["### 세 개만 연결해서 기억하자", "| 개념 | 쉬운 말 | 연결해서 기억할 것 |", "| --- | --- | --- |"])
            for item in concepts[:3]:
                if isinstance(item, dict):
                    related = ", ".join(str(value) for value in item.get("related") or [])
                    lines.append(f"| {item.get('term') or ''} | {item.get('definition') or ''} | {related} |")
            lines.append("")
        for heading, key in GENRE_TEMPLATES.get(genre, GENRE_TEMPLATES["general"]):
            values = sections.get(key) or []
            if values:
                lines.extend([f"## {heading}"] + [f"- {value}" for value in values] + [""])
        if genre == "investment":
            lines.extend(["## 투자 유의사항", "이 리포트는 책의 관점과 논리를 정리한 자료이며, 종목 추천·매매 신호·수익 보장이 아닙니다.", ""])
        recommendation = str(sections.get("recommendation") or "").strip()
        if recommendation:
            lines.extend(["## 누구에게 유용한가", recommendation, ""])
        caveats = sections.get("caveats") or []
        if caveats:
            lines.extend(["## 읽기 전에 알아둘 점", "세부 수치·문장·장 제목은 실제 선택한 판본에서 다시 확인하면 더 정확합니다. 이 교재는 핵심 흐름을 먼저 잡기 위한 안내서입니다.", ""])
        questions = sections.get("discussion_questions") or []
        review_items = sections.get("review_items") or []
        if review_items or questions:
            lines.append("## 여기까지 읽었다면, 내 말로 풀어보자")
            for index, item in enumerate(review_items, 1):
                if isinstance(item, dict):
                    lines.append(f"### 질문 {index}. {item.get('question') or ''}")
                    if item.get("answer"):
                        lines.append(f"정답: {item['answer']}")
                    if item.get("explanation"):
                        lines.append(f"해설: {item['explanation']}")
                    lines.append("")
            if questions:
                lines.extend(["### 더 생각해 볼 질문"] + [f"{i}. {value}" for i, value in enumerate(questions, 1)] + [""])
    lines += [
        "## 배울점",
    ]
    for i, t in enumerate(meta.takeaways, 1):
        lines.append(f"{i}. {t}")
    lines.append("")
    # Source URLs and evidence excerpts are retained in 메타.json and the
    # research cache.  Printing them here created a transcript appendix that
    # displaced learning content and made the final PDF pages meaningless.
    # The first-page trust card still exposes source count and evidence level.
    return "\n".join(lines)


def render_report_pdf(markdown_path: Path) -> Path:
    """Use the shared release-textbook renderer and validate the output."""
    from scripts.knowledge_base.textbook_pdf import render_pdf, validate_pdf

    output = markdown_path.with_name("독서리포트.pdf")
    render_pdf(markdown_path, output)
    validate_pdf(output)
    _validate_readable_pages(output)
    return output


def _validate_readable_pages(path: Path) -> None:
    """Reject accidental blank/trailing pages before a Telegram attachment is sent."""
    try:
        import fitz
    except ImportError:
        return
    document = fitz.open(path)
    try:
        blank = [str(index + 1) for index, page in enumerate(document) if not page.get_text("text").strip()]
        if blank:
            raise RuntimeError("내용 없는 PDF 페이지: " + ", ".join(blank))
        # Check for completely blank or near-empty trailing pages (e.g. only a page number or solitary punctuation)
        if document.page_count > 1:
            last_text = document[-1].get_text("text").strip()
            content_lines = [line.strip() for line in last_text.splitlines() if line.strip()]
            if content_lines and re.fullmatch(r"\d+", content_lines[-1]):
                content_lines.pop()
            readable_text = " ".join(content_lines)
            # A single orphan bullet may contain more than 15 characters but
            # still leave an almost empty final page. Require a real reading
            # unit after removing the printed page number.
            if len(readable_text) < 100:
                raise RuntimeError("마지막 PDF 페이지의 읽을 내용이 너무 적음")
    finally:
        document.close()


def validate_report_layout_preflight(report_md: str) -> list[str]:
    """Reject obvious trailing-page inputs before paying for PDF rendering.

    This is deliberately conservative: it catches an empty final heading or
    page-number-like tail, while the rendered-PDF validation remains the final
    authority for real pagination errors.
    """
    lines = [line.strip() for line in str(report_md or "").splitlines() if line.strip()]
    if not lines:
        return ["PDF 사전검사 실패: 렌더링할 본문이 없습니다"]
    last = lines[-1]
    if last.startswith("#"):
        return ["PDF 사전검사 실패: 마지막 섹션에 본문이 없습니다"]
    if re.fullmatch(r"[\d\s.·•-]+", last):
        return ["PDF 사전검사 실패: 마지막 읽을 내용이 너무 짧습니다"]
    return []


def render_meta_json(meta: BookMeta) -> str:
    """BookMeta를 JSON 문자열로 직렬화한다."""
    data = {
        "title": meta.title,
        "author": meta.author,
        "publisher": meta.publisher,
        "year": meta.year,
        "pages": meta.pages,
        "category": meta.category,
        "summary": meta.summary,
        "summary_detail": meta.summary_detail,
        "takeaways": meta.takeaways,  # 번호 없이 저장
        "actions": meta.actions,
        "tags": meta.tags,
        "report_sections": meta.report_sections,
        "evidence_level": meta.evidence_level,
        "evidence_note": meta.evidence_note,
        "source": meta.source,
        "saved_at": meta.saved_at,
    }
    return json.dumps(data, ensure_ascii=False, indent=2)


def save_report(meta: BookMeta, report_md: str | None = None, *, user_id: str | None = None) -> dict:
    """검증을 거쳐 리포트를 로컬 + NAS에 저장한다.

    Returns:
        {
            "success": bool,
            "errors": list[str],       # 검증 실패 시
            "local_path": str | None,
            "nas_path": str | None,
            "nas_synced": bool,
            "duplicate_found": Path | None,  # 기존 중복 폴더
        }
    """
    # takeaways 번호 정규화
    meta.takeaways = normalize_takeaways(meta.takeaways)

    # 저장 시각
    if not meta.saved_at:
        meta.saved_at = datetime.now().strftime("%Y-%m-%d %H:%M")

    # 폴더명 정규화와 이미지 준비.  교재 시각 자료는 PDF에 임베드되므로
    # 원본 파일도 리포트 폴더로 복사해 재렌더링이 가능하도록 보존한다.
    folder_name = normalize_folder_name(meta.author, meta.title)
    book_id = str(((meta.report_sections or {}).get("book_identity") or {}).get("book_id") or "")
    if user_id is not None:
        # Every publication is immutable through this save API. Never reuse a
        # title folder owned by another user/edition or a file being delivered.
        owner_key = hashlib.sha256(str(user_id).encode()).hexdigest()[:16]
        edition_key = hashlib.sha256((book_id or f"{meta.author}:{meta.title}:{meta.publisher}:{meta.year}").encode()).hexdigest()[:16]
        publication_id = uuid.uuid4().hex
        display_name = folder_name.encode("utf-8")[:140].decode("utf-8", errors="ignore")
        folder_name = f"{display_name}__{owner_key}_{edition_key}_{publication_id}"
        local_dir = LOCAL_BASE / folder_name
        duplicate = None
        local_dir.mkdir(parents=True, exist_ok=False)
        meta.report_sections = {**(meta.report_sections or {}), "publication": {
            "id": publication_id, "owner_key": owner_key, "edition_key": edition_key,
            "created_at": datetime.now().isoformat(timespec="microseconds"),
        }}
    else:
        # Compatibility for legacy/manual tooling; /book always supplies owner.
        duplicate = find_duplicate(meta.author, meta.title, LOCAL_BASE, book_id)
        local_dir = duplicate or (LOCAL_BASE / folder_name)
        folder_name = local_dir.name
        local_dir.mkdir(parents=True, exist_ok=True)
    sections = dict(meta.report_sections or {})
    cover = sections.get("cover") if isinstance(sections.get("cover"), dict) else None
    if cover:
        source = Path(str(cover.get("path") or ""))
        if source.is_file() and source.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
            visual_dir = local_dir / "이미지"
            visual_dir.mkdir(parents=True, exist_ok=True)
            target = visual_dir / f"00-{re.sub(r'[^0-9A-Za-z가-힣._-]', '_', source.name)}"
            if source.resolve() != target.resolve():
                shutil.copy2(source, target)
            cover = dict(cover)
            cover["path"] = str(target)
            sections["cover"] = cover
    prepared_visuals = []
    visual_dir = local_dir / "이미지"
    for index, visual in enumerate(sections.get("visuals") or [], 1):
        if not isinstance(visual, dict):
            continue
        source = Path(str(visual.get("path") or ""))
        if not source.is_file() or source.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
            continue
        visual_dir.mkdir(parents=True, exist_ok=True)
        target = visual_dir / f"{index:02d}-{re.sub(r'[^0-9A-Za-z가-힣._-]', '_', source.name)}"
        if source.resolve() != target.resolve():
            shutil.copy2(source, target)
        item = dict(visual)
        item["path"] = str(target)
        prepared_visuals.append(item)
    if prepared_visuals:
        sections["visuals"] = prepared_visuals
    meta.report_sections = sections

    # 리포트 렌더링
    if report_md is None:
        report_md = render_report_md(meta)

    # 검증 게이트
    result = validate_report(meta, report_md)
    if not result.passed:
        return {
            "success": False,
            "errors": result.errors,
            "local_path": None,
            "nas_path": None,
            "nas_synced": False,
            "duplicate_found": None,
        }

    layout_errors = validate_report_layout_preflight(report_md)
    if layout_errors:
        return {
            "success": False,
            "errors": layout_errors,
            "local_path": None,
            "nas_path": None,
            "nas_synced": False,
            "duplicate_found": None,
        }

    # 중복 감지
    # 같은 책을 다시 처리해도 이전 근거와 리포트를 덮어쓰지 않는다.
    # 최신본은 기존 경로에서 조회하고, 이전본은 버전 디렉터리에 보존한다.
    if duplicate and duplicate == local_dir and (local_dir / "메타.json").exists():
        version_stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        version_dir = local_dir / "버전" / version_stamp
        version_dir.mkdir(parents=True, exist_ok=True)
        for filename in ("리포트.md", "메타.json", "독서리포트.pdf"):
            old_file = local_dir / filename
            if old_file.is_file():
                shutil.copy2(old_file, version_dir / filename)

    # 로컬 저장
    (local_dir / "리포트.md").write_text(report_md, encoding="utf-8")
    (local_dir / "메타.json").write_text(render_meta_json(meta), encoding="utf-8")
    try:
        pdf_path = render_report_pdf(local_dir / "리포트.md")
    except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
        return {
            "success": False, "errors": [f"PDF 생성 또는 검증 실패: {exc}"],
            "local_path": str(local_dir), "pdf_path": None, "nas_path": None,
            "nas_synced": False, "duplicate_found": str(duplicate) if duplicate else None,
        }

    # NAS 동기화
    nas_synced = False
    nas_dir = NAS_BASE / folder_name
    try:
        if NAS_BASE.parent.exists():
            nas_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(local_dir / "리포트.md", nas_dir / "리포트.md")
            shutil.copy2(local_dir / "메타.json", nas_dir / "메타.json")
            shutil.copy2(pdf_path, nas_dir / "독서리포트.pdf")
            local_images = local_dir / "이미지"
            if local_images.is_dir():
                shutil.copytree(local_images, nas_dir / "이미지", dirs_exist_ok=True)
            # 동기화 검증
            nas_synced = all(
                (nas_dir / name).is_file() and hashlib.sha256((local_dir / name).read_bytes()).digest()
                == hashlib.sha256((nas_dir / name).read_bytes()).digest()
                for name in ("리포트.md", "메타.json", "독서리포트.pdf")
            )
    except OSError:
        nas_synced = False

    return {
        "success": True,
        "errors": [],
        "local_path": str(local_dir),
        "pdf_path": str(pdf_path),
        "nas_path": str(nas_dir) if nas_synced else None,
        "nas_synced": nas_synced,
        "duplicate_found": str(duplicate) if duplicate else None,
    }
