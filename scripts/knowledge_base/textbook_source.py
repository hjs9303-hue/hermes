#!/usr/bin/env python3
"""
textbook_source.py — 원본 읽기·파싱·분류

단일 책임: 원본 자막 파일에서 메타데이터·자막·분류를 추출만 담당한다.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, Optional

_HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path(__file__).resolve().parents[2]))
_YOUTUBE_DIR = _HERMES_HOME / "governance" / "knowledge" / "YOUTUBE"


def _parse_meta(text: str) -> Dict[str, str]:
    meta: Dict[str, str] = {}
    for line in text.splitlines()[:20]:
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
    raw_meta = meta.get("metadata", "")
    if raw_meta:
        try:
            meta_json = json.loads(raw_meta)
            for key in ("title", "channel", "upload_date"):
                if key in meta_json and key not in meta:
                    meta[key] = str(meta_json[key])
        except Exception:
            pass
    return meta


def _clean_transcript(transcript: str) -> str:
    lines = transcript.splitlines()
    cleaned = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if re.match(r"^\d{2}:\d{2}:\d{2}", line):
            continue
        if line.startswith("자막 제공자"):
            continue
        # STT 음성인식 잡음 태그([음악], [박수], >> 등) 제거
        line = re.sub(r"\[(?:음악|박수|환호|웃음|비명|노랫소리|효과음)[^\]]*\]", "", line)
        line = re.sub(r"^>{2,}\s*", "", line)
        line = re.sub(r"\s*>{2,}\s*", " ", line)
        line = re.sub(r"\s+", " ", line).strip()
        if line:
            cleaned.append(line)
    return "\n".join(cleaned).strip()


def _classify(meta: Dict[str, str]) -> str:
    category = meta.get("category", "").lower()
    if category in {"investment", "mixed", "general"}:
        return category
    if "투자" in category or "경제" in category or "주식" in category:
        return "investment"
    if "산업" in category or "기업" in category or "뉴스" in category:
        return "mixed"

    # category 메타데이터가 없을 경우 제목과 채널명에서 추론
    sample = f"{meta.get('title', '')} {meta.get('channel', '')}".lower()
    investment_kws = ("투자", "주식", "증시", "이더리움", "비트코인", "암호화폐", "코인", "금리", "환율", "etf", "부동산")
    mixed_kws = ("산업", "기업", "반도체", "정유", "경제", "기술", "시장")
    if any(k in sample for k in investment_kws):
        return "investment"
    if any(k in sample for k in mixed_kws):
        return "mixed"
    return "general"


_BLOCKED_PATTERNS = [
    r"GoogleSorry",
    r"automated queries",
    r"To protect our users",
    r"unusual traffic",
    r"CAPTCHA",
    r"robot or human",
    r"429 Too Many Requests",
    r"403 Forbidden",
    r"Service Unavailable",
    r"See Google Help",
]


def is_invalid_or_blocked_transcript(text: str) -> tuple[bool, str]:
    """자막이 너무 짧거나 Google 차단/오류 페이지인지 엄격히 검증한다."""
    if not text or len(text.strip()) < 150:
        return True, "자막 내용이 너무 짧거나 비어 있음"
    for pat in _BLOCKED_PATTERNS:
        if re.search(pat, text, re.IGNORECASE):
            return True, f"자동화 차단/오류 안내문 감지 ({pat})"
    return False, ""


def load_source(video_id: str) -> Optional[Dict[str, Any]]:
    path = _YOUTUBE_DIR / f"{video_id}.md"
    if not path.exists():
        return None
    text = path.read_text(encoding="utf-8")
    meta = _parse_meta(text)
    transcript = ""
    # 공백/개행 차이가 있는 정식 헤더를 허용한다. 과거 파일의 다른 헤더도
    # 원문을 버리지 않고 마지막 헤더 이후를 보존한다.
    transcript_match = re.search(r"^##\s*전체\s*자막\s*$\n?(.*)", text, re.MULTILINE | re.DOTALL)
    if transcript_match:
        transcript = transcript_match.group(1).strip()
    elif "---" in text:
        # 헤더가 누락된 구형 원본: frontmatter 뒤의 본문을 원문 후보로 사용한다.
        parts = text.split("---", 2)
        if len(parts) == 3:
            transcript = parts[2].strip()
    cleaned = _clean_transcript(transcript)
    is_invalid, reason = is_invalid_or_blocked_transcript(cleaned)
    if is_invalid:
        return None
    return {
        "video_id": video_id,
        "title": meta.get("title", video_id),
        "channel": meta.get("channel", ""),
        "upload_date": meta.get("upload_date", ""),
        "classification": _classify(meta),
        "transcript": cleaned,
        "transcript_chars": len(cleaned),
        "source_bytes": path.stat().st_size,
        "source_path": str(path),
    }
