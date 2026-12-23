"""Common normalization layer for PDF, EPUB, web and subtitle evidence."""
from __future__ import annotations

import re
from difflib import SequenceMatcher


NOISE = (
    "구독", "좋아요", "알림 설정", "구매 링크", "광고", "협찬", "출판사 서평",
    "저자 소개", "누적 조회", "채널", "시청해", "댓글", "링크는", "책 제목",
)


def normalize_text(value: str) -> str:
    text = str(value or "")
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\[[^\]]*(?:해설 흐름|video_|edition_fact|자막)[^\]]*\]", " ", text, flags=re.I)
    text = re.sub(r"\bhttps?://\S+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def clean_sentences(value: str, minimum: int = 45, limit: int = 80) -> list[str]:
    text = normalize_text(value)
    rows: list[str] = []
    for raw in re.split(r"(?<=[.!?다요죠])\s+|(?<=다)\s+(?=\d+\s)", text):
        sentence = re.sub(r"^(?:\d+[.)]?\s*)+", "", raw.strip(" -•")).rstrip(".!?")
        if len(sentence) < minimum or any(noise in sentence for noise in NOISE):
            continue
        if sentence.endswith(("주요", "대해", "위해", "통해", "그리고", "및")):
            continue
        if not sentence.endswith(("다", "요", "죠", "습니다", "입니다", "합니다", "됩니다", "것이다", "언급된다")):
            continue
        if any(SequenceMatcher(None, sentence, prior).ratio() >= 0.88 for prior in rows):
            continue
        rows.append(sentence[:500])
        if len(rows) >= limit:
            break
    return rows


def normalized_claim_text(value: str) -> str:
    return re.sub(r"[^0-9a-z가-힣]", "", normalize_text(value).casefold())
