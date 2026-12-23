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


def _save_catalogue_starter_guide(title: str, candidate: dict, book_identity, user_id: str) -> dict:
    """Persist a bounded reading starter for an edition-confirmed book."""
    record = candidate.get("book_meta") if isinstance(candidate.get("book_meta"), dict) else {}
    author = str(record.get("author") or candidate.get("author") or "").strip()
    publisher = str(record.get("publisher") or candidate.get("publisher") or "").strip()
    year = str(record.get("year") or candidate.get("year") or "").strip()
    isbn = str(record.get("isbn") or getattr(book_identity, "isbn", "") or "").strip()
    source_url = str(candidate.get("url") or "").strip()
    if not author or not source_url or not any((publisher, year, isbn)):
        return {"ok": False, "needs_material": True,
                "message": "판본의 저자·출판 정보가 충분하지 않아 입문 가이드도 저장하지 않았습니다. 정확한 판본을 선택해 주세요."}
    description = re.sub(r"\s+", " ", str(record.get("description") or candidate.get("description") or candidate.get("snippet") or "")).strip()
    edition_line = " · ".join(part for part in (author, publisher, year, f"ISBN {isbn}" if isbn else "") if part)
    detail = (
        f"이 자료는 {edition_line}으로 식별된 판본의 입문 가이드입니다. 공개 서지와 소개 범위만 확인했으므로, "
        "책의 전체 줄거리·논지·장별 구성은 요약하거나 단정하지 않습니다. 먼저 책을 읽을 목적을 한 문장으로 적고, "
        "읽는 동안 인상 깊은 대목과 의문을 각각 기록해 보세요. 이후 본문 발췌나 독서 메모를 보태면 확인된 장만 "
        "심층 학습 단원으로 확장합니다."
    )
    if description:
        detail += " 공개 소개에는 다음과 같은 안내가 있으나, 이는 책 전체를 대신하지 않습니다: " + description[:360]
    sections = {
        "guide_kind": "catalogue_starter", "release_scope": "overview", "learning_mode": "quick",
        "book_identity": book_identity.as_dict(),
        "bibliography": {"title": title, "author": author, "publisher": publisher, "year": year, "isbn": isbn},
        "material_assessment": {"level": "D", "basis": "선택 판본의 공개 서지·소개", "confirmed_scope": "판본 식별 정보와 공개 소개", "missing_scope": "원문 전체, 정확한 장별 구성, 저자의 세부 논증과 사례"},
        "evidence_quality": {"ready": False, "starter_ready": True, "tier": "D"},
        "coverage_map": {"release_scope": "overview", "toc_confirmed": False, "chapters": []},
        "coverage_gaps": ["원문 전체와 장별 구성은 확인하지 않았음", "공개 소개만으로 책의 주장이나 결말을 단정하지 않음"],
        "three_minute_brief": {"problem": "이 판본을 왜 읽을지 먼저 정한다.", "answer": "읽기 목적과 확인할 질문을 만든 뒤 원문에서 답을 찾는다.", "why": "공개 소개만으로 내용을 지어내지 않고 실제 독서로 이해를 쌓기 위해서다.", "reader_move": "읽기 전 질문 하나와 읽은 뒤 확인할 근거 하나를 적는다."},
        "claims": [{"claim": f"선택한 판본은 {author}의 {title}이다.", "reason": "선택한 서점·도서관 판본 정보에서 제목과 저자를 확인했다.", "evidence": edition_line, "sources": [source_url], "limit": "이 정보는 판본 식별용이며 책 전체 내용의 근거가 아니다."}],
        "logic_map": [{"what": "읽는 목적 정하기", "takeaway": "이번 독서에서 확인할 질문을 한 문장으로 정한다."}, {"what": "원문으로 확인하기", "takeaway": "소개문 대신 실제 문장과 장면에서 답을 찾는다."}],
        "learning_context": [{"kind": "educational_explanation", "explanation": "입문 단계에서는 책의 내용을 외워 요약하기보다, 무엇을 확인할지 정하고 원문에서 근거를 표시하는 방식이 가장 안전합니다."}],
        "review_items": [{"question": "이 책을 읽으며 확인할 나만의 질문은 무엇인가?", "answer": "읽기 전에 질문을 적고, 원문에서 근거가 되는 문장을 찾아 답을 갱신한다."}],
        "takeaways": ["판본 정보와 실제 책 내용은 구분해서 확인한다.", "공개 소개는 출발점일 뿐 원문 독서를 대신하지 않는다."],
        "actions": ["읽기 전 질문 하나를 적고, 인상 깊은 문장과 의문을 함께 기록한다."], "tags": ["입문 가이드", "판본 확인", "원문 필요"],
    }
    meta = BookMeta(title=title, author=author, publisher=publisher, year=year,
        summary=f"『{title}』을 읽기 전에 선택한 판본과 확인 가능한 범위를 정리한 입문 학습 가이드입니다.", summary_detail=detail,
        takeaways=sections["takeaways"], actions=sections["actions"], tags=sections["tags"], report_sections=sections,
        source=f"선택 판본 정보\n{source_url}", evidence_level="catalogue_starter",
        evidence_note="공개 서지·소개만 확인한 입문 학습 가이드입니다. 원문 전체나 장별 내용을 요약하지 않습니다.")
    from scripts.knowledge_base.book.report_quality import assess_report_quality
    quality = assess_report_quality(sections, detail)
    sections["reader_quality"] = {"score": quality.total, "dimensions": quality.dimensions, "errors": list(quality.errors)}
    report = render_report_md(meta)
    if not quality.passed:
        return {"ok": False, "message": "입문 가이드 품질 검증에 실패했습니다: " + ", ".join(quality.errors)}
    check = validate_report(meta, report)
    if not check.passed:
        return {"ok": False, "message": "입문 가이드 검증에 실패했습니다: " + ", ".join(check.errors)}
    saved = save_report(meta, user_id=str(user_id or "default"))
    if not saved.get("success"):
        return {"ok": False, "message": "입문 가이드 저장에 실패했습니다: " + ", ".join(saved.get("errors") or [])}
    _write_recovery_manifest(saved, book_identity.book_id, str(user_id or "default"))
    return {"ok": True, "report": render_report_md(meta), "meta": asdict(meta), "saved": saved,
            "knowledge": {"skipped": True, "reason": "overview_scope_not_promoted_to_5435"}}


def _resolved_report_author(data: dict, book_identity, source_material: str) -> str:
    """Keep locally supplied material usable without inventing an author."""
    author = str(data.get("author") or "").strip()
    if author:
        return author
    if source_material.strip() and str(getattr(book_identity, "edition_url", "")).startswith("book-source://"):
        return "저자 미상"
    return ""


def _write_recovery_manifest(saved: dict, source_id: str, user_id: str) -> None:
    folder = Path(saved["local_path"])
    files = {"meta": folder / "메타.json", "markdown": folder / "리포트.md", "pdf": Path(saved["pdf_path"])}
    manifest = {"version": 1, "source_id": source_id, "user_id": user_id,
                "files": {kind: {"name": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()} for kind, path in files.items()}}
    temporary = folder / "recovery.json.tmp"
    temporary.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    temporary.replace(folder / "recovery.json")


def inspect_saved_report(local_path: str, user_id: str) -> dict:
    """Read-only canonical ownership, integrity and scope verification."""
    try:
        folder = Path(local_path).resolve()
        if not folder.is_relative_to(LOCAL_BASE.resolve()) or folder == LOCAL_BASE.resolve():
            raise ValueError("저장된 독서 교재 경로가 아닙니다")
        manifest = json.loads((folder / "recovery.json").read_text(encoding="utf-8"))
        if manifest.get("user_id") != str(user_id):
            raise ValueError("요청 사용자와 저장본 소유자가 다릅니다")
        paths = {}
        for kind in ("meta", "markdown", "pdf"):
            item = manifest["files"][kind]
            path = (folder / item["name"]).resolve()
            if path.parent != folder or not path.is_file() or not path.stat().st_size:
                raise ValueError("교재 파일이 누락됐습니다")
            if hashlib.sha256(path.read_bytes()).hexdigest() != item["sha256"]:
                raise ValueError("검증 이후 교재 파일이 변경됐습니다")
            paths[kind] = path
        meta = json.loads(paths["meta"].read_text(encoding="utf-8"))
        sections = meta.get("report_sections") or {}
        scope = sections.get("release_scope")
        if scope not in {"overview", "partial_textbook", "full_textbook"}:
            raise ValueError("검증된 독서 자료가 아닙니다")
        return {"ok": True, "source_id": manifest["source_id"],
                "report": paths["markdown"].read_text(encoding="utf-8"), "meta": meta,
                "saved": {"success": True, "local_path": str(folder),
                          "pdf_path": str(paths["pdf"]), "markdown_path": str(paths["markdown"])}}
    except Exception as exc:
        return {"ok": False, "error_code": "BOOK_ARTIFACT_INVALID",
                "message": f"저장본을 확인하지 못했습니다: {exc}"}


def recover_saved_report(local_path: str, user_id: str) -> dict:
    """Resume persistence only after the shared read-only artifact check."""
    result = inspect_saved_report(local_path, user_id)
    if not result["ok"]:
        return {**result, "error_code": "BOOK_RECOVERY_FAILED"}
    try:
        meta = result["meta"]
        sections = meta.get("report_sections") or {}
        scope = sections.get("release_scope")
        from scripts.knowledge_base.book.knowledge_bridge import build_book_knowledge_payload, persist_book_knowledge
        payload = build_book_knowledge_payload(source_id=result["source_id"], title=meta["title"], author=meta.get("author", ""), source_tier="A" if scope == "full_textbook" else "B", report_sections=sections)
        try:
            knowledge = persist_book_knowledge(payload, user_id=str(user_id))
        except Exception as exc:
            knowledge = {"ok": False, "error": str(exc)}
        return {**result, "knowledge": knowledge}
    except Exception as exc:
        return {"ok": False, "error_code": "BOOK_RECOVERY_FAILED", "message": f"저장본 복구를 완료하지 못했습니다: {exc}"}


def load_saved_report_result(title: str) -> dict:
    """Return a previously validated artifact for a follower of the same request."""
    matches = []
    for folder in LOCAL_BASE.iterdir() if LOCAL_BASE.exists() else []:
        meta_path, report_path = folder / "메타.json", folder / "리포트.md"
        if not (meta_path.is_file() and report_path.is_file()):
            continue
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if str(meta.get("title") or "") == title:
                matches.append((str(meta.get("saved_at") or ""), folder, meta, report_path.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            continue
    if not matches:
        return {"ok": False, "message": "공유된 리포트 저장물을 찾지 못했습니다."}
    _, folder, meta, report = sorted(matches, key=lambda item: item[0])[-1]
    pdf_path = folder / "독서리포트.pdf"
    if not pdf_path.is_file():
        return {"ok": False, "message": "공유된 리포트 PDF를 찾지 못했습니다."}
    return {"ok": True, "report": report, "meta": meta,
            "saved": {"local_path": str(folder), "pdf_path": str(pdf_path)}}


def _hydrate_legacy_chapter_cache(book_key: str, coverage: dict, snapshot: EvidenceSnapshot) -> int:
    """Upgrade pre-manifest chapter cache entries from a validated saved report.

    This is deliberately local-only: a stale cache must never trigger paid
    chapter writing merely because public search cards were renumbered.  The
    old report must have passed its chapter gate and retain its evidence
    manifest; otherwise nothing is reused.
    """
    candidates: list[tuple[str, dict]] = []
    for folder in LOCAL_BASE.iterdir() if LOCAL_BASE.exists() else []:
        meta_path = folder / "메타.json"
        if not meta_path.is_file():
            continue
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        sections = meta.get("report_sections") if isinstance(meta.get("report_sections"), dict) else {}
        identity = sections.get("book_identity") if isinstance(sections.get("book_identity"), dict) else {}
        validation = sections.get("chapter_validation") if isinstance(sections.get("chapter_validation"), dict) else {}
        if identity.get("book_id") != book_key or not validation.get("passed"):
            continue
        if not isinstance(sections.get("chapter_units"), list) or not isinstance(sections.get("coverage_map"), dict):
            continue
        manifest = sections.get("evidence_snapshot")
        if not isinstance(manifest, dict) or not isinstance(manifest.get("cards"), list):
            continue
        # Revalidate the historical content before trusting an old success bit.
        if not validate_chapter_units(sections["chapter_units"], sections["coverage_map"]).passed:
            continue
        candidates.append((str(meta.get("saved_at") or meta.get("created_at") or ""), sections))
    for _, sections in sorted(candidates, key=lambda item: item[0], reverse=True):
        rebound = rebind_verified_public_units(
            sections["chapter_units"], sections["coverage_map"], sections["evidence_snapshot"], coverage, snapshot,
        )
        if rebound:
            return save_chapter_units(book_key, rebound, coverage, snapshot)
    return 0


def library(keyword: str = "") -> list[dict]:
    rows = []
    if not LOCAL_BASE.exists(): return rows
    for folder in LOCAL_BASE.iterdir():
        try:
            meta = json.loads((folder / "메타.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError): continue
        pdf_files = list(folder.glob("*.pdf"))
        row = {
            "title": str(meta.get("title", "")),
            "author": str(meta.get("author", "")),
            "book_id": str((((meta.get("report_sections") or {}).get("book_identity") or {}).get("book_id") or "")),
            "saved_at": str(meta.get("saved_at") or meta.get("created_at") or ""),
            "pdf_path": str(pdf_files[0]) if pdf_files else "",
            "folder": str(folder),
            "owner_key": str(((meta.get("report_sections") or {}).get("publication") or {}).get("owner_key") or ""),
            "published_at": str(((meta.get("report_sections") or {}).get("publication") or {}).get("created_at") or ""),
        }
        if not keyword or keyword.casefold() in (row["title"] + " " + row["author"]).casefold(): rows.append(row)
    newest: dict[str, dict] = {}
    for row in sorted(rows, key=lambda r: r.get("published_at") or r["saved_at"], reverse=True):
        fallback = re.sub(r"[^0-9a-z가-힣]", "", (row["title"] + "|" + row["author"]).casefold())
        identity = (row.get("owner_key", ""), row["book_id"] or fallback)
        newest.setdefault(identity, row)
    return list(newest.values())
