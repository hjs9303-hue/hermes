"""모든 봇이 공유하는 book 인라인 버튼 계약."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class BookInlineAction:
    action: str
    value: str = ""


def callback(action: str, value: str = "") -> str:
    """콜백 데이터는 짧고 버전이 있는 단일 포맷을 사용한다."""
    if value:
        return f"book:v1:{action}:{value}"
    return f"book:v1:{action}"


def parse_callback(data: str) -> BookInlineAction | None:
    parts = (data or "").split(":")
    if len(parts) not in {3, 4} or parts[:2] != ["book", "v1"]:
        return None
    return BookInlineAction(parts[2], parts[3] if len(parts) == 4 else "")


def button_layout() -> list[list[tuple[str, str]]]:
    """The book feature has one job: make a grounded report."""
    return [
        [("📖 독서 리포트 만들기", callback("read"))],
    ]


def core_button_layout() -> list[list[tuple[str, str]]]:
    """The start screen exposes only the supported report flow."""
    return [
        [("📖 새 책 읽기", callback("read")), ("취소", callback("cancel"))],
    ]


def core_result_layout() -> list[list[tuple[str, str]]]:
    return [
        [("🔄 최신 정보로 다시 생성", callback("refresh"))],
        [("🏠 Book 홈", callback("home"))],
    ]


def mode_layout() -> list[list[tuple[str, str]]]:
    return [[("취소", callback("cancel"))]]


def more_layout() -> list[list[tuple[str, str]]]:
    return [
        [("📊 독서 기록", callback("stats"))],
        [("🔎 서재 검색", callback("search"))],
        [("🏠 Book 홈", callback("home"))],
    ]


def result_layout() -> list[list[tuple[str, str]]]:
    """No post-report learning hub: delivery is the end of this flow."""
    return []


def candidate_callback(index: int) -> str:
    return callback("candidate", str(index))
