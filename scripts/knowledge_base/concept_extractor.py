#!/usr/bin/env python3
"""concept extractor v2: chunk_type-aware extraction + normalized concepts + source linkage."""
from __future__ import annotations

import re, hashlib
from typing import Any


FORMULA_PATTERNS = [
    re.compile(r"[A-Za-z_]\w*\s*=\s*.+"),
    re.compile(r"[A-Za-z_]\w*\([^)]*\)\s*=\s*.+"),
    re.compile(r"∫\s*.+"),
    re.compile(r"Σ\s*.+"),
    re.compile(r"[α-ωΑ-Ω]"),
    re.compile(r"\d+\s*[×÷]\s*\d+"),
]


QUESTION_TAIL = re.compile(
    r"(무엇인가|구하라|고르시오|설명하시오|설명하라|설명하여|설명해|설명하세요|옳은|틀린)$"
)
QUESTION_PREFIX = re.compile(
    r"^(다음\s*|문제\s*|연습문제\s*|질문\s*|Q\.\s*)"
)


# Korean noun phrase candidates: allow optional particles after the noun head
# Heuristic: keep common pure-noun forms for concept normalization
NORMALIZE_PARTICLES = re.compile(
    r"^(.*?)(은|는|이|가|을|를|도|만|의|에|로|으로|에서|부터|까지|와|과|랑| 및)?$"
)

# Predicate endings to strip from the right so Korean noun heads survive
_PREDICATE_ENDINGS = (
    "입니다", "이다", "있다", "없다", "한다", "된다", "됩니다", "합니다",
    "없습니다", "있습니다", "하지", "않다", "되고", "같다", "아니다", "하는",
    "되는", "이지만", "이지", "하여", "하고", "있고", "없고", "이고",
)

# Common Korean noun compounds where the trailing char is part of the word, not a particle.
# These should never be broken by naive particle stripping.
_COMPOUND_NOUNS = {
    "인장강도", "압축강도", "전단강도", "피로강도", "충격강도", "경도", "집적도",
    "휘발성", "비커스", "브리넬", "로크웰", "비파괴검사", "열처리", "담금질",
    "균질화", "템퍼링", "소둔", "풀림", "스프링", "강판", "주조", "단조",
    "용접", "절삭", "연성", "인성", "경성", "피로", "부식", "마모",
    "소성가공", "판재가공", "열간가공", "냉간가공", "정밀가공",
}


def _normalize_concept(token: str) -> str:
    """Strip particles, predicate endings, and normalize whitespace."""
    token = token.strip()
    # Skip known compound nouns
    if token in _COMPOUND_NOUNS:
        return token

    # strip particles first
    m = NORMALIZE_PARTICLES.match(token)
    if m:
        stripped = (m.group(1) or "").strip()
        # Only accept particle stripping if result is still meaningful and not too short
        if stripped and len(stripped) >= 2:
            token = stripped

    # iteratively strip predicate endings from the right
    changed = True
    while changed and token:
        changed = False
        for suf in _PREDICATE_ENDINGS:
            if token.endswith(suf):
                token = token[: -len(suf)].strip()
                changed = True
                break

    token = re.sub(r"\s+", " ", token).strip()
    return token


def _tokenize(text: str) -> list[str]:
    """Lightweight Korean/English tokenizer for concepts."""
    # preserve formulas first
    formulas: list[str] = []
    flat = text
    for pat in FORMULA_PATTERNS:
        for m in pat.finditer(flat):
            s = m.group(0).strip()
            if s not in formulas:
                formulas.append(s)
        flat = pat.sub(" ", flat)

    flat = re.sub(r"[A-Za-z0-9_./:\\-]+", " ", flat)
    flat = re.sub(r"[^\uac00-\ud7a3\u1100-\u11ff\u3130-\u318f ]", " ", flat)
    tokens = [t for t in flat.split() if len(t) >= 2]
    return tokens, formulas


def _score_concept(token: str, chunk_type: str, position: str, freq: int) -> float:
    """Score concept relevance. Higher = more likely a real concept."""
    score = 0.0

    # chunk type weight
    weights = {
        "definition": 1.6,
        "formula": 1.5,
        "question": 1.4,
        "answer": 1.5,
        "explanation": 1.0,
        "insight": 1.3,
        "example": 1.1,
        "summary": 1.2,
        "heading": 1.7,
        "table": 1.1,
        "text": 1.0,
    }
    score += weights.get(chunk_type, 1.0)

    # position weight
    if position == "heading":
        score += 0.6
    elif position == "first_sentence":
        score += 0.3
    elif position == "last_sentence":
        score += 0.1

    # frequency
    score += min(freq * 0.05, 0.5)

    # length penalty
    if len(token) <= 2:
        score -= 0.5
    elif len(token) == 3:
        score -= 0.15

    return max(score, 0.0)


def extract_concepts(
    text: str,
    chunk_type: str = "text",
    heading: str = "",
    chunk_id: str = "",
    doc_id: str = "",
    page: str = "",
) -> dict[str, Any]:
    """Extract structured concepts from chunk text with source linkage.

    Returns:
        concepts: list[dict] with name, type, normalized_name, confidence
        entities: list[dict]
        formulas: list[dict]
        questions: list[dict]
    """
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    flat = " ".join(lines)

    # determine position
    position = "body"
    if heading:
        position = "heading"
    elif lines:
        position = "first_sentence"

    # formulas
    formulas: list[str] = []
    seen = set(formulas)
    for pat in FORMULA_PATTERNS:
        for m in pat.finditer(flat):
            s = m.group(0).strip()
            if s not in seen:
                formulas.append(s)
                seen.add(s)
    formulas = formulas[:8]

    # questions
    questions: list[str] = []
    seen_q = set(questions)
    for line in lines:
        q = line.strip()
        if QUESTION_TAIL.search(q) or QUESTION_PREFIX.search(q):
            if q not in seen_q:
                questions.append(q)
                seen_q.add(q)
    questions = questions[:5]

    # concept tokens
    tokens, _ = _tokenize(flat)

    stop = {
        "것은", "다음", "않은", "옳은", "틀린", "무엇인가", "구하라", "고르시오",
        "설명으로", "이것은", "그리고", "또는", "문제", "연습문제",
        "설명하시오", "설명하라", "설명하여", "설명해", "설명하세요",
        "것이다", "것이", "있는", "없는", "하는", "된다", "있는", "없는",
        "같다", "이다", "아니다", "있다", "없다", "하지", "않다", "되고",
        "됩니다", "있습니다", "없습니다", "합니다", "됩니다",
        "것", "수", "등", "및", "또는", "그리고", "하지만", "따라서",
        "때문", "위해", "대해", "관해", "동안", "이후", "이전", "동안",
        "제", "장", "절", "항", "목", "부분", "내용", "관련", "기반",
        "따른", "의한", "된", "할", "함", "함께", "또한", "역시",
        "빠르지만", "느리지만", "좋지만", "나쁘지만",
    }

    freq: dict[str, int] = {}
    for t in tokens:
        if not t or t in stop:
            continue
        norm = _normalize_concept(t)
        if not norm or len(norm) < 2:
            continue
        # drop obvious predicate leftovers: verb/adjective endings not fully normalized
        if re.search(r"(이다|있다|없다|한다|된다|되지|하며|하고|되어|되고|같다|아니다)$", norm):
            continue
        freq[norm] = freq.get(norm, 0) + 1

    raw_concepts = sorted(freq.items(), key=lambda kv: (-kv[1], kv[0]))[:24]

    # build normalized concept list
    concepts: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    for token, count in raw_concepts:
        name = _normalize_concept(token)
        if not name or len(name) < 2:
            continue
        key = name.lower()
        if key in seen_names:
            continue
        seen_names.add(key)

        # type hint by chunk_type
        ctype = "concept"
        if chunk_type in ("definition",):
            ctype = "definition"
        elif chunk_type in ("formula",):
            ctype = "formula"
        elif chunk_type in ("question", "answer"):
            ctype = "question"
        elif chunk_type in ("insight",):
            ctype = "insight"
        elif chunk_type in ("example",):
            ctype = "example"

        score = _score_concept(name, chunk_type, position, count)
        confidence = min(max(round(score / 2.2, 4), 0.05), 1.0)

        concepts.append({
            "name": name,
            "normalized_name": key,
            "type": ctype,
            "confidence": confidence,
            "source_chunks": [{
                "chunk_id": chunk_id,
                "document_id": doc_id,
                "page": page,
            }],
        })

    # entities: proper-like tokens + numbers with units
    entities = re.findall(r"[A-Z]{2,}[A-Za-z0-9]*|[가-힣]{2,}\s*[0-9]+", flat)
    entities = list(dict.fromkeys(e.strip() for e in entities))[:10]
    entities = [
        {"name": e, "source_chunks": [{"chunk_id": chunk_id, "document_id": doc_id, "page": page}]}
        for e in entities
    ]

    return {
        "concepts": concepts,
        "entities": entities,
        "formulas": [{"expr": f, "source_chunks": [{"chunk_id": chunk_id, "document_id": doc_id, "page": page}]} for f in formulas],
        "questions": [{"q": q, "source_chunks": [{"chunk_id": chunk_id, "document_id": doc_id, "page": page}]} for q in questions],
        "chunk_type": chunk_type,
        "heading": heading,
    }
