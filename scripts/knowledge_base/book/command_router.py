"""모든 봇이 공유하는 /book 명령 계약과 실행 라우터."""
from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass
from typing import Any, Callable

from .contract import BOOK_MODES, normalize_mode, validate_profile


@dataclass(frozen=True)
class BookRequest:
    title: str
    mode: str = "full"
    source_material: str = ""
    sync_knowledge: bool = True
    candidate: dict[str, Any] | None = None
    purpose: str = "이해 중심"
    user_id: str = "default"


@dataclass(frozen=True)
class BookCommand:
    kind: str
    request: BookRequest | None = None
    query: str = ""


def parse_command(text: str) -> BookCommand:
    raw = (text or "").strip()
    match = re.match(r"^/(?:book|독서)(?:@[A-Za-z0-9_]+)?(?:\s+(.*))?$", raw, re.IGNORECASE)
    if not match:
        return BookCommand("unknown")

    argument = (match.group(1) or "").strip()
    if not argument:
        return BookCommand("start")
    for alias in ("자료 기반 정밀", "핵심 3분", "전체 해설", "grounded", "quick", "full"):
        if argument.casefold() == alias.casefold():
            return BookCommand("request", BookRequest(title="", mode=normalize_mode(alias) or alias))
        prefix = alias + " "
        if argument.casefold().startswith(prefix.casefold()):
            title = argument[len(prefix):].strip()
            return BookCommand("request", BookRequest(title=title, mode=normalize_mode(alias) or alias))
    return BookCommand("request", BookRequest(title=argument, mode="full"))


class BookCommandRouter:
    """Telegram 어댑터가 공유하는 얇은 실행 계층.

    네트워크·Telegram 객체를 직접 소유하지 않고, 결과만 반환한다.
    따라서 9개 프로필이 동일한 명령 해석과 생성 함수를 사용한다.
    """

    def __init__(self, profile: str, generator: Callable[..., dict[str, Any]] | None = None):
        validate_profile(profile)
        self.profile = profile
        self._generator = generator

    def parse(self, text: str) -> BookCommand:
        return parse_command(text)

    def request(self, title: str, mode: str = "full") -> BookCommand:
        """Build a normalized request without exposing dataclass details to adapters."""
        return BookCommand("request", BookRequest(title=title, mode=normalize_mode(mode) or mode))

    async def generate(self, request: BookRequest, progress_callback: Callable[[str], None] | None = None) -> dict[str, Any]:
        if not request.title.strip():
            return {"ok": False, "error_code": "BOOK_TITLE_MISSING", "message": "책 제목을 입력해 주세요."}
        if request.mode not in BOOK_MODES:
            return {"ok": False, "error_code": "BOOK_MODE_INVALID", "message": "지원하지 않는 독서 방식입니다."}
        generator = self._generator
        if generator is None:
            from scripts.knowledge_base.book_report_service import generate_and_save
            return await asyncio.to_thread(
                generate_and_save, request.title, request.mode, request.source_material,
                request.sync_knowledge, request.candidate, request.purpose,
                progress_callback=progress_callback, user_id=request.user_id,
            )
        return await asyncio.to_thread(
            generator, request.title, request.mode, request.source_material,
            request.sync_knowledge, request.candidate, request.purpose,
        )

    async def saved_report(self, local_path: str, user_id: str) -> dict[str, Any]:
        """Inspect one exact saved edition without model or database writes."""
        from scripts.knowledge_base.book_report_service import inspect_saved_report
        return await asyncio.to_thread(inspect_saved_report, local_path, user_id)

    async def recover(self, local_path: str, user_id: str) -> dict[str, Any]:
        from scripts.knowledge_base.book_report_service import recover_saved_report
        return await asyncio.to_thread(recover_saved_report, local_path, user_id)

    async def library(self, query: str = "", limit: int | None = None) -> list[dict[str, Any]]:
        """공통 Book core의 서재 조회 경로.

        transport adapter가 ``book_report_service.library``를 직접 호출하지
        않도록 조회 책임을 이 router에 둔다. 반환값은 transport-neutral한
        dict 목록이며, 화면·Telegram 전송은 각 adapter가 담당한다.
        """
        from scripts.knowledge_base.book_report_service import library

        rows = await asyncio.to_thread(library, query) if query else await asyncio.to_thread(library)
        if limit is not None:
            return list(rows[:limit])
        return list(rows)

    async def candidates(self, title: str, limit: int = 5) -> list[dict[str, Any]]:
        """Return edition candidates through the shared Book core boundary."""
        from scripts.knowledge_base.book_report_service import find_book_candidates

        return list(await asyncio.to_thread(find_book_candidates, title, limit))

    async def report_text(self, title: str) -> str:
        """Load a saved report without exposing storage paths to transports."""
        from scripts.knowledge_base.book_report_service import LOCAL_BASE

        def _load() -> str:
            for folder in LOCAL_BASE.iterdir() if LOCAL_BASE.exists() else []:
                meta_path = folder / "메타.json"
                report_path = folder / "리포트.md"
                if not (meta_path.is_file() and report_path.is_file()):
                    continue
                try:
                    meta = json.loads(meta_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    continue
                if meta.get("title") == title:
                    return report_path.read_text(encoding="utf-8")
            return ""

        return await asyncio.to_thread(_load)

    async def answer_question(self, title: str, question: str) -> str:
        """Answer from the saved report, rather than exposing search internals.

        A book conversation is only meaningful after a report has been saved.
        Keeping this boundary in the router also makes the Telegram adapter
        independent from storage and model details.
        """
        from scripts.knowledge_base.book_report_service import answer_book_question

        return await asyncio.to_thread(answer_book_question, title, question)
