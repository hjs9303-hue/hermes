#!/usr/bin/env python3
"""semantic chunker v1: heading detection + paragraph grouping + metadata."""
from __future__ import annotations

import re, hashlib
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import Optional


@dataclass
class Chunk:
    chunk_id: str = ""
    parent_id: str = ""
    heading_path: list[str] = field(default_factory=list)
    content: str = ""
    chunk_type: str = "text"
    page_range: str = ""
    content_hash: str = ""
    source_path: str = ""
    page: str = ""  # 현재 페이지 번호
    extra: dict = field(default_factory=dict)

    def __post_init__(self):
        if not self.chunk_id:
            raw = f"{self.source_path}:{self.heading_path}:{self.content[:50]}"
            self.chunk_id = "CH-" + hashlib.sha256(raw.encode()).hexdigest()[:16]
        if not self.content_hash and self.content:
            normalized = "\n".join(line.strip() for line in self.content.splitlines() if line.strip())
            self.content_hash = hashlib.sha256(normalized.encode()).hexdigest()


# heading patterns (more specific first)
HEADING_PATTERNS = [
    # Korean
    re.compile(r"^\s*(제\s*[0-9]+\s*장)\s*[-–—]?\s*(.+)?$", re.MULTILINE),
    re.compile(r"^\s*(제\s*[0-9]+\s*절)\s*[-–—]?\s*(.+)?$", re.MULTILINE),
    re.compile(r"^\s*([0-9]+\.[0-9]+)\s*(.+)?$", re.MULTILINE),  # 2.1
    re.compile(r"^\s*([0-9]+\.)\s*(.+)?$", re.MULTILINE),        # 2.
    # English
    re.compile(r"^\s*(Chapter\s+[0-9]+)\s*[-–—]?\s*(.+)?$", re.MULTILINE | re.IGNORECASE),
    re.compile(r"^\s*(Section\s+[0-9]+(?:\.[0-9]+)?)\s*[-–—]?\s*(.+)?$", re.MULTILINE | re.IGNORECASE),
    re.compile(r"^\s*([0-9]+\.)\s*(.+)?$", re.MULTILINE),
    re.compile(r"^\s*([0-9]+\.[0-9]+)\s*(.+)?$", re.MULTILINE),
]

SUMMARY_KEYWORDS = re.compile(r"(요약|핵심정리|정리|Summary|핵심\s*내용)", re.IGNORECASE)
EXAMPLE_KEYWORDS = re.compile(r"(예제|예시|예를\s*들어|Example|예)\s*[0-9]*", re.IGNORECASE)
QUESTION_KEYWORDS = re.compile(r"(문제|연습문제|질문|Question|Q\.|구하라|고르시오|옳은|틀린)", re.IGNORECASE)
FORMULA_PATTERN = re.compile(r"[A-Za-z]\s*=\s*.+")
TABLE_PATTERN = re.compile(r"^\s*\|.+\|\s*$")
PAGE_MARKER = re.compile(r'^--- PAGE (\d+) ---$')
OPTION_MARKER = re.compile(r'^\s*(①|②|③|④|⑤|1\.|2\.|3\.|4\.|5\.)\s')
ANSWER_MARKER = re.compile(r'^\s*(정답|답)\s*[:：]')
EXPLANATION_MARKER = re.compile(r'^\s*(해설|풀이|해답)\s*[:：]')
MAX_CHUNK_CHARS = 1200  # 최대 청크 크기 (문자 수 기준)


def _is_heading(line: str) -> Optional[str]:
    first = line.strip().splitlines()[0].strip() if line.strip() else ""
    if not first:
        return None
    for pat in HEADING_PATTERNS:
        m = pat.match(first)
        if m:
            return m.group(1)
    return None


def _chunk_type(content: str, heading: str = "") -> str:
    if heading and _is_heading(heading) and len(content.splitlines()) <= 3:
        return "heading"
    if TABLE_PATTERN.search(content):
        return "table"
    if FORMULA_PATTERN.search(content) and len(content.splitlines()) <= 6:
        return "formula"
    if QUESTION_KEYWORDS.search(content):
        return "question"
    if EXAMPLE_KEYWORDS.search(content):
        return "example"
    if SUMMARY_KEYWORDS.search(content):
        return "summary"
    if len(content.splitlines()) <= 2 and len(content) < 80:
        return "definition"
    return "explanation"


def chunk(text: str, source_path: str = "") -> list[dict]:
    """텍스트를 의미 청크로 분할한다.
    - 페이지 마커(`--- PAGE N ---`)를 기준으로 페이지 경계에서 분할
    - 최대 청크 크기 제한: 1200자 (문장 경계 우선 분할)
    - 시험 자료 패턴: 보기/정답/해설 마커에서 추가 분할
    """
    lines = text.splitlines()
    chunks: list[Chunk] = []
    current_heading_path: list[str] = []
    buffer: list[str] = []
    heading_buf = ""
    order = 0
    current_page = ""

    def _chunk_type_for(content: str, heading: str = "") -> str:
        if heading and _is_heading(heading) and len(content.splitlines()) <= 3:
            return "heading"
        if ANSWER_MARKER.search(content):
            return "answer"
        if EXPLANATION_MARKER.search(content):
            return "explanation"
        if OPTION_MARKER.search(content):
            return "question"
        if TABLE_PATTERN.search(content):
            return "table"
        if FORMULA_PATTERN.search(content) and len(content.splitlines()) <= 6:
            return "formula"
        if QUESTION_KEYWORDS.search(content):
            return "question"
        if EXAMPLE_KEYWORDS.search(content):
            return "example"
        if SUMMARY_KEYWORDS.search(content):
            return "summary"
        if len(content.splitlines()) <= 2 and len(content) < 80:
            return "definition"
        return "explanation"

    def _subsplit_large(content: str, base_heading: str, page: str) -> list[dict]:
        """큰 청크를 시험 패턴/문장 경계로 재분할."""
        if len(content) <= MAX_CHUNK_CHARS:
            return [{"heading_path": list(current_heading_path), "content": content, "chunk_type": _chunk_type_for(content, base_heading), "source_path": source_path, "page": page}]

        subs = []
        buf = ""
        sub_type = _chunk_type_for(content, base_heading)
        sub_heading = base_heading

        for raw_line in content.splitlines():
            line = raw_line.rstrip()
            # 시험 패턴 강제 분할
            if ANSWER_MARKER.match(line) and buf:
                buf_stripped = buf.strip()
                if buf_stripped:
                    subs.append({"heading_path": list(current_heading_path), "content": buf_stripped, "chunk_type": sub_type, "source_path": source_path, "page": page})
                buf = line + "\n"
                sub_type = "answer"
                sub_heading = base_heading
                continue
            if EXPLANATION_MARKER.match(line) and buf:
                buf_stripped = buf.strip()
                if buf_stripped:
                    subs.append({"heading_path": list(current_heading_path), "content": buf_stripped, "chunk_type": sub_type, "source_path": source_path, "page": page})
                buf = line + "\n"
                sub_type = "explanation"
                sub_heading = base_heading
                continue
            if OPTION_MARKER.match(line) and sub_type not in ("question", "answer", "explanation"):
                buf_stripped = buf.strip()
                if buf_stripped:
                    subs.append({"heading_path": list(current_heading_path), "content": buf_stripped, "chunk_type": sub_type, "source_path": source_path, "page": page})
                buf = line + "\n"
                sub_type = "question"
                sub_heading = base_heading
                continue

            buf += line + "\n"
            # 최대 크기 초과 시 문장 경계에서 분할
            if len(buf) >= MAX_CHUNK_CHARS:
                # 마지막 문장 경계 찾기
                cut = buf.rfind(".\n")
                if cut == -1:
                    cut = buf.rfind("\n")
                if cut == -1:
                    cut = len(buf)
                piece = buf[:cut].strip()
                if piece:
                    subs.append({"heading_path": list(current_heading_path), "content": piece, "chunk_type": sub_type, "source_path": source_path, "page": page})
                buf = buf[cut:].lstrip("\n")
                sub_type = _chunk_type_for(buf, base_heading) or "explanation"

        buf_stripped = buf.strip()
        if buf_stripped:
            subs.append({"heading_path": list(current_heading_path), "content": buf_stripped, "chunk_type": sub_type, "source_path": source_path, "page": page})

        if not subs:
            subs.append({"heading_path": list(current_heading_path), "content": content, "chunk_type": _chunk_type_for(content, base_heading), "source_path": source_path, "page": page})
        return subs

    def flush():
        nonlocal buffer, heading_buf, order
        content = "\n".join(buffer).strip()
        if not content:
            buffer = []
            heading_buf = ""
            return
        order += 1
        parts = _subsplit_large(content, heading_buf, current_page)
        for part in parts:
            c = Chunk(
                chunk_id="",
                parent_id=current_heading_path[-1] if current_heading_path else "",
                heading_path=list(current_heading_path),
                content=part["content"],
                chunk_type=part["chunk_type"],
                source_path=source_path,
                page=part.get("page", current_page),
            )
            chunks.append(c)
        buffer = []
        heading_buf = ""

    # Group lines into paragraphs (separated by blank lines)
    paragraphs: list[str] = []
    para_buf: list[str] = []
    for line in lines:
        if line.strip() == "":
            if para_buf:
                paragraphs.append("\n".join(para_buf).strip())
                para_buf = []
        else:
            para_buf.append(line.rstrip())
    if para_buf:
        paragraphs.append("\n".join(para_buf).strip())

    # Parse headings + section markers + page markers
    i = 0
    while i < len(paragraphs):
        para = paragraphs[i]
        pm = PAGE_MARKER.match(para.strip())
        if pm:
            # 페이지 경계에서 강제 분할
            flush()
            current_page = pm.group(1)
            i += 1
            continue

        h = _is_heading(para)
        if h:
            flush()
            current_heading_path = _update_heading_path(current_heading_path, h)
            heading_buf = h
            rest = para.split("\n", 1)[1].strip() if "\n" in para else ""
            if rest:
                buffer.append(rest)
        else:
            buffer.append(para)
        i += 1

    flush()
    return [asdict(c) for c in chunks]


def _update_heading_path(current: list[str], heading: str) -> list[str]:
    if re.match(r"^제\s*[0-9]+\s*장$", heading) or re.match(r"^Chapter\s+[0-9]+$", heading, re.I):
        return [heading]
    if re.match(r"^제\s*[0-9]+\s*절$", heading) or re.match(r"^[0-9]+\.[0-9]+$", heading):
        if current:
            return current + [heading]
        return [heading]
    if len(current) < 3:
        return current + [heading]
    return current[:-1] + [heading]
