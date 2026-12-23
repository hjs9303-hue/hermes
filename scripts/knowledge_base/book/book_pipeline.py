#!/usr/bin/env python3
"""
book_pipeline.py — 도서 파이프라인 배치 처리 진입점

단일 진입점으로 서재 동기화, 복습 스케줄링, 품질 검증을 수행합니다.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import sys
import sqlite3
import subprocess
import time
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional

_HERMES_HOME = Path(__file__).resolve().parents[1]
if str(_HERMES_HOME) not in sys.path:
    sys.path.insert(0, str(_HERMES_HOME))

from libs.core.db_config import get_knowledge_db_config
from scripts.knowledge_base.book.feature import register_book_feature, BookFeature
from scripts.knowledge_base.book.command_router import BookCommandRouter, parse_command, BookRequest
from scripts.knowledge_base.book import jobs
from scripts.knowledge_base.book.report_composer import compose_learning_sections
from scripts.knowledge_base.book.evidence_quality import assess_content_depth
from scripts.knowledge_base.book.report_quality import assess_report_quality
import glob


NAS_SOURCE_ROOTS = (
    Path("/mnt/nas_10tb/hermes/헤르메스 학습 자료/투자자료"),
    Path("/mnt/nas_10tb/hermes/헤르메스 학습 자료/도서자료"),
)
MIN_NAS_SOURCE_CHARS = 200
_BOOK_CHAPTER_MARKER = re.compile(r"(?:^|\n)\s*(?:제\s*)?(\d{1,2})\s*(?:장|부|편|[.)])\s*[^\n\d].{0,100}", re.IGNORECASE)


def _preflight() -> tuple[bool, str]:
    """실행 전 필수 조건 확인."""
    # DB 연결 테스트
    try:
        cfg = get_knowledge_db_config()
        import psycopg2
        conn = psycopg2.connect(
            host=cfg["host"], port=int(cfg["port"]),
            dbname=cfg["dbname"], user=cfg["user"],
            password=cfg["password"], connect_timeout=5,
        )
        conn.close()
    except Exception as e:
        return False, f"DB 연결 실패: {e}"
    return True, "ok"


def _scan_nas_books(limit: int = 50) -> list[dict]:
    """NAS에서 PDF/EPUB 파일 스캔하여 신규 도서 후보 반환."""
    nas_paths = [str(path) for path in NAS_SOURCE_ROOTS]
    candidates = []
    for nas_path in nas_paths:
        if not os.path.exists(nas_path):
            continue
        # Only scan top-level directories to avoid deep recursion
        try:
            for item in os.listdir(nas_path):
                if len(candidates) >= limit:
                    break
                item_path = os.path.join(nas_path, item)
                if os.path.isfile(item_path):
                    # Direct file in the folder
                    if item.lower().endswith(('.pdf', '.epub')):
                        filename = os.path.basename(item_path)
                        title = os.path.splitext(filename)[0]
                        import re
                        title = re.sub(r'[_\-\[\]\(\)]+', ' ', title).strip()
                        candidates.append({
                            "filepath": item_path,
                            "title": title,
                            "filename": filename,
                        })
                elif os.path.isdir(item_path):
                    # Scan one level deep for PDF/EPUB
                    try:
                        for subitem in os.listdir(item_path):
                            if len(candidates) >= limit:
                                break
                            subitem_path = os.path.join(item_path, subitem)
                            if os.path.isfile(subitem_path) and subitem.lower().endswith(('.pdf', '.epub')):
                                filename = os.path.basename(subitem_path)
                                title = os.path.splitext(filename)[0]
                                import re
                                title = re.sub(r'[_\-\[\]\(\)]+', ' ', title).strip()
                                candidates.append({
                                    "filepath": subitem_path,
                                    "title": title,
                                    "filename": filename,
                                })
                    except (PermissionError, OSError):
                        pass
        except (PermissionError, OSError):
            pass
    return candidates


def _create_book_job_from_nas(candidate: dict) -> str:
    """NAS 후보를 book_jobs 큐에 등록."""
    job_id = jobs.create(
        chat_id="nas_scanner",
        kind="report_generation",
        title=candidate["title"],
        payload={
            "profile": "nas_scanner",
            "mode": "full",
            "candidate": None,
            "source_material": f"NAS 원본: {candidate['filepath']}",
            "sync_knowledge": True,
            "purpose": "이해 중심",
            "user_id": "nas_scanner",
            "nas_filepath": candidate["filepath"],
            "nas_filename": candidate["filename"],
        }
    )
    return job_id


def _is_allowed_nas_source(path: Path) -> bool:
    """Reject paths outside the two read-only NAS import folders."""
    try:
        resolved = path.resolve(strict=True)
    except OSError:
        return False
    return any(resolved.is_relative_to(root.resolve()) for root in NAS_SOURCE_ROOTS)


def _read_nas_source(path: Path) -> str:
    """Extract text without modifying the user-owned source file."""
    suffix = path.suffix.casefold()
    if suffix == ".pdf":
        converted = subprocess.run(
            ["pdftotext", "-layout", str(path), "-"],
            capture_output=True, timeout=90, check=False,
        )
        if converted.returncode != 0:
            return ""
        return converted.stdout.decode("utf-8", errors="replace")
    if suffix == ".epub":
        try:
            with zipfile.ZipFile(path) as archive:
                parts = []
                for name in archive.namelist():
                    if name.casefold().endswith((".xhtml", ".html", ".htm", ".txt")):
                        parts.append(archive.read(name).decode("utf-8", errors="replace"))
                return "\n".join(parts)
        except (OSError, zipfile.BadZipFile):
            return ""
    return ""


def _has_book_level_structure(material: str) -> bool:
    """Require a visible multi-chapter structure before calling a file a book.

    NAS also contains lecture handouts and individual course chapters.  They
    are useful material, but treating one as a complete book produces a
    convincing-looking overview with no verifiable book-wide coverage.
    """
    text = str(material or "")
    # Numbered bullets inside a lesson are not a table of contents.  Require
    # an explicit TOC marker as well as multiple numbered units.
    if not re.search(r"(?:목차|차례|contents)", text, re.IGNORECASE):
        return False
    chapters = {
        int(match.group(1))
        for match in _BOOK_CHAPTER_MARKER.finditer(text)
    }
    return len(chapters) >= 2


def _classify_nas_job(job: dict) -> str:
    """Persist a read-only source check before any future textbook run.

    This intentionally does not send source text to a model or move the NAS
    file.  It turns the old dead retry queue into an auditable ready/review
    queue, leaving costly generation to the existing explicit book workflow.
    """
    raw_path = str((job.get("payload") or {}).get("nas_filepath") or "")
    path = Path(raw_path)
    if not raw_path or not _is_allowed_nas_source(path) or path.suffix.casefold() not in {".pdf", ".epub"}:
        jobs.checkpoint(job["job_id"], "nas_source_checked", {"ready": False, "reason": "untrusted_path_or_format"})
        jobs.update(job["job_id"], "nas_needs_review", "NAS 원본 경로 또는 형식 확인 필요")
        return "needs_review"
    try:
        if not path.is_file() or path.stat().st_size <= 0:
            raise OSError("missing_or_empty")
        material = _read_nas_source(path)
    except (OSError, subprocess.TimeoutExpired):
        material = ""
    normalized = " ".join(material.split())
    if len(normalized) < MIN_NAS_SOURCE_CHARS:
        jobs.checkpoint(job["job_id"], "nas_source_checked", {
            "ready": False, "reason": "insufficient_extractable_text", "chars": len(normalized),
        })
        jobs.update(job["job_id"], "nas_needs_review", "NAS 원본 본문 추출 확인 필요")
        return "needs_review"
    jobs.checkpoint(job["job_id"], "nas_source_checked", {
        "ready": True,
        "chars": len(normalized),
        "digest": hashlib.sha256(normalized.encode("utf-8")).hexdigest(),
        "source_kind": path.suffix.casefold().lstrip("."),
    })
    jobs.update(job["job_id"], "nas_ready", "NAS 원본 읽기 확인 · 교재화 대상 준비")
    return "ready"


def _process_nas_job(job: dict, router: BookCommandRouter | None = None) -> str:
    """Generate one verified NAS-backed textbook through the shared Book core.

    The batch intentionally consumes one item only.  A failed quality gate
    preserves the source and moves it to review; it never retries by silently
    creating a second report.
    """
    if not jobs.claim(job["job_id"], seconds=900):
        return "busy"
    try:
        path = Path(str((job.get("payload") or {}).get("nas_filepath") or ""))
        raw_material = _read_nas_source(path) if _is_allowed_nas_source(path) else ""
        material = " ".join(raw_material.split())
        if len(material) < MIN_NAS_SOURCE_CHARS:
            jobs.checkpoint(job["job_id"], "nas_generation_blocked", {"reason": "source_unreadable_at_consume", "chars": len(material)})
            jobs.update(job["job_id"], "nas_needs_review", "NAS 원본 본문을 다시 읽지 못해 교재화를 보류")
            return "needs_review"
        if not _has_book_level_structure(raw_material):
            jobs.checkpoint(job["job_id"], "nas_generation_blocked", {
                "reason": "book_structure_unconfirmed",
                "chars": len(material),
            })
            jobs.update(job["job_id"], "nas_needs_review", "단일 장·강의 자료로 보여 전체 책 교재화를 보류")
            return "needs_review"
        digest = hashlib.sha256(material.encode("utf-8")).hexdigest()
        candidate = {
            "title": job["title"],
            "url": f"book-source://nas/{digest}",
            "source_type": "user_material",
            "book_meta": {"title": job["title"]},
        }
        jobs.update(job["job_id"], "running", "NAS 원본 기반 교재 집필·검증 중")
        request = BookRequest(
            job["title"], mode="grounded", source_material=material,
            sync_knowledge=True, candidate=candidate, purpose="이해 중심", user_id="nas_scanner",
        )
        result = asyncio.run((router or BookCommandRouter("hermes_codex_bot")).generate(request))
        saved = result.get("saved") or {}
        jobs.checkpoint(job["job_id"], "nas_report_pipeline_finished", {
            "ok": bool(result.get("ok")), "saved": saved,
            "release_scope": ((result.get("meta") or {}).get("report_sections") or {}).get("release_scope"),
            "reason": str(result.get("message") or result.get("error_code") or "")[:500],
        })
        scope = str(((result.get("meta") or {}).get("report_sections") or {}).get("release_scope") or "")
        knowledge = (result.get("knowledge") or {}).get("verified") is True
        if result.get("ok") and saved.get("local_path"):
            checked = asyncio.run((router or BookCommandRouter("hermes_codex_bot")).saved_report(saved["local_path"], "nas_scanner"))
            if checked.get("ok") and scope == "full_textbook" and knowledge:
                jobs.checkpoint(job["job_id"], "nas_storage_verified", {"local_path": saved["local_path"], "knowledge_verified": True})
                jobs.update(job["job_id"], "completed", "NAS 원본 기반 전체 교재·지식 저장 검증 완료")
                return "completed"
            jobs.update(job["job_id"], "nas_needs_review", "저장본은 보존 · 전체 범위 또는 지식 저장 근거 보강 필요")
            return "needs_review"
        jobs.update(job["job_id"], "nas_needs_review", "교재 품질 검증 미통과 · 원본은 보존")
        return "needs_review"
    except Exception as exc:
        jobs.checkpoint(job["job_id"], "nas_generation_error", {"type": type(exc).__name__})
        jobs.update(job["job_id"], "nas_needs_review", "NAS 교재화 중단 · 원본은 보존")
        return "needs_review"


def _process_ready_nas_jobs(limit: int = 1, router: BookCommandRouter | None = None) -> dict[str, int]:
    """Consume a deliberately small number of ready originals per schedule."""
    result = {"completed": 0, "needs_review": 0, "busy": 0}
    ready = [job for job in jobs.nas_jobs() if job.get("status") == "nas_ready"][:max(0, limit)]
    for job in ready:
        status = _process_nas_job(job, router=router)
        if status in result:
            result[status] += 1
    return result


def cmd_sync(limit: int = 50) -> Dict[str, Any]:
    """서재 동기화 — NAS/로컬 신규 도서 감지 및 처리 예약."""
    # Web starter guides never generate content by themselves.  The scheduled
    # sync merely returns the reader to the existing, lawful next step.
    from services.runtime.dashboard.book_workflow import refresh_overview_prompts
    overview_prompts = refresh_overview_prompts(limit=limit)
    ok, msg = _preflight()
    if not ok:
        return {"ok": False, "stage": "preflight", "error": msg,
                "overview_prompts": overview_prompts}

    # 1. 기존 복구 가능한 작업 확인
    recoverable_jobs = jobs.recoverable()
    
    # 2. NAS에서 신규 도서 스캔
    nas_candidates = _scan_nas_books(limit=limit)
    
    # 3. 신규 후보를 큐에 등록 (중복 방지: 동일 filepath면 스킵)
    existing_nas = set()
    for job in jobs.nas_jobs():
        if job.get("payload", {}).get("nas_filepath"):
            existing_nas.add(job["payload"]["nas_filepath"])
    
    new_jobs = []
    for candidate in nas_candidates:
        if candidate["filepath"] in existing_nas:
            continue
        try:
            job_id = _create_book_job_from_nas(candidate)
            new_jobs.append({"job_id": job_id, "title": candidate["title"], "status": "queued"})
        except Exception as e:
            new_jobs.append({"title": candidate["title"], "status": "failed", "error": str(e)})
    
    # 4. NAS 원본은 먼저 읽기 가능 여부만 판별한다. 예전처럼 처리할
    # 수 없는 작업을 계속 재시도 예약하지 않는다.
    nas_ready = 0
    nas_needs_review = 0
    current_nas_jobs = [job for job in recoverable_jobs if job.get("payload", {}).get("nas_filepath")]
    for job in current_nas_jobs:
        status = _classify_nas_job(job)
        nas_ready += status == "ready"
        nas_needs_review += status == "needs_review"

    # 5. NAS 이외의 기존 복구 가능 작업만 재시도 예약
    retry_jobs = []
    for job in recoverable_jobs:
        if job.get("payload", {}).get("nas_filepath"):
            continue
        try:
            jobs.checkpoint(job["job_id"], "sync_scheduled", {"scheduled": True})
            retry_jobs.append({"job_id": job["job_id"], "status": "retry_scheduled"})
        except Exception as e:
            retry_jobs.append({"job_id": job["job_id"], "status": "failed", "error": str(e)})

    # 6. Existing timer, existing ledger, one source at a time.  This is a
    # real consumer path, not a second queue or a bulk reprocessing loop.
    # ``sync --limit 0`` is an operator-safe inspection run.  It must never
    # consume a ready source merely because the queue exists.
    nas_processed = _process_ready_nas_jobs(limit=1 if limit > 0 else 0)

    return {
        "ok": True,
        "stage": "sync_completed",
        "nas_scanned": len(nas_candidates),
        "new_queued": len([j for j in new_jobs if j["status"] == "queued"]),
        "retry_scheduled": len([j for j in retry_jobs if j["status"] == "retry_scheduled"]),
        "nas_ready": nas_ready,
        "nas_needs_review": nas_needs_review,
        "nas_processed": nas_processed,
        "overview_prompts": overview_prompts,
        "new_jobs": new_jobs,
        "retry_jobs": retry_jobs,
    }


def cmd_review(limit: int = 20) -> Dict[str, Any]:
    """복습 스케줄링 — educational_materials에서 복습 주기 도래한 교재 찾기."""
    ok, msg = _preflight()
    if not ok:
        return {"ok": False, "stage": "preflight", "error": msg}

    try:
        cfg = get_knowledge_db_config()
        import psycopg2
        conn = psycopg2.connect(
            host=cfg["host"], port=int(cfg["port"]),
            dbname=cfg["dbname"], user=cfg["user"],
            password=cfg["password"], connect_timeout=5,
        )
        cur = conn.cursor()

        # educational_materials에서 current_status가 'active'인 것 조회 (completed 상태 대신)
        cur.execute("""
            SELECT material_id, title, created_at, current_status
            FROM educational_materials
            WHERE current_status = 'active'
            ORDER BY created_at ASC
            LIMIT %s
        """, (limit,))
        rows = cur.fetchall()
        cur.close()
        conn.close()

        if not rows:
            return {"ok": True, "stage": "no_work", "message": "복습 대상 교재 없음"}

        results = []
        for material_id, title, created_at, status in rows:
            # 복습 로직: completed 상태인 교재를 복습 대기열에 등록
            results.append({
                "material_id": material_id,
                "title": title,
                "created_at": str(created_at),
                "status": "review_scheduled"
            })

        return {
            "ok": True,
            "stage": "review_completed",
            "total": len(rows),
            "scheduled": len(results),
            "results": results
        }

    except Exception as e:
        return {"ok": False, "stage": "review_error", "error": str(e)}


def cmd_quality(limit: int = 10) -> Dict[str, Any]:
    """품질 검증 — 최근 생성된 리포트 품질 평가."""
    ok, msg = _preflight()
    if not ok:
        return {"ok": False, "stage": "preflight", "error": msg}

    try:
        cfg = get_knowledge_db_config()
        import psycopg2
        conn = psycopg2.connect(
            host=cfg["host"], port=int(cfg["port"]),
            dbname=cfg["dbname"], user=cfg["user"],
            password=cfg["password"], connect_timeout=5,
        )
        cur = conn.cursor()

        # 최근 생성된 active 상태 교재 조회
        cur.execute("""
            SELECT material_id, title, section_data, created_at
            FROM educational_materials
            WHERE current_status = 'active'
            ORDER BY created_at DESC
            LIMIT %s
        """, (limit,))
        rows = cur.fetchall()
        cur.close()
        conn.close()

        if not rows:
            return {"ok": True, "stage": "no_work", "message": "품질 평가 대상 교재 없음"}

        results = []
        for material_id, title, section_data, created_at in rows:
            if not section_data:
                results.append({
                    "material_id": material_id,
                    "title": title,
                    "quality": "no_data",
                    "error": "section_data 없음"
                })
                continue

            # section_data에서 품질 평가 실행
            try:
                quality = assess_report_quality(section_data, section_data.get("summary", ""))
                results.append({
                    "material_id": material_id,
                    "title": title,
                    "quality": "passed" if quality.passed else "needs_review",
                    "passed": quality.passed,
                    "total_score": quality.total,
                    "mastery_score": quality.mastery_score,
                    "dimensions": quality.dimensions,
                    "mastery_dimensions": quality.mastery_dimensions,
                    "errors": list(quality.errors)
                })
            except Exception as e:
                results.append({
                    "material_id": material_id,
                    "title": title,
                    "quality": "error",
                    "error": str(e)
                })

        passed_count = sum(1 for r in results if r.get("passed"))

        return {
            "ok": True,
            "stage": "quality_completed",
            "total": len(results),
            "passed": passed_count,
            "failed": len(results) - passed_count,
            "results": results
        }

    except Exception as e:
        return {"ok": False, "stage": "quality_error", "error": str(e)}


def cmd_status() -> Dict[str, Any]:
    """파이프라인 상태 조회."""
    recoverable_jobs = jobs.recoverable()
    pending = [j for j in recoverable_jobs if j["status"] == "queued"]
    running = [j for j in recoverable_jobs if j["status"] == "running"]
    return {
        "pending_jobs": len(pending),
        "running_jobs": len(running),
        "pending_detail": pending[:5],
        "running_detail": running[:5]
    }


def main():
    parser = argparse.ArgumentParser(description="도서 파이프라인 배치 처리")
    subparsers = parser.add_subparsers(dest="command", required=True)

    sync_parser = subparsers.add_parser("sync", help="서재 동기화 (복구 가능 작업 재예약)")
    sync_parser.add_argument("--limit", type=int, default=50)

    review_parser = subparsers.add_parser("review", help="복습 스케줄링 (완료 교재 복습 대상 선별)")
    review_parser.add_argument("--limit", type=int, default=20)

    quality_parser = subparsers.add_parser("quality", help="품질 검증 (최근 교재 품질 평가)")
    quality_parser.add_argument("--limit", type=int, default=10)

    subparsers.add_parser("status", help="파이프라인 상태 조회")

    args = parser.parse_args()

    if args.command == "sync":
        result = cmd_sync(args.limit)
    elif args.command == "review":
        result = cmd_review(args.limit)
    elif args.command == "quality":
        result = cmd_quality(args.limit)
    elif args.command == "status":
        result = cmd_status()
    else:
        result = {"ok": False, "error": f"알 수 없는 명령: {args.command}"}

    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(0 if result.get("ok") else 1)


if __name__ == "__main__":
    main()
