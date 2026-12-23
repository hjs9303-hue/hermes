"""Shared, source-preserving recall for Hermes Telegram bots."""
from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

_ROOT = Path(__file__).resolve().parents[2]
_STORE = _ROOT / "runtime" / "knowledge" / "shared_encyclopedia.json"
_MAX_ENTRIES = 2_000
_MAX_TEXT = 12_000
_STOPWORDS = frozenset({"그리고", "대한", "에서", "으로", "있는", "합니다", "검색", "정보", "알려", "찾아"})


def _terms(text: str) -> set[str]:
    return {
        word.lower() for word in re.findall(r"[0-9A-Za-z가-힣_-]{2,}", text)
        if word not in _STOPWORDS
    }


def _load() -> list[dict]:
    try:
        data = json.loads(_STORE.read_text(encoding="utf-8"))
        return data.get("entries", []) if isinstance(data, dict) else []
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return []


def _save(entries: list[dict]) -> None:
    _STORE.parent.mkdir(parents=True, exist_ok=True)
    payload = {"schema_version": 1, "entries": entries[-_MAX_ENTRIES:]}
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=_STORE.parent, delete=False) as tmp:
        json.dump(payload, tmp, ensure_ascii=False, indent=2)
        tmp.write("\n")
        temp_name = tmp.name
    os.replace(temp_name, _STORE)


def _sources(text: str) -> list[str]:
    return list(dict.fromkeys(re.findall(r"https?://[^\s)>]+", text)))[:8]


def remember(question: str, answer: str, bot_id: str) -> None:
    """Store a useful bot answer for later lexical recall."""
    question, answer = question.strip(), answer.strip()
    if not question or len(answer) < 40 or answer.startswith(("❌", "⚠️", "🛑")):
        return
    entries = _load()
    entries.append({
        "question": question[:2000],
        "answer": answer[:_MAX_TEXT],
        "bot": bot_id,
        "saved_at": datetime.now(timezone.utc).isoformat(),
        "terms": sorted(_terms(question + " " + answer)),
        "sources": _sources(answer),
    })
    _save(entries)


def search(query: str, limit: int = 3) -> list[dict]:
    query_terms = _terms(query)
    if not query_terms:
        return []
    ranked: list[tuple[int, dict]] = []
    for entry in _load():
        terms = set(entry.get("terms") or _terms(entry.get("question", "") + " " + entry.get("answer", "")))
        score = len(query_terms & terms)
        if query.lower() in entry.get("question", "").lower():
            score += 4
        if score:
            ranked.append((score, entry))
    ranked.sort(key=lambda row: (row[0], row[1].get("saved_at", "")), reverse=True)
    return [entry for _, entry in ranked[:limit]]


def command_query(text: str) -> str:
    return re.sub(r"^/(?:knowledge|encyclopedia|지식|백과)(?:@\w+)?\s*", "", text, flags=re.I).strip()


def usage_text() -> str:
    return (
        "📚 저장된 지식 검색\n\n"
        "`/지식 검색어`처럼 입력하면 이전에 조사한 내용을 바로 찾습니다.\n"
        "예시\n"
        "• `/지식 엔비디아 실적`\n"
        "• `/백과 미국 기준금리`\n\n"
        "결과가 없으면 일반 질문으로 새로 조사하세요. 답변은 자동 저장되어 다음부터 재사용됩니다."
    )


def format_results(query: str, entries: Iterable[dict]) -> str:
    entries = list(entries)
    if not entries:
        return f"저장된 지식에서 {query} 관련 정보를 찾지 못했습니다. 새로 검색한 뒤 답변을 저장하면 다음부터 바로 찾을 수 있습니다."
    lines = [f"📚 저장된 지식: {query}"]
    for index, entry in enumerate(entries, 1):
        answer = entry.get("answer", "").strip()
        if len(answer) > 1_500:
            answer = answer[:1_500].rstrip() + "…"
        saved = entry.get("saved_at", "")[:10] or "날짜 없음"
        lines += [f"\n{index}. {entry.get('question', '제목 없음')}", answer, f"저장: {saved} · 봇: {entry.get('bot', 'unknown')}"]
        sources = entry.get("sources") or []
        if sources:
            lines.append("출처: " + ", ".join(sources[:3]))
    return "\n".join(lines)
