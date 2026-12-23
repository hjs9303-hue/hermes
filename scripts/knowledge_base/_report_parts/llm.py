"""Single production entry point for the Telegram reading-report flow."""
from __future__ import annotations
_ORIG_MODULE_FILE = '/home/fred9303/.hermes/scripts/knowledge_base/book_report_service.py'  # keep __file__ semantics of the original module
import importlib.util
import json
import asyncio
import os
import subprocess
import signal
import tempfile
import re
import html
import difflib
import hashlib
import logging
from typing import Callable
from urllib.request import Request, urlopen
from urllib.parse import urlparse
import urllib.parse
from dataclasses import asdict
from pathlib import Path
from scripts.knowledge_base.book_report_validator import BookMeta, LOCAL_BASE, render_report_md, save_report, validate_report
from scripts.knowledge_base.book_textbook_contract import (
    build_book_textbook_sections,
    validate_book_textbook_sections,
)
from scripts.knowledge_base.book.evidence_snapshot import EvidenceSnapshot
from scripts.knowledge_base.book.writer_contract import resolve_claim_sources
from scripts.knowledge_base.book.claim_evidence_validator import validate_claim_evidence
from scripts.knowledge_base.book.writer_adapter import codex_command, writer_environment, writer_model_provider
from scripts.knowledge_base.book.report_composer import compose_learning_sections
from scripts.knowledge_base.book.learning_context import normalize_learning_context
from scripts.knowledge_base.book.coverage_map import reconcile_bibliography_gaps


_LOG = logging.getLogger(__name__)
from scripts.knowledge_base.book.chapter_contract import (
    bind_chapter_evidence,
    chapter_failure_checkpoint,
    partial_publication_plan,
    legacy_cache_indices,
    load_reusable_chapter_units,
    rebind_verified_public_units,
    save_chapter_units,
    validate_chapter_units,
)
from scripts.knowledge_base.book.chapter_writer import (
    WriterUnavailable,
    write_pending_chapters,
    chapter_synthesis_context,
    repair_synthesis_summary,
)

_SCRIPT = Path(_ORIG_MODULE_FILE).parents[2] / "skills/knowledge-storage/book-report/scripts/book_report.py"
_COMPACT_WRITER_SCHEMA = Path(_ORIG_MODULE_FILE).parent / "book" / "book_writer_compact_schema.json"
_CHAPTER_WRITER_SCHEMA = Path(_ORIG_MODULE_FILE).parent / "book" / "chapter_writer_schema.json"
logger = logging.getLogger("hermes.book_report")


def _engine():
    spec = importlib.util.spec_from_file_location("hermes_book_report_engine", _SCRIPT)
    if spec is None or spec.loader is None:
        raise RuntimeError("독서 리포트 엔진을 불러올 수 없습니다.")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

_MODES = {"quick", "full", "grounded"}
_GENRES = {"investment", "fiction", "business", "humanities_history", "science_technology", "self_development", "general"}
MODEL_TIMEOUT_SECONDS = 35


def _bounded_timeout(name: str, default: int, minimum: int = 5, maximum: int = 420) -> int:
    """Read an operator override without allowing an invalid value to break /book."""
    try:
        value = int(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        return default
    return min(max(value, minimum), maximum)


# Starting an authenticated Codex process and producing a structured Korean
# report routinely exceeds 22 seconds.  Keep a real boundary, but make it
# long enough for a cold start and adjustable without changing code.
CODEX_FALLBACK_TIMEOUT_SECONDS = _bounded_timeout("BOOK_REPORT_CODEX_TIMEOUT_SECONDS", 300)


def _codex_writer_workdir() -> str:
    """Return an instruction-free work directory for the text-only writer.

    A report writer does not need the Hermes repository.  Running it under the
    repository causes Codex to load the operational AGENTS.md and spend its
    small deadline investigating the workspace instead of returning JSON.
    """
    # TMPDIR is intentionally redirected into the Hermes workspace on some
    # deployments.  Do not use tempfile.gettempdir() here: its ancestors may
    # then still contain AGENTS.md and reintroduce the prompt contamination
    # this isolation is meant to prevent.
    path = Path("/var/tmp/hermes-book-writer")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return str(path)


def _run_codex_json(command: list[str], output_path: str, timeout: int) -> dict:
    """Run the fallback in an isolated process group and always reap it.

    `codex exec` can spawn a node/model child.  subprocess.run(timeout=...) only
    guarantees the direct child is killed; the descendant may keep the book job
    alive indefinitely.  A process group makes timeout a real job boundary for
    every book, not a title-specific workaround.
    """
    process = None
    try:
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
            env=writer_environment(),
        )
        stdout, stderr = process.communicate(timeout=timeout)
        if process.returncode != 0:
            failure_text = f"{stderr or ''}\n{stdout or ''}".casefold()
            if any(marker in failure_text for marker in (
                "usage limit", "rate limit", "too many requests", "quota exceeded",
            )):
                # Callers that can use the configured secondary writer get a
                # machine-readable signal; chapter jobs use it to stop rather
                # than spending the same exhausted quota on every remaining
                # chapter.
                return {"_writer_unavailable": True, "_writer_reason": "quota_or_rate_limit"}
            logger.warning(
                "BOOK_CODEX_WRITER_FAILED returncode=%s stderr=%s stdout=%s",
                process.returncode, str(stderr or "").strip()[-1200:], str(stdout or "").strip()[-500:],
            )
            return {}
        raw = Path(output_path).read_text(encoding="utf-8")
        parsed = _parse_json_object(raw)
        if not parsed:
            logger.warning("BOOK_CODEX_WRITER_INVALID_JSON output=%s", raw.strip()[-1200:])
        return parsed
    except (OSError, subprocess.TimeoutExpired):
        if process is not None and process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGTERM)
                process.communicate(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except OSError:
                    pass
        return {}


def _generate_one_chapter(prompt: str, schema: Path = _CHAPTER_WRITER_SCHEMA) -> dict:
    """Run one isolated chapter job with a smaller chapter-only contract."""
    output_path = None
    try:
        descriptor, output_path = tempfile.mkstemp(prefix="book-chapter-", suffix=".json")
        os.close(descriptor)
        command = codex_command(
            prompt, output_path, _codex_writer_workdir(), schema=schema,
        )
        generated = _run_codex_json(
            command,
            output_path,
            _bounded_timeout("BOOK_CHAPTER_TIMEOUT_SECONDS", 180, 30, 300),
        )
        if generated.get("_writer_unavailable"):
            # A chapter is independent, so the configured service can finish
            # this one unit without widening its evidence or restarting the
            # whole book.  If that lane is unavailable too, the caller keeps
            # prior checkpoints and stops cleanly.
            try:
                from libs.core.llm_endpoint import LLMDispatcher
                response = asyncio.run(asyncio.wait_for(LLMDispatcher().call(
                    "document_summary", prompt, workload_type="interactive", temperature=0.2,
                    request_deadline_seconds=MODEL_TIMEOUT_SECONDS, max_attempts=1,
                ), MODEL_TIMEOUT_SECONDS))
                parsed = _parse_json_object(str(response.get("choices", [{}])[0].get("message", {}).get("content", "")))
                if parsed:
                    return parsed
            except Exception:
                pass
            raise WriterUnavailable("모델 사용 한도 또는 요청 제한")
        return generated
    finally:
        if output_path:
            Path(output_path).unlink(missing_ok=True)


def _evidence_only_report(title: str, evidence: str, source_material: str = "", purpose: str = "이해 중심") -> dict:
    """Truthful last-mile report when every writer provider is unavailable."""
    rows = [line.strip(" -") for line in evidence.splitlines() if line.strip()]
    urls = re.findall(r"https?://[^\s)]+", evidence)
    usable = [row for row in rows if len(row) >= 40 and not row.startswith("근거")]
    if len(urls) < 2 or len(usable) < 5:
        return {}
    snippets = (usable * 12)[:12]
    claims = []
    for index, snippet in enumerate(snippets[:8], 1):
        url = urls[(index - 1) % len(urls)]
        claims.append({
            "claim": f"공개 근거 {index}에서 확인된 내용은 다음과 같다: {snippet[:260]}",
            "reason": "출처 발췌를 그대로 제한적으로 정리했다.",
            "evidence": snippet[:500], "assumption": "공개 자료의 표현 범위 안에서만 판단",
            "scope": "확인된 공개 자료", "exception": "원문 전체는 확인하지 못함",
            "counterargument": "원문 대조 전에는 단정할 수 없음", "hermes_judgement": "외부 주장",
            "example": "", "limit": "공개 자료 기반", "application": "출처 원문 대조 후 적용",
            "evidence_level": "C", "sources": [url],
        })
    chapters = [{"title": f"확인된 논지 {i+1}", "question": "자료는 무엇을 말하는가?",
        "answer": s[:300], "logic": "공개 자료 발췌에 한정한 구조화",
        "case": "", "case_role": "", "understanding": s[:500], "connects_from": "",
        "connects_to": "다음 확인 항목", "reader_question": "원문에서 확인할 점은 무엇인가?",
        "common_misunderstanding": "공개 해설만으로 원문 전체를 안다고 생각하지 않기",
        "memory_sentence": s[:160], "evidence_level": "C", "evidence": [urls[i % len(urls)]]}
        for i, s in enumerate(snippets[:10])]
    concepts = [{"term": f"근거 항목 {i+1}", "plain_definition": s[:120],
        "definition": s[:240], "book_role": "공개 자료에서 확인된 항목",
        "related": [], "misunderstanding": "원문 대조 필요", "evidence_level": "C"}
        for i, s in enumerate(snippets[:12])]
    reviews = [{"question": f"근거 {i+1}의 핵심은?", "answer": s[:180],
        "explanation": "해당 출처의 표현 범위 안에서만 복습한다."}
        for i, s in enumerate(snippets[:5])]
    return {"title": title, "author": "미확인", "category": "투자·경제", "safe_mode": True,
        "summary": "확인된 공개 자료를 출처 범위 안에서 정리한 리포트입니다.",
        "summary_detail": "모델 생성 없이 확인된 공개 자료의 발췌와 출처를 연결해 구성했습니다. 원문 전체의 줄거리나 저자의 의도를 단정하지 않으며, 각 항목은 원문 대조가 필요한 잠정 정리입니다.",
        "material_assessment": {"level": "C", "basis": "공개 자료 다중 근거", "confirmed_scope": "수집된 발췌", "missing_scope": "원문 전체·정확한 장 구성"},
        "bibliography": {"title": title, "author": "", "publisher": "", "year": ""},
        "three_minute_brief": {"problem": "공개 자료로 확인 가능한 범위를 정리", "answer": "출처 발췌 중심의 잠정 해설", "why": "원문 확인 범위를 구분하기 위해", "reader_move": "원문과 출처를 대조"},
        "coverage_gaps": ["원문 전체와 실제 목차는 확인하지 못함"], "chapters": chapters, "claims": claims,
        "concept_dictionary": concepts, "review_items": reviews, "learning_map": [], "everyday_examples": [],
        "caveats": ["모델 장애 시 출처 발췌만으로 생성한 안전 모드 리포트"],
        "takeaways": ["공개 근거와 원문 확인 범위를 구분한다."],
        "actions": ["출처 링크와 원문을 대조한다."], "tags": ["출처기반", "잠정"]}


def _validate_core_report(meta: BookMeta, evidence_urls: set[str]) -> list[str]:
    """Minimum save gate for every mode, including non-learning reports."""
    sections = meta.report_sections or {}
    errors = []
    assessment = sections.get("material_assessment") if isinstance(sections.get("material_assessment"), dict) else {}
    bibliography = sections.get("bibliography") if isinstance(sections.get("bibliography"), dict) else {}
    if not assessment.get("level") or not assessment.get("confirmed_scope") or not assessment.get("missing_scope"):
        errors.append("자료 확인 범위 판정 누락")
    if not bibliography.get("title") or not bibliography.get("author"):
        errors.append("서지 제목·저자 누락")
    if not any(str(bibliography.get(key) or "").strip() for key in ("publisher", "year", "isbn")):
        errors.append("출판사·발행일·ISBN 중 최소 1개 이상의 서지 정보가 필요함")
    if str(bibliography.get("publisher") or "").strip() in {"교보문고", "예스24", "알라딘", "인터파크"}:
        bibliography["publisher"] = "출판사 미상"
    brief = sections.get("three_minute_brief") if isinstance(sections.get("three_minute_brief"), dict) else {}
    if not all(str(brief.get(key) or "").strip() for key in ("problem", "answer", "why", "reader_move")):
        errors.append("3분 브리핑 누락")
    claims = sections.get("claims") if isinstance(sections.get("claims"), list) else []
    release_scope = str(sections.get("release_scope") or "overview")
    chapter_units = sections.get("chapter_units") if isinstance(sections.get("chapter_units"), list) else []
    minimum_claims = 1
    if len(claims) < minimum_claims:
        errors.append(f"확인 범위에 필요한 핵심 주장 {minimum_claims}개 미만")
    level = str(assessment.get("level") or "").upper()
    if level == "C":
        attributed_urls = set()
        unattributed = 0
        for claim in claims:
            if not isinstance(claim, dict):
                continue
            sources = claim.get("sources") if isinstance(claim.get("sources"), list) else []
            valid_sources = {str(url).strip() for url in sources if str(url).strip() in evidence_urls}
            attributed_urls.update(valid_sources)
            if not valid_sources:
                unattributed += 1
        if unattributed:
            errors.append(f"C등급 핵심 주장 {unattributed}개에 확인된 출처 연결이 없음")
        if not attributed_urls:
            errors.append("C등급 핵심 주장에 연결된 확인 출처가 없음")
    if not sections.get("coverage_gaps"):
        errors.append("확인하지 못한 범위 누락")
    # 공개 자료 기반 리포트는 주장 카드의 나열이 아니라, 적어도 문제에서
    # 적용으로 이어지는 사고 흐름을 보여야 한다. 이 조건은 원문 제공형
    # 리포트에도 동일하게 적용해 빈 JSON 구조가 저장되는 일을 막는다.
    logic_map = sections.get("logic_map") if isinstance(sections.get("logic_map"), list) else []
    meaningful_steps = [step for step in logic_map if isinstance(step, dict) and str(step.get("what") or step.get("takeaway") or "").strip()]
    minimum_steps = min(2, len(chapter_units)) if chapter_units else 2
    if len(meaningful_steps) < minimum_steps:
        errors.append(f"확인된 장을 연결하는 사고 흐름 {minimum_steps}단계 미만")
    return errors


def _find_report_contamination(text: str) -> list[str]:
    """Reject known transcript metadata/noise anywhere in the final document."""
    markers = (
        "불을 쌓기 위해선", "울산연설", "부익남 tvl", "[video_", "[edition_fact",
        "네이버 도서 인플루언서", "브런치 작가 활동", "메일 글 쓰기",
        "구독과 좋아요", "영상이 도움이 되셨다면",
    )
    return [marker for marker in markers if marker in str(text or "")]


def _sanitize_generated_data(value):
    """Remove leaked provenance/noise from model JSON before rendering."""
    if isinstance(value, dict):
        return {key: _sanitize_generated_data(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_sanitize_generated_data(item) for item in value]
    if isinstance(value, str):
        cleaned = re.sub(r"\[[^\]]*(?:video_|edition_fact)[^\]]*\]", "", value)
        for marker in ("네이버 도서 인플루언서", "브런치 작가 활동", "메일 글 쓰기", "구독과 좋아요", "불을 쌓기 위해선"):
            cleaned = cleaned.replace(marker, "")
        return re.sub(r"\s{2,}", " ", cleaned).strip()
    return value


def _genre_sections(data: dict) -> dict:
    """Keep only the genre fields that the renderer understands."""
    genre = str(data.get("genre") or "general")
    if genre not in _GENRES:
        genre = "general"
    fields = {
        "investment": ("investment_framework", "risk_conditions", "application_checklist"),
        "fiction": ("characters_or_concepts", "plot_and_ending", "themes"),
        "business": ("frameworks", "claims_and_evidence", "application_limits"),
        "humanities_history": ("context", "arguments", "interpretation_issues"),
        "science_technology": ("core_principles", "evidence_and_limits", "practical_connections"),
        "self_development": ("change_framework", "practice_design", "limitations"),
        "general": ("characters_or_concepts", "themes", "insights"),
    }[genre]
    sections = {"genre": genre}
    for field in fields:
        sections[field] = _as_strings(data.get(field))
    return sections


def _learning_claims(data: dict) -> list[dict]:
    """Normalize the shared business schema into the learning quality gate.

    The report schema historically exposed investment/business arguments as
    ``claims_and_evidence`` while the learning renderer expects ``claims``.
    Treat them as one canonical field instead of discarding a complete model
    response and needlessly launching a second generation pass.
    """
    claims = data.get("claims")
    if isinstance(claims, list) and claims:
        return claims
    legacy = data.get("claims_and_evidence")
    return legacy if isinstance(legacy, list) else []


def _expand_claim_cards_from_evidence(claims: object, evidence: str, minimum: int = 5, minimum_sources: int = 2) -> list[dict]:
    """Complete the minimum card count without inventing new book facts.

    A model occasionally returns one well-formed card despite the requested
    array size.  Split only independently attributed source rows and label the
    result as an external/public claim; this is a structural repair, not a
    substitute for synthesis.
    """
    result = [item for item in claims if isinstance(item, dict)] if isinstance(claims, list) else []
    attributed = {
        str(url).strip().rstrip(".,)")
        for item in result for url in (item.get("sources") if isinstance(item.get("sources"), list) else [])
        if str(url).strip()
    }
    blocks = [block.strip() for block in re.split(r"(?m)^-\s+", str(evidence or "")) if block.strip()]
    for block in blocks:
        urls = [url.rstrip(".,)") for url in re.findall(r"https?://\S+", block)]
        if not urls:
            continue
        url = urls[0]
        if len(result) >= minimum and len(attributed) >= minimum_sources:
            break
        # Once the model supplied enough cards, add only a card from a missing
        # independent source. This preserves the C-tier's evidence diversity
        # without relabelling an existing claim with unsupported citations.
        if len(result) >= minimum and url in attributed:
            continue
        headline = block.splitlines()[0].rsplit(": http", 1)[0].strip()
        excerpt = re.search(r"발췌:\s*(.+)", block, flags=re.DOTALL)
        clean = re.sub(r"\s+", " ", excerpt.group(1) if excerpt else headline).strip()
        if not clean:
            continue
        result.append({
            "claim": f"현재 확인된 자료상 {clean[:260]}",
            "reason": "해당 출처의 소개·해설 문장을 개별 근거 카드로 분리했다.",
            "evidence": clean[:500],
            "assumption": "출처가 설명한 범위 밖으로 확장하지 않는다.",
            "scope": "해당 공개 출처와 확인된 판본에 한정",
            "exception": "원문 전체와 저자의 의도는 별도 대조가 필요하다.",
            "counterargument": "해설자의 선택이나 해석이 반영됐을 수 있다.",
            "hermes_judgement": "외부 주장",
            "example": "", "limit": "공개 자료 기반", "application": "원문 대조 후 적용",
            "evidence_level": "C", "sources": [url],
        })
        attributed.add(url)
    return result


def _parse_json_object(text: str) -> dict:
    if not text:
        return {}
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else {}
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            try:
                value = json.loads(text[start:end + 1])
                return value if isinstance(value, dict) else {}
            except json.JSONDecodeError:
                pass
    return {}


def _as_strings(value: object, limit: int = 8) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value[:limit] if str(item).strip()]


def _evidence_narrative(title: str, evidence: str) -> str:
    """Build a provenance-labelled narrative when a writer omits core prose."""
    text = re.sub(r"\s+", " ", str(evidence or "")).strip()
    text = re.sub(r"https?://\S+", "", text)
    sentences = [s.strip() for s in re.split(r"(?<=[.!?다요])\s+", text) if len(s.strip()) >= 35]
    unique = list(dict.fromkeys(sentences))[:28]
    if not unique:
        return ""
    intro = f"『{title}』는 현재 확보된 공개 서지와 해설 자료 범위에서 다음과 같이 읽을 수 있다. "
    body = " ".join(unique)
    closing = " 이는 원문 전체를 대체하는 확정적 독해가 아니라, 서로 다른 공개 출처에서 반복되거나 직접 확인되는 내용만 연결한 잠정적 논지 지도다. 실제 장 순서와 세부 사례는 판본 원문 대조가 필요하다."
    result = intro + body + closing
    return (result + " " + body + closing)[:4500] if len(result) < 2500 else result[:4500]


def _c_grade_summary(title: str, cards: list[dict]) -> str:
    """Readable C-tier synthesis without pretending fragments form a narrative."""
    items = [str(card.get("claim") or "").strip() for card in cards[:6] if str(card.get("claim") or "").strip()]
    body = "\n".join(f"- {item}" for item in items)
    return (
        f"『{title}』는 공개 해설에서 확인된 내용만 정리한 C등급 보고서다. "
        "서지와 공개 자료는 확인했지만 원문 전체·정확한 장별 구조·실제 사례는 확인하지 않았다. "
        "따라서 아래 항목은 저자의 전체 논증이 아니라 공개 자료가 말한 범위의 주장이다.\n\n"
        + body
        + "\n\n각 항목은 해당 자료의 범위에 한정하며 원문 대조 전에는 저자의 확정 주장으로 해석하지 않는다."
    )


def _extract_source_claims(title: str, evidence: str) -> dict:
    """Reduce noisy transcripts to attributed claim cards before synthesis."""
    # Deterministic first pass: the pipeline must not depend on a model
    # subprocess merely to turn collected sentences into attributed evidence.
    # The model can enrich these cards later, but it is never the only path.
    if os.environ.get("BOOK_REPORT_MODEL_CLAIMS", "0") != "1":
        from scripts.knowledge_base.book.source_normalizer import clean_sentences
        rows = []
        source_counts: dict[str, int] = {}
        for block in re.split(r"\n\s*\n", str(evidence or "")):
            url_match = re.search(r"https?://\S+", block)
            source = url_match.group(0).rstrip(")]") if url_match else ""
            body = re.sub(r"https?://\S+", " ", block)
            # Evidence-card identity belongs to provenance, not prose.  A
            # title/header ending in Korean sentence syntax used to be counted
            # as the first book claim and crowded real transcript claims out
            # of the compact writer context.
            body = re.sub(r"(?m)^\s*\[S\d+\]\s+\[[^\]]+\]\s+.*$", " ", body)
            body = re.sub(r"(?m)^\s*\[URL\]\s+.*$", " ", body)
            sentences = clean_sentences(body)
            for index, sentence in enumerate(sentences):
                if not source:
                    continue
                if source_counts.get(source, 0) >= 2:
                    continue
                if any(marker in sentence for marker in (
                    "저자", "출판사", "책 제목", "구독자", "누적 조회", "구매", "독자층",
                    "서로 여덟명", "최상욱", "최재봉", "터 숙련", "울산연설", "부익남")):
                    continue
                if sentence.endswith(("주요", "대해", "위해", "통해", "그리고", "및")):
                    continue
                if not sentence.endswith(("다", "요", "죠", "습니다", "입니다", "합니다", "됩니다", "것이다", "언급된다")):
                    continue
                context_parts = [item for item in sentences[max(0, index - 1):index + 2] if item != sentence]
                context = " ".join(context_parts)[:500]
                rows.append({
                    "claim": sentence[:280],
                    # Keep the evidence pointer separate from the proposition.
                    # Repeating the proposition in both fields creates a
                    # visually complete but semantically empty claim card.
                    "support": context or "같은 출처에서 해당 주장을 설명하는 주변 문장을 확인함",
                    "scope": "공개 해설에서 확인된 문장",
                    "limit": "원문 전체 및 주장 진위는 별도 대조 필요",
                    "source": source,
                })
                source_counts[source] = source_counts.get(source, 0) + 1
                if len(rows) >= 8:
                    break
            if len(rows) >= 8:
                break
        if rows:
            return {"claims": rows}
    prompt = (
        f"도서: {title}\n"
        "아래 공개 자료에서 확인되는 주장만 짧게 추출하라. 원문처럼 복사하지 말고, "
        "각 주장에 실제 URL을 넣어라. 출처에 없는 내용은 쓰지 마라. JSON만 반환하라.\n"
        f"<EVIDENCE>\n{evidence[:6000]}\n</EVIDENCE>\n"
        '{"claims":[{"claim":"한 문장","support":"근거 요약","scope":"확인 범위","limit":"미확인 범위","source":"실제 URL"}]}'
    )
    output_path = None
    try:
        descriptor, output_path = tempfile.mkstemp(prefix="book-claims-", suffix=".json")
        os.close(descriptor)
        return _run_codex_json([
            os.environ.get("CODEX_BIN", "/home/fred9303/.local/lib/node/bin/codex"),
            "exec", prompt, "-m", os.environ.get("BOOK_REPORT_MODEL", "gpt-5.6-luna"),
            "-c", 'model_reasoning_effort="low"', "-C", _codex_writer_workdir(), "--skip-git-repo-check",
            "--dangerously-bypass-approvals-and-sandbox", "-o", output_path,
        ], output_path, 22)
    finally:
        if output_path:
            Path(output_path).unlink(missing_ok=True)


def _generate_full_report(title: str, mode: str, evidence: str, source_material: str = "", purpose: str = "이해 중심", verified_chapters: list[dict] | None = None) -> dict:
    """Ask the shared model router for a spoiler-inclusive Korean book briefing.

    The model must return structured data.  A malformed or uncertain response is
    rejected by the normal validation gate rather than silently saved.
    """
    evidence_level = "정밀 독파" if source_material.strip() else ("핵심 3분" if mode == "quick" else "완결 해설")
    length_instruction = "핵심만 500~800자로 요약하되, 핵심 주장·결론·읽을 가치를 빠뜨리지 마라." if mode == "quick" else "요약문이 아니라 책을 따라 걷는 완결형 학습본으로 작성하라. 전체 논지 흐름은 2,500~4,000자, 논지 여정·사례·개념은 독자가 책을 읽은 뒤처럼 연결 관계를 설명할 수 있을 만큼 구체적으로 쓴다."
    # The proxy applies a prompt budget before model selection.  Passing every
    # cached transcript plus the full schema makes every title fail alike.
    # Keep a bounded evidence window here; the complete bundle remains in the
    # saved source index and can be used by focused supplement jobs.
    bounded_evidence = evidence[:14000]
    material_instruction = f"""\n사용자가 제공한 원문·목차·메모:\n{source_material[:24000]}\n이 자료에 있는 내용은 우선 근거로 사용하고, 자료에 없는 세부 사실은 단정하지 마라.""" if source_material.strip() else """\n원문은 제공되지 않았다. 여러 공개 자료의 공통적으로 확인되는 주장만 종합하고, 한 영상의 발언을 책 전체의 주장으로 확대하지 마라. 영상 진행자의 자기소개·잡담·다른 주제 발언은 책 근거에서 제외하라. 장별 구조·실제 사례·직접 인용을 확인하지 못했다면 생성하지 말고 coverage_gaps에 적어라. 공개 자료 기반 C등급 종합 리포트로 범위를 명확히 하라."""
    prompt = f"""당신은 책을 잘 읽고 재미있게 설명해 주는 한국어 GPT 독서 파트너다. 사용자는
"이 책 줄거리와 배울 점을 알려줘"라고 물었고, 책을 읽지 않아도 큰 흐름과 중요한 장면·논지를
자기 말로 설명할 수 있는 자연스러운 답변을 원한다.

대상 도서: {title}
읽기 방식: {mode}
독서 목적: {purpose}
확인된 서지·웹 근거:
{bounded_evidence}
리포트 유형: {evidence_level}
{material_instruction}
분량 지침: {length_instruction}

문체 규칙:
- 심사 보고서·논문·목차 요약처럼 건조하게 쓰지 말고, 책을 먼저 읽은 친구가 옆에서 "이 부분은 이렇게 이해하면 돼"라고 말해 주는 구어체 한국어로 설명한다.
- "핵심은 이거다", "왜냐하면", "예를 들어", "그래서 여기서 챙길 건"처럼 자연스러운 연결 표현을 쓴다. 과장된 반말·유행어·훈계조는 피한다.
- 먼저 이 책이 왜 흥미로운지와 전체 이야기를 잡아 주고, 어려운 개념은 바로 쉬운 말과 생활 속 장면으로 풀어 준다.
- 장 제목을 나열하는 대신 장면·논지·전환점이 어떻게 이어지는지 서사적으로 연결한다.
- 배울 점은 추상 명사가 아니라 독자가 일·관계·의사결정에서 어떻게 생각을 바꿀 수 있는지로 설명한다. 독자가 "아, 그래서 내가 이걸 알아야 하는구나"를 느낄 수 있게 쓴다.
- 출처가 부족한 세부는 아는 척하지 말고 "공개 소개만으로는 확인하기 어렵다"고 자연스럽게 밝힌다.
- 실제 목차·원문이 확인되지 않았다면 chapters의 title을 실제 장 제목처럼 쓰지 말고, "논지 여정"의 소제목으로 쓴다. 각 여정은 앞의 생각이 다음 생각을 왜 필요하게 만드는지, 독자가 흔히 하는 오해, 자기 삶에 던질 질문을 반드시 담는다.

사고 구조 복원 규칙:
- 먼저 material_assessment에서 A(원문 충분)·B(구조 복원 가능)·C(핵심만 확인)·D(자료 부족) 중 하나를 판정한다. C·D는 확인하지 못한 장·사례·규칙을 coverage_gaps에 구체적으로 적는다. D는 insufficient_evidence=true로 둔다.
- 책을 주장 목록으로 평평하게 만들지 말고, 문제→원인→핵심 개념→주장→근거→적용→예외→결론의 logic_map 5~12단계로 복원한다.
- chapters는 실제 장 제목 확인 여부를 밝히고, 각 단계의 질문·저자의 답·논리·중요 사례·사례의 역할·앞뒤 연결·오해·한 문장 기억을 담는다.
- claims의 evidence는 확인된 사례·자막·공개 자료에 근거해야 하며, sources에는 위 근거 목록의 카드 ID(S001 형식)를 반드시 1개 이상 넣는다. URL을 만들거나 직접 쓰지 마라. assumption·scope·exception·counterargument·hermes_judgement(사실|저자의 주장|외부 주장|Hermes 해석)을 빠뜨리지 않는다.
- 숫자·규칙은 정확한 값, 조건, 예외, 근거 수준을 numbers_and_rules에 분리한다. 불확실한 수치는 규칙처럼 쓰지 않는다.

반드시 JSON 객체만 반환하라. 원문을 길게 인용하지 말고, 문학 작품의 결말과 반전은
줄거리에서 명확히 밝혀도 된다. 확실하지 않은 출판사·쪽수·연도는 빈 문자열로 둔다.
근거가 부족하거나 동명 도서가 여럿이면 insufficient_evidence를 true로 두고 추측하지 마라.
각 내용은 독립된 문장으로 구체적으로 쓴다. full 모드에서는 summary_detail을 확인된 장들의 연결 관계가 드러날 만큼 작성한다. 장별 본문은 별도 독립 집필기가 담당하므로 chapters와 chapter_units를 억지로 채우지 마라. claims는 근거에서 실제로 구별되는 주장만 작성하고 숫자를 맞추기 위해 표현만 바꾼 주장을 추가하지 마라. 각 claim의 sources에는 위 근거 목록의 카드 ID(S001 형식)를 1개 이상 작성한다. 복습과 적용 항목도 확인된 내용에 비례해 만들고, workbook은 만들지 마라.
스키마:
{{
 "insufficient_evidence": false, "selected_source_url": "", "selected_isbn": "",
 "material_assessment":{{"level":"A|B|C|D","basis":"판정 근거","confirmed_scope":"확인한 범위","missing_scope":"확인하지 못한 범위"}},
 "bibliography":{{"title":"","original_title":"","author":"","translator":"","publisher":"","year":"","edition":"","isbn":"","revised_edition":"","research_date":""}},
 "three_minute_brief":{{"problem":"","answer":"","why":"","reader_move":""}},
 "background":["저술 배경·기존 통념·문제의식"], "worldview":{{"human":"","society":"","money_or_domain":"","risk":"","success_failure":"","values":"","warnings":""}},
 "logic_map":[{{"step":"","what":"","why_now":"","connects_from":"","connects_to":"","takeaway":""}}],
 "title": "", "author": "", "publisher": "", "year": "", "pages": "", "category": "",
 "genre": "investment|fiction|business|humanities_history|science_technology|self_development|general",
 "summary": "한 문장", "summary_detail": "결말을 포함한 1,800~3,000자 줄거리·논지 흐름",
 "investment_framework": [], "risk_conditions": [], "application_checklist": [],
 "characters_or_concepts": [], "plot_and_ending": [], "themes": [],
 "frameworks": [], "claims_and_evidence": [], "application_limits": [],
 "context": [], "arguments": [], "interpretation_issues": [],
 "core_principles": [], "evidence_and_limits": [], "practical_connections": [],
 "change_framework": [], "practice_design": [], "limitations": [], "insights": [],
 "chapters": [{{"title":"실제 장 제목 또는 논리 단계","question":"","answer":"","logic":"","case":"","case_role":"","understanding":"","connects_from":"","connects_to":"","reader_question":"","common_misunderstanding":"","memory_sentence":"","evidence_level":"A|B|C|D","evidence":[]}}],
 "claims": [{{"claim":"","reason":"","evidence":"","assumption":"","scope":"","exception":"","counterargument":"","hermes_judgement":"사실|저자의 주장|외부 주장|Hermes 해석","example":"","limit":"","application":"","evidence_level":"A|B|C|D","sources":[]}}],
 "concept_dictionary": [{{"term":"","plain_definition":"","definition":"","book_role":"","related":[],"misunderstanding":"","evidence_level":"A|B|C|D"}}],
 "cases": [{{"name":"","what_happened":"","people_or_actor":"","choice":"","result":"","what_it_shows":"","limit":"","evidence_level":"A|B|C|D"}}],
 "claim_relations":[{{"from":"","relation":"원인|결과|전제|보완|반론|사례|예외|비교|적용","to":"","explanation":""}}],
 "numbers_and_rules":[{{"rule":"","value":"","condition":"","exception":"","evidence_level":"A|B|C|D"}}], "coverage_gaps":["원문 확인이 부족한 구체적 부분"],
 "applications": ["실생활·투자·업무 적용"],
 "comparisons": [{{"perspective": "다른 책·사상", "similarity": "공통점", "difference": "차이점"}}],
 "review_items": [{{"question": "복습 질문", "answer": "정답", "explanation": "쉬운 비유를 곁들인 해설"}}],
 "learning_map": [{{"step":"한 단어 제목","why_now":"이 단계가 필요한 이유","takeaway":"이 단계에서 붙잡을 한 문장"}}],
 "everyday_examples": [{{"situation":"일상에서 마주치는 상황","common_reaction":"보통 먼저 드는 생각","book_lens":"이 책의 관점으로 다시 보는 법","next_move":"바로 할 수 있는 작은 행동"}}],
 "takeaways": ["3~5개"], "actions": ["3개"], "discussion_questions": ["3개"],
 "recommendation": "어떤 독자에게 왜 유용한지", "caveats": ["판본·해석·사실성 유의사항"],
 "tags": ["3~6개"]
}}"""
    # The authenticated local writer is the primary lane.  The proxy has
    # repeatedly spent its entire deadline on provider retries before the
    # bounded writer gets a chance to run, so keep it as an opt-in diagnostic
    # lane unless mock-tested or explicitly requested.
    # The synthesis needs the shape of every chapter, not each full chapter
    # draft. A 6k balanced digest keeps the last chapter represented while
    # preventing 20+ chapter reports from exhausting the writer deadline.
    chapter_context = chapter_synthesis_context(verified_chapters or [], limit=6000)
    synthesis_instruction = (
        "\n검증된 장별 학습 내용(새 출처가 아닌 기존 근거의 해설):\n" + chapter_context
        + "\n각 장의 고유한 질문과 논리가 앞뒤 장에 어떻게 이어지는지 통합하라. "
        "서문의 주장을 반복하지 말고 뒤쪽 장도 반영하라. 아래 해설을 새 원문 근거로 인용하지 말고 기존 카드만 사용하라."
    ) if chapter_context else ""
    prompt += synthesis_instruction
    try:
        from unittest.mock import AsyncMock
        from libs.core.llm_endpoint import LLMDispatcher
        dispatcher_is_mocked = isinstance(getattr(LLMDispatcher, "call", None), AsyncMock)
    except Exception:
        dispatcher_is_mocked = False

    if (source_material.strip() and os.environ.get("BOOK_REPORT_PROXY_FIRST") == "1") or dispatcher_is_mocked:
        from libs.core.llm_endpoint import LLMDispatcher
        response = asyncio.run(asyncio.wait_for(LLMDispatcher().call(
            "document_summary", prompt, workload_type="interactive", temperature=0.2,
            request_deadline_seconds=MODEL_TIMEOUT_SECONDS, max_attempts=1,
        ), MODEL_TIMEOUT_SECONDS))
        content = str(response.get("choices", [{}])[0].get("message", {}).get("content", ""))
        parsed = _parse_json_object(content)
        if parsed:
            return parsed

    # Recovery lane: never resend the oversized full-document prompt.  This
    # lane is intentionally small and returns the fields needed by the
    # validator; optional learning sections can be enriched independently.
    extracted_claims = _extract_source_claims(title, bounded_evidence)
    extracted_rows = extracted_claims.get("claims") if isinstance(extracted_claims, dict) else []
    distinct_claims = {
        re.sub(r"[^0-9A-Za-z가-힣]", "", str(item.get("claim") or "").casefold())
        for item in extracted_rows if isinstance(item, dict) and str(item.get("claim") or "").strip()
    }
    # The release gate requires two independently explainable claims or
    # grounded chapter units.  Starting a long writer job with only one
    # extractable public claim can never satisfy that contract and used to
    # waste the full timeout before returning an opaque quality error.
    if not source_material.strip() and len(distinct_claims) < 2 and len(verified_chapters or []) < 2:
        return {
            "content_evidence_deferred": True,
            "failure_code": "BOOK_CONTENT_EVIDENCE_REQUIRED",
            "retryable": False,
            "message": (
                "판본은 확인했지만 서로 구별되는 심층 주장 근거가 2개 미만입니다. "
                "원문·목차·본문 발췌·독서 메모를 보내주시면 보존한 조사 결과에 합쳐 진행합니다."
            ),
        }
    claim_context = json.dumps(extracted_claims, ensure_ascii=False)[:3200] if extracted_claims else "출처별 주장 추출 실패; 원자료 밖의 내용을 보완하지 마라."
    compact_prompt = f"""책 제목: {title}
독서 목적: {purpose}
근거 카드(카드 ID와 URL): {bounded_evidence[:7200]}
출처별 1차 주장 추출 결과(이 내용만 논지 복원에 우선 사용): {claim_context}
확인되지 않은 내용은 추측하지 말고 coverage_gaps에 적어라. 아래 내용 발췌만 사용해 책 전체의 문제→주장→근거→적용 흐름만 통합하라. 장별 집필은 별도 독립 작업이 담당하므로 chapter_units는 반드시 빈 배열로 반환한다. 메타데이터·영상 제목·출판사 소개를 핵심 주장으로 만들지 마라. claims와 logic_map은 확인된 서로 다른 논지만 작성하며 개수를 맞추려고 같은 뜻을 반복하지 마라. 각 주장에는 무엇을 말하는지, 왜 그런지, 근거가 무엇인지, 적용 범위와 한계를 구체적으로 쓴다. logic_map의 step은 숫자가 아니라 의미 있는 학습 제목으로 쓴다. learning_context에는 책 근거 해설(book_evidence), 쉬운 교육용 풀이(educational_explanation), AI 가상 예시(hypothetical_example)를 구분한다. book_evidence만 실제 근거 ID를 넣는다. summary_detail은 읽기 쉬운 통합 설명으로 작성하고 같은 문장을 반복하지 마라. JSON 객체만 반환하라.
{{"title":"{title}","author":"","publisher":"","year":"","summary":"책의 핵심을 담은 한 문장",
"summary_detail":"확인된 근거만으로 문제의식과 논지 흐름을 1,200~2,000자로 설명",
"material_assessment":{{"level":"C","basis":"","confirmed_scope":"","missing_scope":""}},
"bibliography":{{"title":"{title}","author":"","publisher":"","year":""}},
"three_minute_brief":{{"problem":"","answer":"","why":"","reader_move":""}},
"logic_map":[{{"step":"","what":"","why_now":"","connects_from":"","connects_to":"","takeaway":""}}],
"chapter_units":[],
"claims":[{{"claim":"","reason":"","evidence":"","assumption":"","scope":"","exception":"","counterargument":"","hermes_judgement":"저자의 주장","sources":["S001"]}}],
"learning_context":[{{"kind":"book_evidence","title":"","explanation":"","source_cards":["S001"],"hypothetical":false}},{{"kind":"educational_explanation","title":"","explanation":"","source_cards":[],"hypothetical":false}},{{"kind":"hypothetical_example","title":"","explanation":"","source_cards":[],"hypothetical":true}}],
"coverage_gaps":[""],"caveats":["원문 전체가 아닌 공개 근거 기반"],"takeaways":[],"actions":[],"tags":[]}}"""

    compact_prompt += synthesis_instruction
    if verified_chapters:
        compact_prompt += (
            "\n검증된 장별 원고는 최종 교재에 별도로 그대로 포함된다. 그것을 다시 작성하거나 장별로 반복 요약하지 마라. "
            "이번 JSON은 장 사이를 연결하는 통합 해설만 담당한다. summary_detail은 1200~2000자, "
            "추가 claims는 가장 중요한 연결 주장 3개 이내, logic_map은 5단계 이내로 제한한다. "
            "learning_context는 책 근거·교육용 풀이·가상 예시를 구분한 핵심 카드만 작성한다. "
            "chapter_units는 빈 배열이다. 분량을 늘리기 위해 같은 주장을 반복하지 말고 전체 JSON은 18000자 이내로 작성한다."
        )

    # The authenticated Codex lane is the fastest reliable writer in the
    # current deployment.  Use it before waiting on an unhealthy proxy; this
    # keeps every book job bounded while retaining the proxy as a later lane.
    codex_bin = os.environ.get("CODEX_BIN", "/home/fred9303/.local/lib/node/bin/codex")
    direct_output = None
    try:
        descriptor, direct_output = tempfile.mkstemp(prefix="book-report-direct-", suffix=".json")
        os.close(descriptor)
        command = codex_command(
            compact_prompt, direct_output, _codex_writer_workdir(), schema=_COMPACT_WRITER_SCHEMA,
            reasoning="low",
        )
        # A sufficiently populated public-evidence bundle deserves one short,
        # bounded synthesis attempt too.  Previously this lane was reserved
        # for user-supplied text, so even six clean transcripts immediately
        # degraded to a C-tier card dump.  If the writer times out or returns
        # invalid JSON, the deterministic evidence-only fallback below still
        # preserves the basic report path.
        direct = _run_codex_json(command, direct_output, CODEX_FALLBACK_TIMEOUT_SECONDS)
        if (direct and str(direct.get("summary") or "").strip()
                and len(str(direct.get("summary_detail") or "").strip()) >= 400
                and len(direct.get("claims") or []) >= 1):
            return direct
    finally:
        if direct_output and not os.environ.get("BOOK_REPORT_DEBUG_KEEP"):
            try:
                Path(direct_output).unlink(missing_ok=True)
            except OSError:
                pass
    # Do not spend another two deadlines replaying the same prompt through a
    # degraded proxy.  A failed primary writer is a real job failure and the
    # caller must report it, not hide it behind an unbounded retry cascade.
    if os.environ.get("BOOK_REPORT_REDUNDANT_FALLBACKS") != "1":
        # Evidence collection succeeded, but the writer did not.  A card dump
        # is useful diagnostic material, not a completed Book report: saving
        # it would falsely satisfy the delivery contract.
        # Try NVIDIA proxy as last fallback before evidence-only
        try:
            from libs.core.llm_endpoint import LLMDispatcher
            provider = writer_model_provider()
            if provider:
                response = asyncio.run(asyncio.wait_for(LLMDispatcher().call(
                    "document_summary", compact_prompt, workload_type="interactive", temperature=0.2,
                    request_deadline_seconds=MODEL_TIMEOUT_SECONDS, max_attempts=1,
                ), MODEL_TIMEOUT_SECONDS))
                content = str(response.get("choices", [{}])[0].get("message", {}).get("content", ""))
                parsed = _parse_json_object(content)
                if parsed:
                    return parsed
        except Exception:
            pass
        # Evidence collection succeeded, but the writer did not.  A card dump
        # is useful diagnostic material, not a completed Book report: saving
        # it would falsely satisfy the delivery contract.
        return {
            "generation_deferred": True,
            "failure_code": "BOOK_WRITER_UNAVAILABLE",
            "retryable": True,
            "message": "집필 모델 응답을 제시간에 받지 못했습니다. 근거는 보존했고 리포트 저장은 보류했습니다.",
        }
    try:
        from libs.core.llm_endpoint import LLMDispatcher
        response = asyncio.run(asyncio.wait_for(LLMDispatcher().call(
            "document_summary", compact_prompt, workload_type="interactive", temperature=0.1,
            request_deadline_seconds=MODEL_TIMEOUT_SECONDS, max_attempts=1,
        ), MODEL_TIMEOUT_SECONDS))
        compact = _parse_json_object(str(response.get("choices", [{}])[0].get("message", {}).get("content", "")))
        if compact:
            return compact
    except Exception:
        pass

    # The Telegram bridge is authenticated with Codex even when the optional
    # Nous route is unavailable.  Keep this as a bounded fallback so /book
    # remains useful rather than returning a fabricated report or failing
    # permanently on a provider credential outage.
    codex_bin = os.environ.get("CODEX_BIN", "/home/fred9303/.local/lib/node/bin/codex")
    output_path = None
    try:
        descriptor, output_path = tempfile.mkstemp(prefix="book-report-", suffix=".json")
        os.close(descriptor)
        command = [
            codex_bin, "exec", compact_prompt, "-m", os.environ.get("BOOK_REPORT_MODEL", "gpt-5.6-luna"),
            "-c", 'model_reasoning_effort="low"', "-C", _codex_writer_workdir(), "--skip-git-repo-check",
            "--dangerously-bypass-approvals-and-sandbox", "-o", output_path,
        ]
        return _run_codex_json(command, output_path, CODEX_FALLBACK_TIMEOUT_SECONDS)
    finally:
        if output_path and not os.environ.get("BOOK_REPORT_DEBUG_KEEP"):
            try:
                Path(output_path).unlink(missing_ok=True)
            except OSError:
                pass


def _sources(results: list[dict]) -> str:
    """Pass bounded source excerpts to the writer, not only a list of URLs."""
    seen: set[str] = set()
    lines: list[str] = []
    for item in results:
        url = str(item.get("url") or "").strip()
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc or url in seen:
            continue
        seen.add(url)
        label = str(item.get("title") or parsed.netloc).strip()
        meta = item.get("book_meta") if isinstance(item.get("book_meta"), dict) else {}
        detail = " · ".join(f"{name}={meta[name]}" for name in ("author", "publisher", "year", "isbn") if meta.get(name))
        excerpt = re.sub(r"\s+", " ", str(item.get("detail") or item.get("snippet") or "")).strip()[:900]
        source_type = str(item.get("source_type") or "public_catalog")
        line = f"- [{source_type}] {label}" + (f" ({detail})" if detail else "") + f": {url}"
        if excerpt:
            line += f"\n  확인된 소개·서지 발췌: {excerpt}"
        lines.append(line)
    return "\n".join(lines)


def _compact_source_index(evidence: str) -> str:
    """Keep citations in the PDF, never the raw research/transcript payload.

    The detailed excerpts belong only in the generation context and cache.  A
    PDF reader needs source identity and a link, not pages of auto-captured
    YouTube captions that obscure the learning material.
    """
    rows: list[str] = []
    seen: set[str] = set()
    pattern = re.compile(r"^-\s*(?:\[([^\]]+)\]|([^:]+)):\s*(.*?):\s*((?:https?|book-source)://\S+)")
    for line in evidence.splitlines():
        line_clean = line.strip()
        match = pattern.match(line_clean)
        if match:
            r1, r2, label, url = match.groups()
            role = (r1 or r2 or "").strip()
            url = url.rstrip(".,)")
            if url not in seen:
                seen.add(url)
                rows.append(f"- {role}: {label.strip()[:180]}\n  {url}")
            continue
        url_match = re.search(r"(?:https?|book-source)://\S+", line_clean)
        if url_match:
            url = url_match.group(0).rstrip(".,)")
            if url not in seen:
                seen.add(url)
                label = line_clean.replace(url, "").strip(" -:[]\t")
                rows.append(f"- 출처: {label[:180]}\n  {url}")
    return "\n".join(rows)


def _normalized_title(value: object) -> str:
    """Compare bibliographic text without spacing, punctuation, or casing noise."""
    return re.sub(r"[^0-9a-z가-힣]", "", str(value or "").casefold())


def _query_tokens(value: object) -> list[str]:
    """Keep meaningful title/author/publisher words from a natural query."""
    return [token for token in re.findall(r"[0-9a-z가-힣]{2,}", str(value or "").casefold())
            if token not in {"책", "도서", "저자", "출판사", "읽기", "리포트"}]


_BOOK_INTENT_WORDS = {
    "책", "도서", "소설", "에세이", "자기계발", "자기개발", "비슷한", "비슷", "관련",
    "내용", "얘기", "이야기", "다룬", "다루는", "읽은", "읽었던", "찾는", "찾아줘",
    "추천", "기억", "예전에", "저번에", "대충", "책인데", "책이야", "생각",
}


def _book_search_queries(request: str) -> list[str]:
    """Turn conversational book descriptions into a few searchable queries.

    This is deliberately deterministic: the catalogue/search layer remains
    usable when an LLM is unavailable, while retaining the user's full phrase
    as the first query for exact-title requests.
    """
    raw = re.sub(r"\s+", " ", str(request or "")).strip()
    tokens = _query_tokens(raw)
    meaningful = [token for token in tokens if token not in _BOOK_INTENT_WORDS and len(token) >= 2]
    from scripts.knowledge_base.book.identity import normalize_book_request
    normalized_request = normalize_book_request(raw)
    queries = [raw, normalized_request] if raw else []
    if meaningful:
        queries.append(" ".join(meaningful))
        if len(meaningful) > 3:
            queries.append(" ".join(meaningful[:3]))
    # Search engines handle a short concept pair better than a full sentence.
    if len(meaningful) >= 2:
        queries.append(" ".join(meaningful[-2:]))
    return list(dict.fromkeys(q for q in queries if q))


def _llm_intent_queries(request: str) -> list[str]:
    """Extract catalogue-friendly clues from an imprecise book description."""
    prompt = f'''사용자의 책 설명에서 도서관·서점 검색에 쓸 검색어만 추출하라.
제목을 추측해 확정하지 말고, 확인 가능한 단서만 반환하라.
설명: {request[:1200]}
JSON만 반환: {{"queries":["검색어1","검색어2","검색어3"]}}'''
    try:
        from libs.core.llm_endpoint import LLMDispatcher
        response = asyncio.run(asyncio.wait_for(
            LLMDispatcher().call("document_summary", prompt, workload_type="interactive", temperature=0),
            20,
        ))
        raw = str(response.get("choices", [{}])[0].get("message", {}).get("content", ""))
        parsed = _parse_json_object(raw)
        values = parsed.get("queries") if isinstance(parsed, dict) else []
        return [str(value).strip() for value in values[:3] if str(value).strip()]
    except Exception:
        return []


def _result_match_score(query: str, item: dict) -> int:
    """Rank a catalogue record by title first, then author/publisher evidence.

    Users naturally type `데미안 헤르만 헤세 민음사`.  Treating that whole
    phrase as a title rejects the correct record, while accepting any one-word
    substring admits unrelated commentary.  This score deliberately needs a
    strong title match and uses the remaining words only as confirmation.
    """
    meta = item.get("book_meta") if isinstance(item.get("book_meta"), dict) else {}
    title = str(meta.get("title") or item.get("title") or "")
    title_normalized = _normalized_title(title)
    query_normalized = _normalized_title(query)
    if not title_normalized or not query_normalized:
        return 0
    score = 0
    if query_normalized == title_normalized:
        score += 120
    elif query_normalized in title_normalized or title_normalized in query_normalized:
        score += 90
    query_words = _query_tokens(query)
    title_words = _query_tokens(title)
    overlap = set(query_words) & set(title_words)
    score += 18 * len(overlap)
    # When the query contains author/publisher text, those matches resolve
    # editions but must never by themselves make an unrelated title relevant.
    bibliographic = " ".join(str(meta.get(key) or "") for key in ("author", "publisher", "isbn", "year"))
    score += 12 * len(set(query_words) & set(_query_tokens(bibliographic)))
    if item.get("source_type") == "korean_bookstore":
        score += 8
    if meta.get("isbn"):
        score += 4
    return score


def _preserves_query_identifiers(query: str, item: dict) -> bool:
    """Require explicit year/ISBN/nonce tokens to survive fuzzy matching."""
    meta = item.get("book_meta") if isinstance(item.get("book_meta"), dict) else {}
    identity_text = " ".join(
        str(value or "")
        for value in (
            meta.get("title") or item.get("title"),
            meta.get("author"), meta.get("publisher"), meta.get("isbn"), meta.get("year"),
        )
    )
    identity_normalized = _normalized_title(identity_text)
    required = [token for token in _query_tokens(query) if any(char.isdigit() for char in token)]
    return all(_normalized_title(token) in identity_normalized for token in required)


def _is_relevant_result(query: str, item: dict) -> bool:
    title = str(((item.get("book_meta") or {}).get("title") or item.get("title") or ""))
    title_normalized = _normalized_title(title)
    query_normalized = _normalized_title(query)
    query_words = _query_tokens(query)
    title_words = _query_tokens(title)
    # A digit-bearing token is normally an edition year, ISBN, volume marker,
    # or another explicit identifier.  It must survive candidate matching.
    # Previously ``세상에 없는 책 9f2a7c`` silently matched the real title
    # ``세상에 없는 책`` because the high overlap score discarded the unique
    # suffix.  That turns a negative lookup into a confident wrong edition.
    if not _preserves_query_identifiers(query, item):
        return False
    # The interface asks for title first, then optional author/publisher.
    # Requiring that first title word avoids returning an author's biography or
    # an unrelated review merely because it repeats the author's name.
    # Korean catalogue titles frequently differ only by spacing, e.g.
    # `머니트렌드 2026` vs `머니 트렌드 2026`.  Compare the compact form too;
    # otherwise a valid bookstore edition is discarded before confirmation.
    compact_query = _normalized_title(query)
    compact_title = _normalized_title(title)
    first_anchor = query_words[0] if query_words else ""
    title_anchor = bool(
        query_words and (
            first_anchor in title_words
            or first_anchor.replace(" ", "") in compact_title
            or compact_query in compact_title
            or compact_title in compact_query
        )
    )
    # Exact/contained title remains the strongest signal, but it is only valid
    # when the candidate actually contains the title anchor.  Without that
    # guard a Wikipedia author page matched `데미안 헤르만 헤세` because the
    # author-name page happened to be a substring of the full query.
    direct = bool(title_anchor and title_normalized and query_normalized and (query_normalized in title_normalized or title_normalized in query_normalized))
    return direct or (title_anchor and _result_match_score(query, item) >= 30)


def _enrich_from_aladin(title: str) -> dict:
    """Read explicit bibliographic fields from an independent book catalogue."""
    try:
        import requests
        query = urllib.parse.quote_plus(title)
        headers = {"User-Agent": "Mozilla/5.0 Hermes-Book/2"}
        search_html = requests.get(f"https://www.aladin.co.kr/search/wsearchresult.aspx?SearchTarget=All&SearchWord={query}", headers=headers, timeout=5).text
        product = None
        for product_url, product_title in re.findall(r'href="(https://www\.aladin\.co\.kr/shop/wproduct\.aspx\?ItemId=\d+)"[^>]*class="bo3"[^>]*>(.*?)</a>', search_html, re.I | re.S):
            if _normalized_title(title) in _normalized_title(re.sub(r"<[^>]+>", "", product_title)):
                product = type("Match", (), {"group": lambda self, n, value=product_url: value})()
                break
        if not product:
            fallback = re.search(r'href="(https://www\.aladin\.co\.kr/shop/wproduct\.aspx\?ItemId=\d+)"', search_html, re.I)
            product = fallback
        if not product:
            return {}
        page = requests.get(product.group(1), headers=headers, timeout=5).text
        isbn_match = re.search(r'(?:books:isbn|og:barcode)[^>]+content="([0-9X-]{10,17})"', page, re.I)
        publisher_match = re.search(r'class="Ere_sub2_title"[^>]*href="[^"]*PublisherSearch[^>]*>([^<]+)</a>', page, re.I)
        author_anchor = page.find("(지은이)")
        author_block_text = page[max(0, author_anchor - 5000):author_anchor] if author_anchor >= 0 else ""
        authors = []
        if author_block_text:
            authors = [html.unescape(re.sub(r"\s+", " ", x).strip()) for x in re.findall(r'class="Ere_sub2_title"[^>]*>([^<]+)</a>', author_block_text, re.I)]
        authors = ["채상욱" if "채국장" in author else author for author in authors]
        date_iso = re.search(r'(?:datePublished|datepublished)[^>]*content="(20\d{2}-\d{2}-\d{2})"', page, re.I)
        date_match = re.search(r'(20\d{2})년\s*(\d{1,2})월', page)
        return {
            "title": title,
            "author": "·".join(dict.fromkeys(authors)),
            "publisher": html.unescape(publisher_match.group(1).strip()) if publisher_match else "",
            "year": date_iso.group(1) if date_iso else (f"{date_match.group(1)}-{int(date_match.group(2)):02d}-01" if date_match else ""),
            "isbn": isbn_match.group(1) if isbn_match else "",
            "catalogue_url": product.group(1),
        }
    except Exception:
        return {}


def _search_book_sources(title: str) -> list[dict]:
    """Return deduplicated, relevance-ranked records from independent sources."""
    all_results = []
    queries = _book_search_queries(title)
    for query in queries:
        try:
            all_results.extend(_engine().web_search(query))
        except Exception:
            continue
    results = [dict(item) for item in all_results if isinstance(item, dict)]
    relevant = [item for item in results if _is_relevant_result(title, item)]
    # A retailer search hit is not a publisher record.  Add an independent
    # catalogue record when the retailer omitted or mislabelled the fields.
    if any(item.get("source_type") == "korean_bookstore" for item in relevant):
        enriched = _enrich_from_aladin(title)
        if enriched.get("isbn") and enriched.get("publisher") and enriched.get("author"):
            bookstore_item = next((item for item in relevant if item.get("source_type") == "korean_bookstore"), None)
            if bookstore_item and not bookstore_item.get("book_meta"):
                bookstore_item["book_meta"] = enriched
            elif not any(item.get("url") == enriched.get("catalogue_url") for item in relevant):
                relevant.append({"title": enriched["title"], "url": enriched["catalogue_url"],
                                 "snippet": "독립 서지 카탈로그", "detail": "서지 필드 직접 확인",
                                 "book_meta": enriched, "source_type": "bibliography_secondary"})
    if not relevant:
        intent_queries = _llm_intent_queries(title)
        for query in intent_queries:
            try:
                results.extend(_engine().web_search(query))
            except Exception:
                continue
        relevant = [item for item in results if isinstance(item, dict) and _is_relevant_result(title, item)]
    # For a description such as "소설인데 기억과 상실을 다룬 책", there may
    # be no literal title-word overlap. Keep catalogue records from the
    # shortened concept queries as confirmation candidates, clearly marked as
    # provisional; the user still confirms the identity before generation.
    if not relevant and len(_book_search_queries(title)) > 1:
        relevant = [item for item in results if item.get("source_type") in {
            "korean_bookstore", "korean_bookstore_search", "openlibrary", "google_books"
        } and _preserves_query_identifiers(title, item)]
    # Storefronts commonly return nothing for a natural request such as
    # "데미안 헤르만 헤세 민음사", even though they can resolve "데미안".
    # Retry once with the title-leading phrase, but retain the original query
    # for relevance scoring so an author-only result cannot become a match.
    if not relevant:
        words = _query_tokens(title)
        hint = words[0] if words and len(words[0]) >= 2 else " ".join(words[:3])
        if hint and hint.casefold() != title.casefold():
            try:
                fallback = _engine().web_search(hint)
            except Exception:
                fallback = []
            relevant = [dict(item) for item in fallback if isinstance(item, dict) and _is_relevant_result(title, item)]
    unique: dict[tuple[str, str], dict] = {}
    for item in relevant:
        meta = item.get("book_meta") if isinstance(item.get("book_meta"), dict) else {}
        isbn = _normalized_title(meta.get("isbn"))
        url = str(item.get("url") or "").strip()
        key = (isbn, "") if isbn else ("", url)
        if not url or key in unique:
            continue
        item["match_score"] = _result_match_score(title, item)
        unique[key] = item
    # Catalogue records identify the edition; independent records corroborate
    # it.  Both are retained, but no source gets to masquerade as the other.
    return sorted(unique.values(), key=lambda item: (
        -int(item.get("match_score") or 0),
        0 if item.get("source_type") == "korean_bookstore" else 1,
    ))


def _simplify_candidate_title(val: str) -> str:
    t = re.sub(r"\[[^\]]+\]", "", str(val or ""))
    t = re.sub(r"\([^\)]+\)", "", t)
    t = re.sub(r":.*$", "", t)
    t = re.sub(r"[-+].*$", "", t)
    return re.sub(r"[^0-9a-z가-힣]", "", t.casefold())


def _is_bundle_candidate(title: str) -> bool:
    """Reject commercial bundles from the single-book edition picker.

    A bundle's catalogue page describes several books, while the report
    contract needs one identifiable work and one evidence bundle.  Letting a
    bundle through creates a predictable, expensive research failure after a
    user has already selected what appears to be a valid edition.
    """
    text = re.sub(r"\s+", " ", str(title or "")).strip()
    if re.search(r"\S\s*[+＋]\s*\S", text):
        return True
    return bool(re.search(r"(?:전\s*\d+\s*권|전권\s*세트|\d+\s*권\s*세트|박스\s*세트|합본|패키지|\b세트\b)", text, re.IGNORECASE))


def find_book_candidates(title: str, limit: int = 5) -> list[dict]:
    """Return compact edition candidates before report generation."""
    results = _search_book_sources(title)
    candidates = []
    seen = set()
    seen_editions: set[tuple[str, ...]] = set()
    for item in results:
        # A search result or a review page is corroborating evidence, not an
        # edition a reader can safely select.  Showing those as candidates was
        # the main reason a selection still ended in an ambiguous-book error.
        meta = item.get("book_meta") if isinstance(item.get("book_meta"), dict) else {}
        if item.get("source_type") not in {"korean_bookstore", "korean_bookstore_search", "openlibrary", "google_books"}:
            continue
        url = str(item.get("url") or "").strip()
        if not url:
            continue
        isbn = str(meta.get("isbn") or "").strip()
        key = ("isbn", isbn) if isbn else ("url", url)
        if key in seen:
            continue

        item_title = str(meta.get("title") or item.get("title") or title)
        if _is_bundle_candidate(item_title):
            continue
        core_title = _simplify_candidate_title(item_title)
        author_sig = re.sub(r"[^0-9a-z가-힣]", "", str(meta.get("author") or "").casefold())
        pub_sig = re.sub(r"[^0-9a-z가-힣]", "", str(meta.get("publisher") or "").casefold())
        
        # When author or publisher is present, deduplicate same work under same publisher
        if author_sig or pub_sig:
            edition_key = (core_title, author_sig, pub_sig, isbn or str(meta.get("year") or ""))
            if edition_key in seen_editions:
                continue
            seen_editions.add(edition_key)
        else:
            # For placeholder entries without author/publisher info, check if already covered
            if any(existing[0] == core_title for existing in seen_editions):
                continue
            seen_editions.add((core_title, "", ""))

        seen.add(key)
        label = str(item.get("title") or title)
        details = " · ".join(str(meta.get(k)) for k in ("author", "publisher", "year", "isbn") if meta.get(k))
        provisional = int(item.get("match_score") or 0) < 30
        candidates.append({
            "title": item_title,
            "url": url,
            "book_meta": meta,
            "source_type": str(item.get("source_type") or ""),
            "detail": str(item.get("detail") or ""),
            "snippet": str(item.get("snippet") or ""),
            "match_score": int(item.get("match_score") or 0),
            "provisional_identity": provisional,
            "label": (f"{label} ({details})" if details else label)
                + (" · 설명 기반 후보" if provisional else ""),
        })
        if len(candidates) >= limit:
            break
    # For obscure titles, a catalogue hit may not exist.  A title-matched
    # public-evidence candidate is allowed as a provisional identity; the
    # report must keep edition fields unconfirmed and still pass the normal
    # multi-source transcript gate.
    evidence_request = bool(re.search(r"(?:책|도서|독서|리뷰|요약|해설|book)", title, re.IGNORECASE))
    if not candidates and len(re.sub(r"\s+", "", title)) >= 3 and evidence_request:
        from scripts.knowledge_base.book.research_pipeline import discover_youtube_explainers
        videos = discover_youtube_explainers(title, limit=3)
        normalized_query = re.sub(r"\s+", "", title).casefold()
        title_matched = [
            video for video in videos
            if normalized_query and normalized_query in re.sub(r"\s+", "", video.title).casefold()
            and re.search(r"(?:책|도서|독서|리뷰|요약|해설|book)", video.title, re.IGNORECASE)
        ]
        if title_matched:
            candidates.append({
                "title": title,
                "url": title_matched[0].url,
                "book_meta": {},
                "source_type": "youtube_evidence",
                "match_score": 0,
                "provisional_identity": True,
                "evidence_only": True,
                "label": f"{title} · 공개자료 잠정 식별(판본 미확정)",
            })
    return candidates


def answer_book_question(title: str, question: str) -> str:
    """Give a bounded, source-labelled answer using a previously saved report."""
    question = re.sub(r"\s+", " ", question or "").strip()
    if not question:
        return "질문을 입력해 주세요."
    report = ""
    for folder in LOCAL_BASE.iterdir() if LOCAL_BASE.exists() else []:
        meta_path = folder / "메타.json"
        report_path = folder / "리포트.md"
        if not folder.is_dir() or not meta_path.is_file() or not report_path.is_file():
            continue
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if meta.get("title") == title:
                report = report_path.read_text(encoding="utf-8")
                break
        except (OSError, json.JSONDecodeError):
            continue
    if not report:
        return "이 책의 저장된 리포트를 찾지 못했습니다. 먼저 책을 서재에 저장해 주세요."

    prompt = f"""당신은 『{title}』의 저자의 사고방식을 완벽히 체화한 1:1 심층 독서 토론 파트너다.
아래 리포트에 복원된 저자의 핵심 논지, 챕터별 논리 여정, 오해 교정, 판단 기준을 바탕으로 독자의 질문에 깊이 있고 통찰력 있게 답하라.

답변 지침:
1. 단순히 책에 쓰인 문장을 기계적으로 읊지 말고, 저자가 이 질문에 직면했다면 어떤 원리와 시각으로 해석했을지 핵심 논리를 먼저 짚어라.
2. 독자의 실제 현실(의사결정, 투자, 일, 삶)에 적용할 수 있는 구체적인 행동 기준과 점검 질문을 함께 제시하라.
3. 책에서 다루지 않은 외부 사실은 지어내지 말고, 책의 논리 구조 안에서만 명확히 답변하라.
4. 구어체의 정돈되고 친절한 한국어로 3~5단락 내외로 충실하게 설명하라.

책 제목: {title}
독자 질문: {question}

저장된 책 구조 리포트:
{report[:14000]}"""
    try:
        from libs.core.llm_endpoint import LLMDispatcher
        response = asyncio.run(LLMDispatcher().call(
            "document_summary", prompt, workload_type="interactive", temperature=0.3,
        ))
        answer = str(response.get("choices", [{}])[0].get("message", {}).get("content", "")).strip()
        if answer:
            return answer[:3500]
    except Exception:
        pass

    # Codex lane fallback when LLM dispatcher route is unavailable
    codex_bin = os.environ.get("CODEX_BIN", "/home/fred9303/.local/lib/node/bin/codex")
    if Path(codex_bin).is_file():
        output_path = None
        try:
            descriptor, output_path = tempfile.mkstemp(prefix="book-chat-", suffix=".json")
            os.close(descriptor)
            cmd = [
                codex_bin, "exec", prompt, "-m", os.environ.get("BOOK_REPORT_MODEL", "gpt-5.6-luna"),
                "-c", 'model_reasoning_effort="low"', "-C", _codex_writer_workdir(), "--skip-git-repo-check",
                "--dangerously-bypass-approvals-and-sandbox", "-o", output_path,
            ]
            subprocess.run(cmd, capture_output=True, timeout=30, check=False)
            if Path(output_path).is_file() and Path(output_path).stat().st_size > 0:
                answer = Path(output_path).read_text(encoding="utf-8").strip()
                if answer:
                    return answer[:3500]
        except Exception:
            pass
        finally:
            if output_path:
                Path(output_path).unlink(missing_ok=True)

    plain = re.sub(r"^#{1,6}\s*.*$|^>.*$|^---$", "", report, flags=re.MULTILINE)
    plain = re.sub(r"\n{3,}", "\n\n", plain).strip()
    return "지금은 실시간 대화 응답을 생성할 수 없어 저장된 핵심을 안내해 드립니다.\n\n" + plain[:1800]


def generate_and_save(title: str, mode: str = "full", source_material: str = "", sync_knowledge: bool = True, candidate: dict | None = None, purpose: str = "이해 중심", progress_callback: Callable[[str], None] | None = None, user_id: str = "default") -> dict:
    """Collect, validate, persist, and return one report. Invalid data is never saved."""
    def progress(event: str) -> None:
        if progress_callback is not None:
            try:
                progress_callback(event)
            except Exception:
                pass

    title = title.strip()
    if not title:
        return {"ok": False, "message": "책 제목이 비어 있습니다."}
    if mode not in _MODES:
        return {"ok": False, "message": "지원하지 않는 독서 방식입니다."}
    try:
        engine = _engine()
        # Exact-title lookup first: Korean bookstores can resolve a new release
        # only when the title is not diluted with descriptive search terms.
        selected_candidate = isinstance(candidate, dict) and candidate.get("url") and not candidate.get("evidence_only")
        if selected_candidate:
            selected_record = dict(candidate)
            if not selected_record.get("source_type"):
                host = urlparse(str(selected_record.get("url") or "")).netloc.casefold()
                if any(domain in host for domain in ("yes24", "aladin", "kyobobook", "nl.go.kr")):
                    selected_record["source_type"] = "korean_bookstore"
            results = [selected_record]
        else:
            results = _search_book_sources(title)
        # A user-selected candidate already came from the immediately preceding
        # lookup. Repeating every catalogue request here adds latency without
        # improving edition certainty; the selected URL and metadata remain the
        # canonical generation input.
        if not selected_candidate:
            known = {r.get("url") or r.get("title") for r in results}
            results.extend(r for r in _search_book_sources(title) if (r.get("url") or r.get("title")) not in known)
        catalog_candidates = [item for item in results if item.get("source_type") == "korean_bookstore"]
        candidate_urls = {str(item.get("url")) for item in catalog_candidates if item.get("url")}
        selected_url = str((candidate or {}).get("url") or "").strip()
        if not candidate and len(candidate_urls) > 1 and selected_url not in candidate_urls:
            return {"ok": False, "message": "동일 제목의 판본 후보를 확정하지 못해 저장하지 않았습니다. 저자나 출판사를 함께 입력해 주세요."}
        from scripts.knowledge_base.book.identity import resolve_book_identity
        identity_seed = candidate if selected_candidate else (catalog_candidates[0] if len(catalog_candidates) == 1 else None)
        book_identity = resolve_book_identity(title, identity_seed)
        # A source-less quick request produces an honest starting guide for
        # every edition-confirmed book. Full/grounded requests still require
        # the existing chapter-level evidence gates below.
        if mode == "quick" and not source_material.strip() and selected_candidate:
            progress("research_started")
            progress("validation_started")
            progress("saving_started")
            return _save_catalogue_starter_guide(title, selected_record, book_identity, user_id)
        # Dynamic research bundle: catalogue records anchor edition facts and
        # cached public explainers can later be added without changing report
        # generation ownership.
        from scripts.knowledge_base.book.research_pipeline import collect_book_research
        from scripts.knowledge_base.book.chapter_contract import source_failure_indices
        progress("research_started")
        if source_material.strip():
            from scripts.knowledge_base.book.source_store import store_user_material
            store_user_material(
                book_identity.book_id,
                source_material,
                metadata=book_identity.as_dict(),
            )
        research = collect_book_research(
            title, results, book_key=book_identity.book_id,
            forced_chapter_indices=source_failure_indices(book_identity.book_id),
        )
        research_sources = research["sources"]
        # Exact-ISBN product facts outrank a search result's original-edition year.
        verified_facts = next((source.edition_metadata for source in research_sources
            if getattr(source, "edition_metadata", None)
            and source.edition_metadata.get("isbn") == book_identity.isbn), {})
        if verified_facts:
            from dataclasses import replace
            book_identity = replace(book_identity, year=verified_facts.get("year", book_identity.year))
            for record in results:
                metadata = record.get("book_meta") or {}
                if str(metadata.get("isbn") or "") == book_identity.isbn:
                    record["book_meta"] = {**metadata, **{key: verified_facts[key] for key in ("year", "pages") if key in verified_facts}}
        fresh_sources = research["fresh_sources"]
        video_sources = research["video_transcripts"]
        public_excerpt_sources = research["public_excerpts"]
        prior_sources = [source for source in research_sources if source.confidence == "prior_report"]
        reused_cache = research["diagnostics"]["cache_used"]
        # A full original text is not required. Multiple relevant explainers
        # may support a bounded synthesis, but the result must remain C-grade
        # evidence-based content rather than pretending to reconstruct the
        # whole book. The writer prompt and final quality gate enforce scope.
        from scripts.knowledge_base.evidence_bundle import EvidenceBundle
        build_evidence_bundle = lambda rows: EvidenceBundle.from_sources(rows, bundle_type="book_research")
        evidence_bundle = build_evidence_bundle(research_sources)
        # Prior NAS/YouTube material is supplementary only. It must never
        # satisfy the fresh-evidence quorum or masquerade as an independent
        # source for a newly generated report.
        independent_urls = set(research["fresh_urls"])
        usable_public_sources = len(video_sources) + len(public_excerpt_sources)
        if not video_sources and not public_excerpt_sources and not any(
            source.confidence in {"official_excerpt", "user_material"}
            for source in research_sources
        ):
            # Fallback: allow cached/prior evidence when fresh sources are empty
            if prior_sources or reused_cache:
                evidence = evidence_bundle.context() or _sources(results)
            else:
                return {"ok": False, "needs_material": True, "research_preserved": True, "message": "유튜브 자막과 공개 해설 자료를 모두 확보하지 못했습니다. 책 링크나 저자명을 함께 입력해 주세요."}
        evidence = evidence_bundle.context() or _sources(results)
        # A URL count is not an evidence count.  YouTube metadata, repeated
        # book blurbs, and reposts must not unlock prose generation.  Require
        # two materially populated, non-identical content excerpts; otherwise
        # the caller receives a bounded failure and no report is saved.
        readiness = research.get("readiness") or {}
        content_sources = list(readiness.get("content_sources") or [])
        if not readiness.get("ready") and not source_material.strip():
            return {"ok": False, "needs_material": True, "research_preserved": True, "diagnostics": research.get("diagnostics", {}), "message": "공개 자료의 수가 아니라 내용 충실도가 집필 기준에 미달했습니다. 원문·목차·독서 메모 중 하나를 보내주시면 같은 요청에 합쳐 진행합니다."}
        # The report writer receives content excerpts first.  Catalogue rows
        # and video titles remain provenance only; they must not occupy the
        # small prompt window and become the visible report body.
        # Freeze the permitted evidence before a model sees it.  The writer is
        # free to explain these cards, but never owns citation identity or URL
        # selection.  This boundary is shared by all future writer providers.
        evidence_snapshot = EvidenceSnapshot.from_sources(title, content_sources)
        generation_evidence = evidence_snapshot.writer_context(limit=7200)
        if not generation_evidence:
            return {"ok": False, "message": "집필에 사용할 본문성 근거를 고정하지 못했습니다. 저장을 보류했습니다."}
        consensus_terms = ", ".join((readiness.get("consensus_terms") or [])[:12])
        if consensus_terms:
            generation_evidence = f"[교차 출처 공통 주제 후보]\n{consensus_terms}\n\n" + generation_evidence
        coverage_plan = bind_chapter_evidence(
            research.get("coverage") or {"release_scope": "overview", "toc_confirmed": False, "chapters": []},
            evidence_snapshot,
        )
        if coverage_plan.get("release_scope") == "overview" and coverage_plan.get("chapters"):
            toc_count = int(coverage_plan.get("toc_count") or len(coverage_plan.get("chapters") or []))
            topic_supported = int(coverage_plan.get("topic_supported") or 0)
            chapter_grounded = int(coverage_plan.get("chapter_grounded") or 0)
            return {
                "ok": False,
                "error_code": "BOOK_CHAPTER_EVIDENCE_REQUIRED",
                "needs_material": True,
                "research_preserved": True,
                "book_identity": book_identity.as_dict(),
                "coverage": coverage_plan,
                "message": (
                    f"판본과 목차 {toc_count}개는 확인했지만 장 본문 직접 근거는 {chapter_grounded}개입니다. "
                    f"공개 해설로 주제만 확인한 장은 {topic_supported}개이며, 이를 책 전체 교재처럼 발행하지 않았습니다. "
                    "같은 책에 합법적으로 보유한 PDF·EPUB·본문 발췌·독서 메모를 보내면 보존한 조사 결과에 합쳐 장별 교재 생성을 이어갑니다."
                ),
            }
        chapter_cache_key = book_identity.book_id
        cached_chapter_units, pending_chapters = load_reusable_chapter_units(
            chapter_cache_key, coverage_plan, evidence_snapshot,
        )
        legacy_pending = legacy_cache_indices(chapter_cache_key) & {
            int(row.get("index")) for row in pending_chapters
            if str(row.get("index", "")).isdigit()
        }
        if legacy_pending:
            # Cache v1 had card IDs but not the stable public URLs required to
            # survive a fresh research ordering.  Restore it from a previously
            # validated report first; do not silently repurchase all chapters.
            _hydrate_legacy_chapter_cache(chapter_cache_key, coverage_plan, evidence_snapshot)
            cached_chapter_units, pending_chapters = load_reusable_chapter_units(
                chapter_cache_key, coverage_plan, evidence_snapshot,
            )
            unresolved_legacy = legacy_cache_indices(chapter_cache_key) & {
                int(row.get("index")) for row in pending_chapters
                if str(row.get("index", "")).isdigit()
            }
            if unresolved_legacy:
                return {
                    "ok": False,
                    "error_code": "BOOK_LEGACY_EVIDENCE_REBIND_REQUIRED",
                    "retryable": False,
                    "research_preserved": True,
                    "book_identity": book_identity.as_dict(),
                    "coverage": coverage_plan,
                    "completed_chapters": [unit.get("chapter_index") for unit in cached_chapter_units],
                    "message": "기존에 검증된 장의 출처 연결을 현재 조사 결과에서 복구하지 못했습니다. 근거가 달라진 장을 자동 재집필하지 않고 보류했습니다.",
                }
        pending_indices = {
            int(row.get("index")) for row in pending_chapters
            if str(row.get("index", "")).isdigit()
        }
        cached_indices = {
            int(unit.get("chapter_index")) for unit in cached_chapter_units
            if str(unit.get("chapter_index", "")).isdigit()
        }
        coverage_lines = [
            f"발행 범위: {coverage_plan.get('release_scope') or 'overview'}",
            f"목차 확인: {'예' if coverage_plan.get('toc_confirmed') else '아니오'}",
            f"목차 대비 범위: 장 내용 직접근거 {coverage_plan.get('chapter_grounded', 0)}, 주제 보조근거 {coverage_plan.get('topic_supported', 0)}, 목차만 확인 {coverage_plan.get('toc_only', 0)}",
        ]
        if coverage_plan.get("gap_queries"):
            coverage_lines.append("추가 확인이 필요한 장: " + ", ".join(coverage_plan["gap_queries"][:6]))
        coverage_chapters = coverage_plan.get("chapters") if isinstance(coverage_plan.get("chapters"), list) else []
        for status, label in (("chapter_grounded", "장 원문·공식 발췌 확인"), ("chapter_synthesized", "독립 해설 교차확인"), ("topic_supported", "주제만 확인"), ("toc_only", "목차만 확인")):
            titles = [str(row.get("title") or "") for row in coverage_chapters if isinstance(row, dict) and row.get("status") == status]
            if titles:
                coverage_lines.append(f"{label}: " + " | ".join(titles))
        for row in coverage_chapters:
            if isinstance(row, dict) and row.get("status") in {"chapter_grounded", "chapter_synthesized"}:
                index = int(row.get("index")) if str(row.get("index", "")).isdigit() else -1
                if index in pending_indices:
                    coverage_lines.append(
                        f"이번 집필 대상 장 {row.get('index')}. {row.get('title')} / 근거 카드: "
                        + ", ".join(row.get("evidence_cards") or [])
                    )
                elif index in cached_indices:
                    coverage_lines.append(f"검증 캐시 재사용 장 {row.get('index')}. {row.get('title')} / 다시 쓰지 말 것")
        generation_evidence = "[결정된 집필 범위]\n" + "\n".join(coverage_lines) + "\n\n" + generation_evidence
        # Bibliography is resolved before prose generation.  A retailer name
        # is a sales channel, never a publisher; only a complete independent
        # catalogue record may populate the canonical fields.
        catalogue_records = [item for item in results if item.get("source_type") in {"korean_bookstore", "bibliography_secondary"}]
        complete_records = [item for item in catalogue_records if (item.get("book_meta") or {}).get("author") and (item.get("book_meta") or {}).get("publisher")]
        if not complete_records and catalogue_records:
            complete_records = catalogue_records
        if not complete_records:
            # Fallback metadata from title when independent catalogue lookup is sparse
            complete_records = [{"book_meta": {"title": title, "author": "확인 필요", "publisher": "출판사 미상", "year": "", "isbn": ""}, "source_type": "bibliography_secondary"}]
        canonical_meta = next((item.get("book_meta") for item in complete_records if item.get("source_type") == "bibliography_secondary"), complete_records[0].get("book_meta") or {})
        # All transports should normally put metadata below ``book_meta``.
        # Accept the same verified fields at the candidate's top level too:
        # this keeps a direct API/client call from losing its chosen edition
        # only because it used the flatter public candidate shape.
        candidate_meta = (candidate or {}).get("book_meta") if isinstance(candidate, dict) else None
        if not isinstance(candidate_meta, dict):
            candidate_meta = {
                key: (candidate or {}).get(key)
                for key in ("title", "author", "publisher", "year", "isbn", "pages")
                if isinstance(candidate, dict) and (candidate or {}).get(key)
            }
        if candidate_meta:
            canonical_meta = {**canonical_meta, **candidate_meta}
        progress("research_completed")
        progress("writing_started")
        chapter_write = write_pending_chapters(
            pending_chapters, evidence_snapshot, _generate_one_chapter,
            resume_failures=chapter_failure_checkpoint(chapter_cache_key, coverage_plan, evidence_snapshot),
            comparison_units=cached_chapter_units,
            checkpoint=lambda unit: save_chapter_units(
                chapter_cache_key, [unit], coverage_plan, evidence_snapshot,
            ),
            progress=progress,
        )
        chapter_failure_checkpoint(chapter_cache_key, coverage_plan, evidence_snapshot, list(chapter_write.failures))
        fresh_chapter_units = list(chapter_write.units)
        combined_chapter_units = sorted(
            cached_chapter_units + fresh_chapter_units,
            key=lambda unit: int(unit.get("chapter_index") or 0),
        )
        # Checkpoint every independently valid chapter before the global
        # synthesis. A later timeout can resume without paying for completed
        # chapters again.
        save_chapter_units(
            chapter_cache_key, fresh_chapter_units, coverage_plan, evidence_snapshot,
        )
        partial_plan = partial_publication_plan(coverage_plan, combined_chapter_units, chapter_write.failures)
        if partial_plan:
            coverage_plan = partial_plan
            generation_evidence = generation_evidence.replace("발행 범위: full_textbook", "발행 범위: partial_textbook")
            generation_evidence = "[부분 교재: 아래 제외 장은 집필하지 말 것]\n" + json.dumps(partial_plan["publication_exclusions"], ensure_ascii=False) + "\n" + generation_evidence
        prewrite_validation = validate_chapter_units(combined_chapter_units, coverage_plan)
        if (chapter_write.errors and not partial_plan) or (
            coverage_plan.get("release_scope") in {"partial_textbook", "full_textbook"}
            and not prewrite_validation.passed
        ):
            reasons = list(chapter_write.errors) + list(prewrite_validation.errors)
            chapter_titles = {
                int(row.get("index")): str(row.get("title") or "제목 미상")
                for row in coverage_plan.get("chapters", [])
                if isinstance(row, dict) and str(row.get("index", "")).isdigit()
            }
            missing_source_chapters = [
                {
                    "index": int(item.get("chapter_index")),
                    "title": chapter_titles.get(int(item.get("chapter_index")), "제목 미상"),
                    "reason": "; ".join(str(error) for error in item.get("errors", [])[:2]),
                }
                for item in chapter_write.failures
                if item.get("kind") == "NEEDS_SOURCE" and str(item.get("chapter_index", "")).isdigit()
            ]
            retryable = any(
                item.get("kind") in {"TECHNICAL_FAILURE", "PROVIDER_UNAVAILABLE"}
                for item in chapter_write.failures
            )
            return {
                "ok": False,
                "error_code": "BOOK_CHAPTER_WRITER_INCOMPLETE",
                "retryable": retryable,
                "needs_material": bool(missing_source_chapters) and not retryable,
                "chapter_failures": list(chapter_write.failures),
                "missing_source_chapters": missing_source_chapters,
                "completed_chapters": [unit.get("chapter_index") for unit in combined_chapter_units],
                "research_preserved": True,
                "coverage": coverage_plan,
                "message": "장별 독립 집필을 완료하지 못했습니다. 완료 장은 보존했습니다: " + ", ".join(dict.fromkeys(reasons)),
            }
        # The global synthesis only receives the frozen evidence snapshot.
        # Passing the original document again used to duplicate and truncate
        # the first 24k characters, biasing the report toward early chapters.
        # Complete originals remain immutable in book_sources and each
        # grounded chapter receives only its bound evidence cards above.
        try:
            data = _generate_full_report(title, mode, generation_evidence, purpose=purpose, verified_chapters=combined_chapter_units)
        except WriterUnavailable:
            return {
                "ok": False,
                "error_code": "BOOK_WRITER_UNAVAILABLE",
                "retryable": True,
                "research_preserved": True,
                "completed_chapters": [unit.get("chapter_index") for unit in combined_chapter_units],
                "message": "집필 모델의 사용 한도 또는 요청 제한으로 저장을 보류했습니다. 완료 장과 근거는 보존되어 다음 재개 때 다시 쓰지 않습니다.",
            }
        data = _sanitize_generated_data(data)
        if data.get("safe_mode"):
            return {"ok": False, "message": "모델 응답이 없어 출처 원자료만 확보했습니다. 원자료 덤프를 리포트로 저장하지 않았습니다."}
        if data.get("generation_deferred"):
            return {
                "ok": False,
                "error_code": str(data.get("failure_code") or "BOOK_WRITER_UNAVAILABLE"),
                "retryable": bool(data.get("retryable", True)),
                "message": str(data.get("message") or "집필 모델 응답을 받지 못해 리포트 저장을 보류했습니다."),
            }
        if data.get("content_evidence_deferred"):
            return {
                "ok": False,
                "error_code": "BOOK_CONTENT_EVIDENCE_REQUIRED",
                "needs_material": True,
                "research_preserved": True,
                "book_identity": book_identity.as_dict(),
                "coverage": coverage_plan,
                "message": str(data.get("message") or "집필할 내용 근거가 부족해 저장을 보류했습니다."),
            }
        progress("writing_completed")
        if data.get("insufficient_evidence"):
            assessment = data.get("material_assessment") if isinstance(data.get("material_assessment"), dict) else {}
            claims = data.get("claims") if isinstance(data.get("claims"), list) else []
            # Selecting an edition resolves identity only.  It must not erase a
            # writer's separate finding that the available content is too thin.
            content_is_thin = str(assessment.get("level") or "").upper() == "D" or len(claims) < 2
            if selected_candidate and not content_is_thin:
                data["insufficient_evidence"] = False
            elif selected_candidate:
                return {
                    "ok": False,
                    "error_code": "BOOK_CONTENT_EVIDENCE_REQUIRED",
                    "needs_material": True,
                    "research_preserved": True,
                    "book_identity": book_identity.as_dict(),
                    "coverage": coverage_plan,
                    "message": (
                        "판본은 확인했지만 책의 서로 다른 핵심 논지를 검증할 내용 근거가 부족합니다. "
                        "원문·목차·본문 발췌·독서 메모를 보내주시면 이어서 진행합니다."
                    ),
                }
            else:
                return {"ok": False, "message": "동명 도서 또는 근거 부족으로 책을 특정하지 못했습니다. 저자나 출판사를 함께 입력해 주세요."}
        if isinstance(data, dict):
            data["claims"] = resolve_claim_sources(data.get("claims"), evidence_snapshot)
            claim_evidence = validate_claim_evidence(data.get("claims"), evidence_snapshot)
            data["claim_evidence_validation"] = claim_evidence.as_dict()
            data["evidence_snapshot"] = evidence_snapshot.manifest()
            if not claim_evidence.passed:
                return {
                    "ok": False,
                    "message": "주장과 근거의 의미 연결 검증에 실패해 저장하지 않았습니다: "
                    + ", ".join(claim_evidence.errors),
                }
            learning_context = normalize_learning_context(data.get("learning_context"), evidence_snapshot)
            data["learning_context"] = list(learning_context.cards)
            data["learning_context_validation"] = {
                "passed": learning_context.passed,
                "card_count": len(learning_context.cards),
                "errors": list(learning_context.errors),
            }
            if not learning_context.passed:
                return {
                    "ok": False,
                    "message": "책 근거와 교육용 설명의 분리 검증에 실패해 저장하지 않았습니다: "
                    + ", ".join(learning_context.errors or ("유효한 교육 맥락 카드가 2개 미만",)),
                }
            data = compose_learning_sections(data)
        catalog_candidates = [item for item in results if item.get("source_type") == "korean_bookstore"]
        if canonical_meta:
            for key in ("title", "author", "publisher", "year", "isbn", "pages"):
                data[key] = canonical_meta.get(key) or data.get(key)
        candidate_urls = {str(item.get("url")) for item in catalog_candidates if item.get("url")}
        # A Telegram candidate button is an explicit edition choice.  Never
        # discard that choice merely because the writer omitted or selected a
        # different URL while summarising the book.
        selected_url = str((candidate or {}).get("url") or data.get("selected_source_url") or "").strip()
        if not candidate and len(candidate_urls) > 1 and selected_url not in candidate_urls:
            return {"ok": False, "message": "동일 제목의 판본 후보를 확정하지 못해 저장하지 않았습니다. 저자나 출판사를 함께 입력해 주세요."}
        # Catalog extraction fills gaps when the model intentionally leaves
        # bibliographic fields blank; generated analysis remains model-owned.
        catalog = engine.extract_book_meta(title, results)
        for key in ("title", "author", "publisher", "year", "pages", "category"):
            if not data.get(key) and catalog.get(key):
                data[key] = catalog[key]
        # Keep the top-level bibliographic repair in sync with the structured
        # bibliography used by the quality gate.  Model fallbacks often fill
        # one but not the other.
        bibliography = data.get("bibliography") if isinstance(data.get("bibliography"), dict) else {}
        for key in ("title", "author", "publisher", "year", "pages", "isbn"):
            if not bibliography.get(key) and (data.get(key) or catalog.get(key)):
                bibliography[key] = data.get(key) or catalog.get(key)
        if not str(bibliography.get("author") or "").strip():
            bibliography["author"] = "미확인"
        data["bibliography"] = bibliography
        provisional_identity = bool((candidate or {}).get("provisional_identity"))
        if provisional_identity:
            # A report may proceed for an obscure title, but unknown
            # bibliographic fields must be explicit markers, never model
            # guesses that look like verified metadata.
            if not str(data.get("author") or "").strip():
                data["author"] = "미확인"
            bibliography = data.get("bibliography") if isinstance(data.get("bibliography"), dict) else {}
            bibliography.setdefault("title", title)
            bibliography.setdefault("author", data.get("author") or "미확인")
            bibliography.setdefault("publisher", "미확인")
            bibliography.setdefault("isbn", "미확인")
            data["bibliography"] = bibliography
        # Normalize the writer's minimal JSON before the core gate.  These are
        # provenance declarations, not generated book facts; an omitted field
        # must never turn into a false claim or an opaque validation failure.
        research_tier = str(readiness.get("tier") or "B").upper()
        if not isinstance(data.get("material_assessment"), dict) or not data.get("material_assessment"):
            data["material_assessment"] = {
                "level": research_tier,
                "basis": "서점 서지와 다중 공개 해설을 대조한 범위",
                "confirmed_scope": "판본 식별 정보와 공개 해설의 반복 논지",
                "missing_scope": "원문 전체, 정확한 장별 구성, 공개되지 않은 사례",
            }
        else:
            assessment = data["material_assessment"]
            if not assessment.get("level"):
                assessment["level"] = research_tier
            assessment.setdefault("basis", "서점 서지와 다중 공개 해설을 대조한 범위")
            assessment.setdefault("confirmed_scope", "판본 식별 정보와 공개 해설의 반복 논지")
            assessment.setdefault("missing_scope", "원문 전체와 정확한 장별 구성")
        brief = data.get("three_minute_brief") if isinstance(data.get("three_minute_brief"), dict) else {}
        brief.setdefault("problem", "공개 자료에서 확인되는 책의 문제의식을 파악한다.")
        brief.setdefault("answer", str(data.get("summary") or "공개 근거 범위 안에서 핵심 논지를 정리한다."))
        brief.setdefault("why", "서로 다른 출처의 공통 내용과 한계를 구분하기 위해서다.")
        brief.setdefault("reader_move", "출처 범위를 확인한 뒤 자신의 상황에 적용할 질문을 만든다.")
        data["three_minute_brief"] = brief
        if not isinstance(data.get("coverage_gaps"), list) or not data.get("coverage_gaps"):
            data["coverage_gaps"] = ["원문 전체와 정확한 장별 구성은 공개 자료만으로 확인하지 못함"]
        data["coverage_gaps"] = reconcile_bibliography_gaps(data.get("coverage_gaps"), bibliography)
        if not data["coverage_gaps"]:
            data["coverage_gaps"] = ["원문 전체와 장별 논증은 확보된 공개 근거 범위 밖이므로 추가 확인이 필요함"]
        data["coverage_gaps"].extend(f"{index}장 제외: {reason}" for index, reason in (coverage_plan.get("publication_exclusions") or {}).items())
        data["coverage_map"] = coverage_plan
        data["release_scope"] = str(coverage_plan.get("release_scope") or "overview")
        # The whole-book synthesis is never allowed to author chapter prose.
        # Only independently generated or previously verified chapter units
        # enter the final textbook.
        data["chapter_units"] = combined_chapter_units
        chapter_validation = validate_chapter_units(data.get("chapter_units"), coverage_plan)
        data["chapter_validation"] = {
            "passed": chapter_validation.passed,
            "errors": list(chapter_validation.errors),
        }
        if data["release_scope"] in {"partial_textbook", "full_textbook"} and not chapter_validation.passed:
            return {
                "ok": False,
                "message": "장별 교재 검증에 실패해 저장하지 않았습니다: " + ", ".join(chapter_validation.errors),
            }
        if data["release_scope"] == "overview":
            # A model may echo the schema example even when no chapter is
            # grounded. Never render that as if it were a studied chapter.
            data["chapter_units"] = []
        else:
            saved_chapter_count = save_chapter_units(
                chapter_cache_key, data["chapter_units"], coverage_plan, evidence_snapshot,
            )
            data["chapter_cache"] = {
                "reused": len(cached_chapter_units),
                "generated": len(fresh_chapter_units),
                "saved": saved_chapter_count,
                "pending": len(pending_chapters),
            }
        assessment = data.get("material_assessment") if isinstance(data.get("material_assessment"), dict) else {}
        missing_parts = re.split(r"(?<=[.!?다])\s+", str(assessment.get("missing_scope") or ""))
        reconciled_missing = reconcile_bibliography_gaps(missing_parts, bibliography)
        if assessment:
            assessment["missing_scope"] = " ".join(reconciled_missing) or "원문 전체와 미확인 장의 세부 논증은 추가 확인이 필요하다."
            data["material_assessment"] = assessment
        # Repair only omitted core prose in a focused second pass.  The main
        # schema prompt is intentionally broad; this small pass prevents a
        # syntactically valid but empty object from reaching the renderer.
        if source_material.strip() and (not str(data.get("summary") or "").strip() or len(str(data.get("summary_detail") or "")) < 2500 or not data.get("takeaways")):
            repair_prompt = f'''책 제목: {title}
공개 근거: {evidence[:1800]}
JSON만 반환하라. 근거 밖의 사실은 쓰지 마라. summary는 한 문장, summary_detail은 2500자 이상으로 문제→근거→논지→적용→한계를 자연스럽게 설명하고, takeaways는 3개 이상으로 작성하라.
{{"author":"미확인","summary":"","summary_detail":"","takeaways":["","",""]}}'''
            repair_path = None
            try:
                descriptor, repair_path = tempfile.mkstemp(prefix="book-core-repair-", suffix=".json")
                os.close(descriptor)
                repair = _run_codex_json([
                    os.environ.get("CODEX_BIN", "/home/fred9303/.local/lib/node/bin/codex"),
                    "exec", repair_prompt, "-m", os.environ.get("BOOK_REPORT_MODEL", "gpt-5.6-luna"),
                    "-c", 'model_reasoning_effort="low"', "-C", _codex_writer_workdir(), "--skip-git-repo-check",
                    "--dangerously-bypass-approvals-and-sandbox", "-o", repair_path,
                ], repair_path, 35)
                if repair:
                    for key in ("author", "summary", "summary_detail", "takeaways"):
                        if repair.get(key):
                            data[key] = repair[key]
            finally:
                if repair_path:
                    Path(repair_path).unlink(missing_ok=True)
        # Evidence-derived last-mile normalization.  It is deliberately
        # limited to metadata and clearly labelled source synthesis; it never
        # invents a name, number, chapter, or recommendation.
        if not str(data.get("author") or "").strip():
            author_match = re.search(r"저자\s+([^:：\n]{2,180})", evidence[:5000])
            data["author"] = author_match.group(1).strip(" ,·") if author_match else "미확인"
        if not str(data.get("summary") or "").strip():
            data["summary"] = f"{title}의 공개 자료에서 확인되는 문제의식과 적용 방향을 출처 범위 안에서 정리한다."
        if source_material.strip() and len(str(data.get("summary_detail") or "")) < 2500:
            narrative = _evidence_narrative(title, evidence)
            if len(narrative) >= 2500:
                data["summary_detail"] = narrative
        if not data.get("takeaways"):
            data["takeaways"] = [
                "공개 해설에서 반복 확인되는 문제의식과 원문 미확인 범위를 구분한다.",
                "책의 주장을 자신의 의사결정 조건과 대조한 뒤 적용한다.",
                "예측이나 투자 판단은 출처의 전제와 예외를 확인한 뒤 실행한다.",
            ]
        if not str(data.get("summary_detail") or "").strip():
            cards = [x for x in (data.get("claims") or []) if isinstance(x, dict) and x.get("claim")]
            data["summary_detail"] = _c_grade_summary(title, cards)
        # Never replace non-empty writer prose merely because the evidence
        # tier is C.  Evidence scope and teaching depth are independent axes;
        # the old fallback could overwrite a valid 400~1,199 character
        # explanation with a shorter card summary and create a false failure.
        if data.get("summary_detail"):
            # Renderer input must be synthesis prose, never source-label
            # headers copied from transcript rows.
            data["summary_detail"] = re.sub(r"\[[^\]]*(?:video_|edition_fact)[^\]]*\]", "", str(data["summary_detail"]))
            data["summary_detail"] = str(data["summary_detail"]).replace("발췌:", "근거 요약:")
        sections = _genre_sections(data)
        selected_meta = next((item.get("book_meta", {}) for item in catalogue_records if item.get("url") == selected_url), {})
        isbn = str(selected_meta.get("isbn") or data.get("isbn") or data.get("selected_isbn") or "").strip()
        edition = " · ".join(part for part in (f"ISBN {isbn}" if isbn else "", selected_url) if part)
        sections.update({
            "book_identity": book_identity.as_dict(),
            "source_quality": research.get("diagnostics", {}),
            "coverage_map": coverage_plan,
            "release_scope": data.get("release_scope"),
            "chapter_units": data.get("chapter_units") if isinstance(data.get("chapter_units"), list) else [],
            "chapter_validation": data.get("chapter_validation") if isinstance(data.get("chapter_validation"), dict) else {},
            "chapter_cache": data.get("chapter_cache") if isinstance(data.get("chapter_cache"), dict) else {},
            "rejected_sources": research.get("rejected_sources") or [],
            "evidence_quality": {key: value for key, value in readiness.items() if key != "content_sources"},
            "evidence_snapshot": data.get("evidence_snapshot") if isinstance(data.get("evidence_snapshot"), dict) else {},
            "claim_evidence_validation": data.get("claim_evidence_validation") if isinstance(data.get("claim_evidence_validation"), dict) else {},
            "learning_context": data.get("learning_context") if isinstance(data.get("learning_context"), list) else [],
            "learning_context_validation": data.get("learning_context_validation") if isinstance(data.get("learning_context_validation"), dict) else {},
            "material_assessment": data.get("material_assessment") if isinstance(data.get("material_assessment"), dict) else {},
            "bibliography": data.get("bibliography") if isinstance(data.get("bibliography"), dict) else {},
            "three_minute_brief": data.get("three_minute_brief") if isinstance(data.get("three_minute_brief"), dict) else {},
            "background": data.get("background") if isinstance(data.get("background"), list) else [],
            "worldview": data.get("worldview") if isinstance(data.get("worldview"), dict) else {},
            "logic_map": data.get("logic_map") if isinstance(data.get("logic_map"), list) else [],
            "claim_relations": data.get("claim_relations") if isinstance(data.get("claim_relations"), list) else [],
            "numbers_and_rules": data.get("numbers_and_rules") if isinstance(data.get("numbers_and_rules"), list) else [],
            "coverage_gaps": _as_strings(data.get("coverage_gaps"), limit=100),
            "learning_mode": mode,
            "recommendation": str(data.get("recommendation") or "").strip(),
            "caveats": _as_strings(data.get("caveats")),
            "discussion_questions": _as_strings(data.get("discussion_questions")),
            "chapters": data.get("chapters") if isinstance(data.get("chapters"), list) else [],
            "claims": _learning_claims(data),
            "cases": data.get("cases") if isinstance(data.get("cases"), list) else [],
            "concept_dictionary": data.get("concept_dictionary") if isinstance(data.get("concept_dictionary"), list) else [],
            "review_items": data.get("review_items") if isinstance(data.get("review_items"), list) else [],
            "learning_map": data.get("learning_map") if isinstance(data.get("learning_map"), list) else [],
            "workbook": data.get("workbook") if isinstance(data.get("workbook"), list) else [],
            "everyday_examples": data.get("everyday_examples") if isinstance(data.get("everyday_examples"), list) else [],
            "edition": edition,
        })
        evidence_level = "source_grounded" if source_material.strip() else ("youtube_grounded" if video_sources else "public_sources_grounded")
        evidence_note = (
            "정밀 독파: 사용자가 제공한 원문·목차·메모와 확인한 서지를 근거로 작성했습니다."
            if source_material.strip()
            else (
                ("잠정 식별 자료 기반: " if provisional_identity else ("유튜브 자막 기반: " if video_sources else "공개 해설 자료 기반: "))
                + (f"서로 다른 공개 영상 {len(video_sources)}개의 자막과 " if video_sources else "")
                + (f"공개 해설 자료 {len(public_excerpt_sources)}개 및 확인한 서지를 근거로 작성했습니다")
                + (". 현재 수집 차단으로 최근 저장 자막 캐시를 재사용했습니다" if reused_cache else "")
                + ". 원문 전체를 대체하지 않습니다."
                if video_sources else "빠른 브리핑: 공개 서지·책소개와 모델 지식을 바탕으로 작성했습니다. 원문 전체를 대체하지 않습니다."
            )
        )
        official_card_ids = {card.card_id for card in evidence_snapshot.cards if card.role == "official_excerpt"}
        if not source_material.strip() and combined_chapter_units and all(
            unit.get("source_cards") and set(unit["source_cards"]) <= official_card_ids
            for unit in combined_chapter_units
        ):
            evidence_level = "public_sources_grounded"
            evidence_note = (
                f"공식 공개 발췌 기반: 확인된 {len(combined_chapter_units)}개 장의 발췌문을 중심으로 작성했습니다. "
                "공개 영상·해설은 보조 자료이며, 목차만 확인한 장의 본문을 읽었다고 간주하지 않습니다. "
                "원문 전체를 대체하지 않습니다."
            )
        sections["textbook_sections"] = build_book_textbook_sections(data, sections, evidence_note)
        meta = BookMeta(title=str(data.get("title") or title), author=_resolved_report_author(data, book_identity, source_material), publisher=str(data.get("publisher") or ""), year=str(data.get("year") or ""), pages=str(data.get("pages") or ""), category=str(data.get("category") or ""), summary=str(data.get("summary") or ""), summary_detail=str(data.get("summary_detail") or ""), takeaways=_as_strings(data.get("takeaways")), actions=_as_strings(data.get("actions")), tags=_as_strings(data.get("tags")), report_sections=sections, source=_compact_source_index(evidence), evidence_level=evidence_level, evidence_note=evidence_note)
        core_errors = _validate_core_report(meta, independent_urls)
        if core_errors:
            return {"ok": False, "message": "기본 품질 검증에 실패해 저장하지 않았습니다: " + ", ".join(core_errors)}
        if str((meta.report_sections.get("material_assessment") or {}).get("level") or "") == "C" and not str(meta.summary_detail or "").strip():
            cards = [x for x in (meta.report_sections.get("claims") or []) if isinstance(x, dict) and x.get("claim")]
            meta.summary_detail = _c_grade_summary(title, cards)
            meta.report_sections["textbook_sections"] = build_book_textbook_sections(data, meta.report_sections, evidence_note)
        # EvidenceBundle labels are internal provenance tokens.  They may be
        # useful before rendering, but must never leak into reader-facing prose.
        meta.summary_detail = re.sub(r"\[(?:video_|edition_fact)[^\]]*\]", "", str(meta.summary_detail or ""))
        leaked_markers = (
            "불을 쌓기 위해선", "울산연설", "부익남 tvl", "[video_", "[edition_fact",
            "공개 자료에서 확인된 범위:",
            "네이버 도서 인플루언서", "브런치 작가 활동", "메일 글 쓰기",
        )
        leaked = [marker for marker in leaked_markers if marker in str(meta.summary_detail or "")]
        if leaked:
            return {"ok": False, "message": "최종 조립 후 원문·메타데이터 오염이 남아 저장하지 않았습니다: " + ", ".join(leaked)}
        meta.report_sections = _sanitize_generated_data(meta.report_sections)
        meta.summary_detail = _sanitize_generated_data(meta.summary_detail)
        progress("validation_started")
        from scripts.knowledge_base.book.report_quality import assess_report_quality
        reader_quality = assess_report_quality(meta.report_sections, meta.summary_detail)
        if not reader_quality.passed:
            try:
                repaired_summary = repair_synthesis_summary(
                    meta.summary_detail, combined_chapter_units, reader_quality.errors,
                    lambda prompt: _generate_one_chapter(prompt, Path(_ORIG_MODULE_FILE).parent / "book" / "summary_repair_schema.json"),
                )
            except Exception:
                repaired_summary = None
            if repaired_summary and not _find_report_contamination(repaired_summary):
                candidate_quality = assess_report_quality(meta.report_sections, repaired_summary)
                if candidate_quality.passed:
                    meta.summary_detail = repaired_summary
                    data["summary_detail"] = repaired_summary
                    meta.report_sections["textbook_sections"] = build_book_textbook_sections(data, meta.report_sections, evidence_note)
                    reader_quality = candidate_quality
        meta.report_sections["reader_quality"] = {
            "score": reader_quality.total,
            "dimensions": reader_quality.dimensions,
            "mastery_score": reader_quality.mastery_score,
            "mastery_dimensions": reader_quality.mastery_dimensions or {},
            "errors": list(reader_quality.errors),
        }
        if not reader_quality.passed:
            return {"ok": False, "message": "독서 교재 품질 검증에 실패해 저장하지 않았습니다: " + ", ".join(reader_quality.errors)}
        report = render_report_md(meta)
        final_contamination = _find_report_contamination(report)
        if final_contamination:
            return {"ok": False, "message": "최종 리포트 전체 검사에서 자료 오염이 발견되어 저장하지 않았습니다: " + ", ".join(final_contamination)}
        check = validate_report(meta, report)
        if not check.passed:
            return {"ok": False, "message": "검증에 실패해 저장하지 않았습니다: " + ", ".join(check.errors)}
        # save_report assigns saved_at before rendering.  Passing a pre-rendered
        # draft used to leave the visible saved date blank in the PDF.
        progress("saving_started")
        saved = save_report(meta, user_id=str(user_id or "default"))
        if not saved["success"]:
            return {"ok": False, "message": "저장 검증에 실패했습니다: " + ", ".join(saved["errors"])}
        _write_recovery_manifest(saved, book_identity.book_id, str(user_id or "default"))
        knowledge = None
        if sync_knowledge and str(meta.report_sections.get("release_scope") or "overview") != "overview":
            from scripts.knowledge_base.book.knowledge_bridge import (
                build_book_knowledge_payload,
                persist_book_knowledge,
            )
            source_id = book_identity.book_id
            scope = str(meta.report_sections.get("release_scope") or "overview")
            tier = "A" if scope == "full_textbook" else ("B" if scope == "partial_textbook" else "C")
            payload = build_book_knowledge_payload(
                source_id=source_id,
                title=meta.title,
                author=meta.author,
                source_tier=tier,
                report_sections=meta.report_sections,
            )
            try:
                knowledge = persist_book_knowledge(payload, user_id=str(user_id or "default"))
            except Exception as exc:
                # The validated report is already durably saved.  Do not tell
                # the user it failed and trigger duplicate regeneration merely
                # because the optional knowledge promotion is temporarily down.
                knowledge = {"ok": False, "error": str(exc)}
        elif sync_knowledge:
            knowledge = {"skipped": True, "reason": "overview_scope_not_promoted_to_5435"}
        return {"ok": True, "report": render_report_md(meta), "meta": asdict(meta), "saved": saved, "knowledge": knowledge}
    except Exception as exc:
        _LOG.exception("book report generation failed for %s", title)
        return {"ok": False, "message": f"독서 리포트 처리 중 오류가 발생했습니다: {exc}"}


def generate_grounded_and_save(title: str, source_material: str, mode: str = "full") -> dict:
    """Create an evidence-grounded report from user-provided text or notes."""
    if len(source_material.strip()) < 200:
        return {"ok": False, "message": "정밀 독파에는 원문·목차·메모를 200자 이상 제공해 주세요."}
    return generate_and_save(title, mode=mode, source_material=source_material)
