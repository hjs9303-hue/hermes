"""
textbook_extras.py — 교재 생성 이후 편의 기능 모음

생성된 교재를 활용하는 사후 기능들:
- 퀴즈 모드 (복습 섹션 기반 인터랙티브 퀴즈)
- 섹션 개별 조회
- 관련 교재 추천
- 교재 목록 / 키워드 검색
"""
from __future__ import annotations

import re
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("textbook_extras")

# ---------------------------------------------------------------------------
# 경로 설정
# ---------------------------------------------------------------------------
import os, sys
HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path(__file__).resolve().parents[2]))
_TEXTBOOKS_DIR = HERMES_HOME / "knowledge" / "textbooks"
_STATE_PATH = _TEXTBOOKS_DIR / ".textbook_state.json"

_SECTION_NAMES = [
    "한눈에 이해하기",
    "핵심 주장",
    "내용을 쉽게 풀어 설명",
    "핵심 논리",
    "화자의 전망과 주장",
    "핵심적으로 알아둘 것",
    "한계와 생각할 점",
    "검증 필요",
    "복습",
]


# ---------------------------------------------------------------------------
# 내부 헬퍼
# ---------------------------------------------------------------------------

def _read_state() -> Dict[str, Any]:
    """교재 상태 레지스트리를 읽는다."""
    try:
        return json.loads(_STATE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _is_completed(rec: Dict[str, Any]) -> bool:
    """구버전(status) / 신버전(stage) 스키마를 모두 처리해 완료 여부를 반환한다."""
    return rec.get("stage") == "completed" or rec.get("status") == "completed"


def _all_completed_textbooks() -> List[Dict[str, Any]]:
    """상태 파일 + 파일 시스템 직접 탐색을 합쳐 완료된 교재 목록을 반환한다."""
    state = _read_state()
    seen: Dict[str, Dict] = {}

    # 1. 상태 파일에서 completed 레코드 수집
    records = state.get("records", state) if isinstance(state, dict) else {}
    for vid, rec in records.items():
        if not isinstance(rec, dict) or not _is_completed(rec):
            continue
        md_path = Path(rec.get("path", ""))
        if not md_path.is_file():
            continue
        seen[vid] = {
            "video_id": vid,
            "title": _get_title_from_md(md_path),
            "classification": rec.get("classification", "general"),
            "path": str(md_path),
            "updated_at": rec.get("updated_at", ""),
        }

    # 2. 파일 시스템 직접 탐색 (상태 파일에 없는 교재 포함)
    for subdir in _TEXTBOOKS_DIR.iterdir():
        if not subdir.is_dir() or subdir.name.startswith("."):
            continue
        for md_file in subdir.glob("*.md"):
            vid = md_file.stem
            if vid in seen:
                continue
            seen[vid] = {
                "video_id": vid,
                "title": _get_title_from_md(md_file),
                "classification": subdir.name,
                "path": str(md_file),
                "updated_at": datetime.fromtimestamp(md_file.stat().st_mtime).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }

    return list(seen.values())


def _parse_sections(text: str) -> Dict[str, str]:
    """교재 MD 파일에서 섹션별 내용을 파싱한다."""
    sections: Dict[str, str] = {}
    current = ""
    chunks: List[str] = []
    for line in text.splitlines():
        if line.startswith("## "):
            if current:
                sections[current] = "\n".join(chunks).strip()
            current, chunks = line[3:].strip(), []
        elif current and not line.startswith(("---", "title:", "channel:", "video_id:", "format:")):
            chunks.append(line)
    if current:
        sections[current] = "\n".join(chunks).strip()
    return sections


def _load_textbook(video_id: str) -> Tuple[Optional[Path], Optional[Dict[str, str]]]:
    """교재 파일을 읽어 섹션 딕셔너리로 반환한다. 실패 시 (None, None)."""
    state = _read_state()
    records = state.get("records", state) if isinstance(state, dict) else {}
    record = records.get(video_id, {}) if isinstance(records, dict) else {}
    md_path_str = record.get("path", "")
    if not md_path_str:
        # 파일 시스템 fallback 탐색
        for subdir in _TEXTBOOKS_DIR.iterdir():
            if subdir.is_dir():
                candidate = subdir / f"{video_id}.md"
                if candidate.is_file():
                    md_path_str = str(candidate)
                    break
    if not md_path_str:
        return None, None
    md_path = Path(md_path_str)
    if not md_path.is_file():
        return None, None
    try:
        text = md_path.read_text(encoding="utf-8")
        return md_path, _parse_sections(text)
    except OSError:
        return None, None


def _get_title_from_md(md_path: Path) -> str:
    """MD 파일 헤더에서 제목을 추출한다."""
    try:
        for line in md_path.read_text(encoding="utf-8").splitlines()[:10]:
            if line.startswith("title:"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return md_path.stem


# ---------------------------------------------------------------------------
# 퀴즈 모드
# ---------------------------------------------------------------------------

def parse_quiz_questions(video_id: str) -> List[Dict[str, str]]:
    """복습 섹션에서 질문·정답·해설을 파싱해 구조화 리스트로 반환한다.

    반환 형식:
        [{"question": str, "answer": str, "explanation": str}, ...]
    """
    _, sections = _load_textbook(video_id)
    if not sections:
        return []

    raw = sections.get("복습", "")
    if not raw:
        return []

    # 질문·정답 패턴: "Q: ...\nA: ..." 또는 숫자 목록 "1. 질문..." 형태
    # 질문·정답 패턴: "Q: ...\nA: ..." 또는 숫자 목록 "1. 질문..." + 해설 문단 형태
    items: List[Dict[str, str]] = []

    # 패턴 1: Q/A 명시형
    qa_pattern = re.findall(
        r"(?:Q(?:uestion)?[:\s]+|질문[:\s]+)(.+?)(?:\n|$).*?(?:A(?:nswer)?[:\s]+|정답(?:과\s*해설)?[:\s]+|답[:\s]+)(.+?)(?:\n\n|\Z)",
        raw, re.DOTALL | re.IGNORECASE
    )
    if qa_pattern:
        for q, a in qa_pattern[:3]:
            items.append({"question": q.strip(), "answer": a.strip(), "explanation": ""})
        return items

    # 패턴 2: 번호 매겨진 질문(1. 2. 3.)과 바로 뒤따르는 정답/해설 문단 짝 맞춤
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    cur_q = ""
    cur_ans_chunks: List[str] = []

    for ln in lines:
        m = re.match(r"^(\d+)[\.\)]\s*(.+)", ln)
        if m and ("?" in m.group(2) or "까요" in m.group(2) or "인가요" in m.group(2) or "무엇" in m.group(2) or "설명" in m.group(2) or "답해" not in m.group(2)):
            if cur_q:
                ans_str = " ".join(cur_ans_chunks).strip()
                items.append({"question": cur_q, "answer": ans_str, "explanation": ""})
                cur_ans_chunks = []
            cur_q = m.group(2).strip()
        elif cur_q:
            # 정답 및 해설 문단 수집
            clean_ln = re.sub(r"^(?:정답과\s*해설|정답|해설)[\s*:]*\s*", "", ln).strip()
            cur_ans_chunks.append(clean_ln)

    if cur_q:
        ans_str = " ".join(cur_ans_chunks).strip()
        items.append({"question": cur_q, "answer": ans_str, "explanation": ""})

    if items:
        return items[:3]

    # 패턴 3: 단순 문장 분할 폴백
    numbered = re.split(r"\n\s*\d+\.\s+", raw)
    for chunk in numbered:
        sentences = re.split(r"(?<=[?？])\s*", chunk)
        for s in sentences:
            s = s.strip()
            if s.endswith(("?", "？")) and len(s) > 10:
                items.append({"question": s, "answer": "", "explanation": ""})
                break
        if len(items) >= 3:
            break

    return items


def build_quiz_message(video_id: str, question_index: int = 0) -> Dict[str, Any]:
    """퀴즈 맞추기 시험이 아니라, 핵심 질문과 정답·해설을 나란히 제공하여 본질적 이해를 돕는 학습 가이드를 반환한다."""
    questions = parse_quiz_questions(video_id)
    if not questions:
        return {
            "text": "📝 이 교재에서 복습 질문을 추출할 수 없습니다.\n교재 본문의 복습 섹션을 확인해주세요.",
            "inline_keyboard": []
        }

    total = len(questions)
    idx = min(question_index, total - 1)
    q = questions[idx]

    ans_text = q.get("answer", "").strip()
    text = (
        f"💡 [핵심 복습 & 원리 해설] ({idx + 1}/{total})\n\n"
        f"❓ 질문:\n{q['question']}\n\n"
        f"📖 정답과 본질 해설:\n{ans_text or '영상 맥락과 원리를 교재 본문에서 확인하세요.'}"
    )

    buttons = []
    if total > 1:
        next_idx = (idx + 1) % total
        buttons.append({"text": f"➡️ 다음 질문 ({next_idx + 1}/{total})", "callback_data": f"tbquiz:{video_id}:{next_idx}"})
    buttons.append({"text": "📥 PDF 다운로드", "callback_data": f"tbdownload:{video_id}"})
    buttons.append({"text": "📋 1초 요약 복사", "callback_data": f"tbcopy:{video_id}"})

    keyboard = []
    row = []
    for b in buttons:
        row.append(b)
        if len(row) == 2:
            keyboard.append(row)
            row = []
    if row:
        keyboard.append(row)

    return {"text": text, "inline_keyboard": keyboard}


# ---------------------------------------------------------------------------
# 직관적 이해 보조 기능 (30초 요약 / 왜 생겼나 원리 / 내 투자와 연결점)
# ---------------------------------------------------------------------------

def build_30s_summary_message(video_id: str) -> Dict[str, Any]:
    """30초 만에 영상 뼈대와 결론을 직관적으로 이해할 수 있는 요약 메시지를 반환한다."""
    md_path, sections = _load_textbook(video_id)
    if not sections:
        return {"text": f"❌ 교재를 찾을 수 없습니다. (ID: {video_id})", "inline_keyboard": []}

    title = _get_title_from_md(md_path) if md_path else video_id
    overview = sections.get("한눈에 이해하기", "").strip()
    main_claim = sections.get("핵심 주장", "").strip()

    def _first_sentences(src: str, limit: int = 350) -> str:
        cleaned = re.sub(r"\s+", " ", src).strip()
        return cleaned[:limit] + ("…" if len(cleaned) > limit else "")

    text = (
        f"⚡ [30초 핵심 요약]\n"
        f"📘 {title}\n\n"
        f"1️⃣ 어떤 일인가요?\n{_first_sentences(overview, 280)}\n\n"
        f"2️⃣ 핵심 결론\n{_first_sentences(main_claim, 250)}"
    )

    keyboard = [
        [
            {"text": "🔍 왜 생겼나? (원리)", "callback_data": f"tbmechanism:{video_id}"},
            {"text": "💼 내 투자와 연결점", "callback_data": f"tbtakeaway:{video_id}"},
        ],
        [
            {"text": "📥 PDF 다운로드", "callback_data": f"tbdownload:{video_id}"},
            {"text": "📋 1초 요약 복사", "callback_data": f"tbcopy:{video_id}"},
        ]
    ]
    return {"text": text, "inline_keyboard": keyboard}


def build_mechanism_message(video_id: str) -> Dict[str, Any]:
    """이 일이 왜 생겼는지 원인-메커니즘-귀결 3단계 원리를 반환한다."""
    md_path, sections = _load_textbook(video_id)
    if not sections:
        return {"text": f"❌ 교재를 찾을 수 없습니다. (ID: {video_id})", "inline_keyboard": []}

    title = _get_title_from_md(md_path) if md_path else video_id
    logic = sections.get("핵심 논리", "").strip()
    easy = sections.get("내용을 쉽게 풀어 설명", "").strip()

    def _extract_summary(src: str, max_chars: int = 350) -> str:
        c = re.sub(r"\s+", " ", src).strip()
        return c[:max_chars] + ("…" if len(c) > max_chars else "")

    text = (
        f"🔍 [원리 파악: 왜 이런 일이 일어났을까?]\n"
        f"📘 {title}\n\n"
        f"⚙️ 원인과 구조적 흐름:\n{_extract_summary(logic or easy, 400)}\n\n"
        f"💡 쉽게 비유하자면:\n{_extract_summary(easy, 250)}"
    )

    keyboard = [
        [
            {"text": "⚡ 30초 핵심 요약", "callback_data": f"tbsummary:{video_id}"},
            {"text": "💼 내 투자와 연결점", "callback_data": f"tbtakeaway:{video_id}"},
        ],
        [
            {"text": "📑 섹션 전체 보기", "callback_data": f"tbview:{video_id}"},
        ]
    ]
    return {"text": text, "inline_keyboard": keyboard}


def build_takeaway_message(video_id: str) -> Dict[str, Any]:
    """내 삶이나 투자 자산과의 시사점 및 생각해볼 점을 반환한다."""
    md_path, sections = _load_textbook(video_id)
    if not sections:
        return {"text": f"❌ 교재를 찾을 수 없습니다. (ID: {video_id})", "inline_keyboard": []}

    title = _get_title_from_md(md_path) if md_path else video_id
    must_know = sections.get("핵심적으로 알아둘 것", "").strip()
    limits = sections.get("한계와 생각할 점", "").strip()

    def _extract_summary(src: str, max_chars: int = 320) -> str:
        c = re.sub(r"\s+", " ", src).strip()
        return c[:max_chars] + ("…" if len(c) > max_chars else "")

    text = (
        f"💼 [시사점: 내 삶·투자와 어떻게 연결되나?]\n"
        f"📘 {title}\n\n"
        f"📌 꼭 기억할 실전 포인트:\n{_extract_summary(must_know, 300)}\n\n"
        f"⚖️ 주의할 점과 딜레마:\n{_extract_summary(limits, 280)}"
    )

    keyboard = [
        [
            {"text": "⚡ 30초 핵심 요약", "callback_data": f"tbsummary:{video_id}"},
            {"text": "🔍 왜 생겼나? (원리)", "callback_data": f"tbmechanism:{video_id}"},
        ],
        [
            {"text": "📥 PDF 다운로드", "callback_data": f"tbdownload:{video_id}"},
        ]
    ]
    return {"text": text, "inline_keyboard": keyboard}


def build_quiz_answer_message(video_id: str, question_index: int) -> Dict[str, Any]:
    """정답과 해설 메시지를 반환한다."""
    questions = parse_quiz_questions(video_id)
    if not questions or question_index >= len(questions):
        return {"text": "정답 정보를 찾을 수 없습니다.", "inline_keyboard": []}

    q = questions[question_index]
    total = len(questions)

    text = (
        f"✅ 정답 ({question_index + 1}/{total})\n\n"
        f"Q. {q['question']}\n\n"
        f"A. {q.get('answer', '교재 복습 섹션을 참조하세요.')}"
    )
    if q.get("explanation"):
        text += f"\n\n💬 해설: {q['explanation']}"

    keyboard = []
    if question_index + 1 < total:
        keyboard.append([{
            "text": f"➡ 다음 문제 ({question_index + 2}/{total})",
            "callback_data": f"tbquiz:{video_id}:{question_index + 1}"
        }])

    return {"text": text, "inline_keyboard": keyboard}


# ---------------------------------------------------------------------------
# 섹션 개별 조회
# ---------------------------------------------------------------------------

def get_section_message(video_id: str, section_name: str) -> str:
    """특정 섹션의 텍스트를 반환한다."""
    md_path, sections = _load_textbook(video_id)
    if not sections:
        return f"❌ 교재를 찾을 수 없습니다. (ID: {video_id})"

    content = sections.get(section_name, "")
    if not content:
        available = ", ".join(k for k in sections if k in _SECTION_NAMES)
        return f"❌ '{section_name}' 섹션을 찾을 수 없습니다.\n사용 가능: {available}"

    title = _get_title_from_md(md_path) if md_path else video_id
    # 텔레그램 메시지 4096자 제한 고려
    truncated = content[:3500] + ("\n\n…(이하 생략, PDF에서 전체 확인)" if len(content) > 3500 else "")
    return f"📖 [{title}]\n\n{section_name}\n\n{truncated}"


def build_section_selector_buttons(video_id: str) -> List[List[Dict]]:
    """9개 섹션 선택 인라인 버튼을 2열로 반환한다."""
    short_names = {
        "한눈에 이해하기": "🗺 한눈에",
        "핵심 주장": "💡 핵심 주장",
        "내용을 쉽게 풀어 설명": "📝 풀어 설명",
        "핵심 논리": "🔗 핵심 논리",
        "화자의 전망과 주장": "🔭 전망",
        "핵심적으로 알아둘 것": "📌 알아둘 것",
        "한계와 생각할 점": "⚖ 한계",
        "검증 필요": "🔍 검증 필요",
        "복습": "🧠 복습",
    }
    buttons_flat = [
        {"text": short_names.get(s, s), "callback_data": f"tbsec:{video_id}:{s}"}
        for s in _SECTION_NAMES
    ]
    # 2열 배치
    keyboard = [buttons_flat[i:i+2] for i in range(0, len(buttons_flat), 2)]
    return keyboard


# ---------------------------------------------------------------------------
# 관련 교재 추천
# ---------------------------------------------------------------------------

def get_related_textbooks(video_id: str, n: int = 3) -> List[Dict[str, str]]:
    """같은 분류의 최근 완료 교재 n개를 반환한다 (자기 자신 제외)."""
    state = _read_state()
    records = state.get("records", state) if isinstance(state, dict) else {}
    target_class = records.get(video_id, {}).get("classification", "") if isinstance(records, dict) else ""

    # 파일 시스템으로 분류 fallback
    if not target_class:
        for subdir in _TEXTBOOKS_DIR.iterdir():
            if subdir.is_dir() and (subdir / f"{video_id}.md").is_file():
                target_class = subdir.name
                break

    all_books = _all_completed_textbooks()
    candidates = [
        b for b in all_books
        if b["video_id"] != video_id
        and (not target_class or b["classification"] == target_class)
    ]
    candidates.sort(key=lambda x: x.get("updated_at", ""), reverse=True)
    return candidates[:n]


def build_related_textbooks_message(video_id: str) -> Dict[str, Any]:
    """관련 교재 추천 메시지와 버튼을 반환한다."""
    related = get_related_textbooks(video_id)
    if not related:
        return {
            "text": "📚 관련 교재가 아직 없습니다.\n더 많은 영상으로 교재를 만들어보세요!",
            "inline_keyboard": []
        }

    lines = ["📚 관련 교재 추천\n"]
    keyboard = []
    for i, rec in enumerate(related, 1):
        title = rec["title"][:30] + ("…" if len(rec["title"]) > 30 else "")
        lines.append(f"{i}. {title}")
        keyboard.append([{
            "text": f"📖 {title}",
            "callback_data": f"tbview:{rec['video_id']}"
        }])

    return {
        "text": "\n".join(lines),
        "inline_keyboard": keyboard
    }


# ---------------------------------------------------------------------------
# 교재 목록 및 검색
# ---------------------------------------------------------------------------

def list_textbooks(page: int = 0, per_page: int = 5) -> Dict[str, Any]:
    """완료된 교재 목록을 페이지네이션해서 반환한다."""
    completed = _all_completed_textbooks()
    completed.sort(key=lambda x: x.get("updated_at", ""), reverse=True)
    total = len(completed)
    start = page * per_page
    end = start + per_page
    page_items = completed[start:end]

    if not page_items:
        return {
            "text": "📚 생성된 교재가 없습니다.",
            "inline_keyboard": [],
            "total": 0,
            "page": 0,
        }

    emoji_map = {"investment": "💰", "mixed": "📊", "general": "📝"}
    lines = [f"📚 교재 목록 ({start+1}~{min(end, total)} / 총 {total}개)\n"]
    keyboard = []
    for item in page_items:
        em = emoji_map.get(item["classification"], "📄")
        title = item["title"][:28] + ("…" if len(item["title"]) > 28 else "")
        lines.append(f"{em} {title}")
        keyboard.append([{
            "text": f"{em} {title}",
            "callback_data": f"tbview:{item['video_id']}"
        }])

    # 페이지 네비게이션
    nav = []
    if page > 0:
        nav.append({"text": "◀ 이전", "callback_data": f"tblist:{page-1}"})
    if end < total:
        nav.append({"text": "다음 ▶", "callback_data": f"tblist:{page+1}"})
    if nav:
        keyboard.append(nav)

    return {
        "text": "\n".join(lines),
        "inline_keyboard": keyboard,
        "total": total,
        "page": page,
    }


def search_textbooks(keyword: str) -> Dict[str, Any]:
    """교재 제목·내용에서 키워드를 검색해 결과를 반환한다."""
    if not keyword or len(keyword.strip()) < 2:
        return {
            "text": "🔍 검색어를 2자 이상 입력해주세요.",
            "inline_keyboard": [],
            "count": 0,
        }

    kw = keyword.strip().lower()
    all_books = _all_completed_textbooks()
    results = []

    for item in all_books:
        md_path = Path(item["path"])
        title = item["title"]
        title_match = kw in title.lower()
        content_match = False
        if not title_match:
            try:
                content_sample = md_path.read_text(encoding="utf-8")[:5000].lower()
                content_match = kw in content_sample
            except OSError:
                pass
        if title_match or content_match:
            results.append({**item, "title_match": title_match})

    results.sort(key=lambda x: (not x["title_match"], x.get("updated_at", "")), reverse=True)
    results = results[:8]

    if not results:
        return {
            "text": f"🔍 '{keyword}' 검색 결과가 없습니다.",
            "inline_keyboard": [],
            "count": 0,
        }

    emoji_map = {"investment": "💰", "mixed": "📊", "general": "📝"}
    lines = [f"🔍 '{keyword}' 검색 결과 {len(results)}건\n"]
    keyboard = []
    for item in results:
        em = emoji_map.get(item["classification"], "📄")
        title = item["title"][:28] + ("…" if len(item["title"]) > 28 else "")
        lines.append(f"{em} {title}")
        keyboard.append([{
            "text": f"{em} {title}",
            "callback_data": f"tbview:{item['video_id']}"
        }])

    return {
        "text": "\n".join(lines),
        "inline_keyboard": keyboard,
        "count": len(results),
    }


# ---------------------------------------------------------------------------
# 교재 요약 재전송 (tbview 콜백)
# ---------------------------------------------------------------------------

def build_textbook_summary_message(video_id: str) -> Dict[str, Any]:
    """교재 요약과 액션 버튼을 반환한다 (tbview 콜백 응답용)."""
    md_path, sections = _load_textbook(video_id)
    if not sections:
        return {
            "text": f"❌ 교재를 찾을 수 없습니다. (ID: {video_id})\n다시 생성하려면 /교재 명령을 사용하세요.",
            "inline_keyboard": []
        }

    title = _get_title_from_md(md_path) if md_path else video_id
    summary_section = sections.get("한눈에 이해하기", "")
    summary = re.sub(r"\s+", " ", summary_section).strip()[:300]
    if len(summary_section) > 300:
        summary += "…"

    text = (
        f"📘 {title}\n\n"
        f"{summary}\n\n"
        f"아래 버튼으로 원하는 섹션을 바로 확인하세요."
    )

    keyboard = build_section_selector_buttons(video_id)
    # 하단에 퀴즈 시작 버튼
    keyboard.append([
        {"text": "🧠 퀴즈 시작", "callback_data": f"tbquiz:{video_id}:0"},
        {"text": "📺 원본 영상", "url": f"https://www.youtube.com/watch?v={video_id}"},
    ])

    return {"text": text, "inline_keyboard": keyboard}


def get_clipboard_summary_message(video_id: str) -> Dict[str, Any]:
    """tbcopy 콜백 처리용: 1초 요약 복사 완성형 마크다운 텍스트를 반환한다."""
    md_path, _ = _load_textbook(video_id)
    if not md_path or not md_path.is_file():
        return {
            "text": f"❌ 교재를 찾을 수 없습니다. (ID: {video_id})",
            "inline_keyboard": [],
        }

    try:
        from scripts.knowledge_base.youtube_textbook_service import build_clipboard_summary
        title = _get_title_from_md(md_path)
        summary = build_clipboard_summary(str(md_path), title)
        if not summary:
            summary = f"📋 [{title}] 요약 정보를 불러올 수 없습니다."
    except Exception as exc:
        summary = f"❌ 요약 생성 실패: {exc}"

    return {
        "text": summary,
        "inline_keyboard": [[
            {"text": "📺 원본 영상 시청", "url": f"https://www.youtube.com/watch?v={video_id}"},
            {"text": "📑 섹션 전체 보기", "callback_data": f"tbview:{video_id}"},
        ]],
    }


def get_textbook_pdf_info(video_id: str) -> Optional[Dict[str, Any]]:
    """tbdownload 콜백 처리용: 완료된 교재의 PDF 파일 경로 및 표시 파일명을 반환한다."""
    state = _read_state()
    records = state.get("records", state) if isinstance(state, dict) else {}
    record = records.get(video_id, {}) if isinstance(records, dict) else {}
    pdf_path_str = record.get("pdf_path", "")

    if not pdf_path_str:
        for subdir in _TEXTBOOKS_DIR.iterdir():
            if subdir.is_dir() and not subdir.name.startswith("."):
                candidate = subdir / "pdf" / f"{video_id}.pdf"
                if candidate.is_file():
                    pdf_path_str = str(candidate)
                    break

    if not pdf_path_str:
        return None

    pdf_path = Path(pdf_path_str)
    if not pdf_path.is_file() or pdf_path.stat().st_size == 0:
        return None

    md_path, _ = _load_textbook(video_id)
    title = _get_title_from_md(md_path) if md_path else video_id

    from scripts.knowledge_base.youtube_textbook_service import build_textbook_file_name
    file_name = build_textbook_file_name(title, video_id, ext="pdf")

    return {
        "video_id": video_id,
        "title": title,
        "pdf_path": str(pdf_path),
        "file_name": file_name,
        "caption": f"[{title}] 9섹션 정본 교재 PDF",
    }


