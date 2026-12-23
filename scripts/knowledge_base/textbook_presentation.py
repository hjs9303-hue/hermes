"""교재 제작 후 텔레그램 카드뉴스, 인라인 액션 버튼, 요약 브리핑 및 복습 리포트 생성 전담 모듈.

책임:
1. 텔레그램 메시지/카드뉴스 텍스트 및 버튼 뷰 조립
2. 마크다운 원고에서 1초 요약, 3줄 브리핑, 클립보드 복사용 텍스트 추출
3. 멀티미디어 카드뉴스 앨범/순차 전송 오케스트레이션
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
from pathlib import Path
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)

HERMES_HOME = Path(__file__).resolve().parent.parent.parent


def extract_complete_sentences(text: str, max_chars: int = 240, max_sentences: int = 3) -> str:
    """문장 종결 부호(. ! ?)를 온전히 보존하며 문장 단위로 추출한다.

    글자 수 슬라이싱으로 문장 중간이 잘리거나 '…'로 끝나는 결함을 방지한다.
    """
    cleaned = re.sub(r"\s+", " ", text).strip()
    if not cleaned:
        return ""
    sentences = re.findall(r"[^.!?]+[.!?]+", cleaned)
    if not sentences:
        return cleaned[:max_chars].strip()

    collected = []
    cur_len = 0
    for s in sentences:
        s = s.strip()
        if not s:
            continue
        if len(collected) >= max_sentences:
            break
        if collected and (cur_len + len(s) + 1 > max_chars):
            break
        collected.append(s)
        cur_len += len(s) + 1

    return " ".join(collected) if collected else sentences[0].strip()


def parse_markdown_sections(markdown_path: str) -> dict[str, str]:
    """교재 마크다운에서 섹션별 텍스트를 추출하며 HTML 비주얼 태그를 안전하게 정제한다."""
    try:
        text = Path(markdown_path).read_text(encoding="utf-8")
    except OSError:
        return {}

    sections: dict[str, str] = {}
    current = ""
    chunks: list[str] = []
    for line in text.splitlines():
        if line.startswith("## "):
            if current:
                sections[current] = "\n".join(chunks).strip()
            current, chunks = line[3:].strip(), []
        elif current and not line.startswith(("---", "title:", "channel:", "video_id:", "format:")):
            if not line.strip().startswith(("<figure", "<img", "<figcaption", "</figure")):
                chunks.append(line.strip())
    if current:
        sections[current] = "\n".join(chunks).strip()
    return sections


def build_quick_briefing_card(markdown_path: str, title: str) -> str:
    """모바일 텔레그램에서 1초 만에 핵심을 파악할 수 있는 핵심 3줄 요약 카드를 생성한다."""
    sections = parse_markdown_sections(markdown_path)
    if not sections:
        return ""

    claim = sections.get("핵심 주장", "").strip()
    claim_first = [p.strip() for p in claim.split("\n\n") if p.strip()][0] if claim else ""
    claim_short = extract_complete_sentences(claim_first, max_chars=180, max_sentences=2)

    logic = sections.get("핵심 논리", "").strip()
    if "[인과 관계 요약 구조]" in logic:
        causal = logic.split("[인과 관계 요약 구조]", 1)[1].strip()
        lines = [l.strip() for l in causal.splitlines() if l.strip()]
        mechanism_short = " / ".join(lines[:3])
    else:
        logic_first = [p.strip() for p in logic.split("\n\n") if p.strip()][0] if logic else ""
        mechanism_short = extract_complete_sentences(logic_first, max_chars=180, max_sentences=2)

    outlook = sections.get("화자의 전망과 주장", "").strip()
    outlook_first = [p.strip() for p in outlook.split("\n\n") if p.strip()][0] if outlook else ""
    outlook_short = extract_complete_sentences(outlook_first, max_chars=180, max_sentences=2)

    return (
        f"🎯 [{title}] 핵심 3줄 요약 카드\n\n"
        f"1️⃣ 핵심 결론: {claim_short or '본문 참조'}\n"
        f"2️⃣ 인과 원리: {mechanism_short or '본문 참조'}\n"
        f"3️⃣ 시장 전망: {outlook_short or '본문 참조'}"
    )


def build_learning_report(markdown_path: str, title: str) -> str:
    """검증 완료 원고에서만 짧은 복습 리포트를 만든다.

    원고의 섹션을 재배열·축약할 뿐 새로운 사실이나 투자 판단은 추가하지 않는다.
    """
    sections = parse_markdown_sections(markdown_path)
    if not sections:
        return ""

    def brief(name: str) -> str:
        value = sections.get(name, "").strip()
        if not value:
            return "교재 본문에서 해당 내용을 확인해 주세요."
        return extract_complete_sentences(value, max_chars=280, max_sentences=3)

    card = build_quick_briefing_card(markdown_path, title)
    card_prefix = f"{card}\n\n---\n\n" if card else ""

    return (
        f"{card_prefix}📘 {title} 학습 리포트\n\n"
        f"1. 핵심 주장\n{brief('핵심 주장')}\n\n"
        f"2. 꼭 알아둘 것\n{brief('핵심적으로 알아둘 것')}\n\n"
        f"3. 한계와 생각할 점\n{brief('한계와 생각할 점')}\n\n"
        f"복습 안내\n{brief('복습')}"
    )


def build_clipboard_summary(markdown_path: str, title: str) -> str:
    """노션·옵시디언·메모장 등에 1초 만에 붙여넣기 할 수 있는 완성형 마크다운 요약 클립을 생성한다."""
    sections = parse_markdown_sections(markdown_path)
    if not sections:
        return ""

    def get_sec(name: str) -> str:
        val = sections.get(name, "").strip()
        return val if val else "내용 없음"

    return (
        f"📋 **[{title}] 핵심 요약 노트**\n\n"
        f"**1. 핵심 결론**\n{get_sec('핵심 주장')}\n\n"
        f"**2. 핵심 논리 메커니즘**\n{get_sec('핵심 논리')}\n\n"
        f"**3. 필수 기억 개념 & 팩트**\n{get_sec('핵심적으로 알아둘 것')}\n\n"
        f"**4. 전망 및 고려할 점**\n{get_sec('화자의 전망과 주장')}\n"
    )


def build_textbook_action_buttons(video_id: str, markdown_path: str = "") -> list:
    """교재 학습 후 원본 영상 바로보기 및 언급된 주요 종목 차트 분석 인라인 버튼 생성"""
    buttons = [
        [{"text": "📺 유튜브 원본 영상 시청", "url": f"https://www.youtube.com/watch?v={video_id}"}]
    ]

    # 영상 분류(classification) 확인: investment 또는 mixed 영상인 경우에만 차트/타점 버튼 노출
    classification = "general"
    if markdown_path and Path(markdown_path).is_file():
        try:
            for line in Path(markdown_path).read_text(encoding="utf-8").splitlines()[:15]:
                if line.startswith("classification:"):
                    classification = line.split(":", 1)[1].strip().strip('"\'')
                    break
        except OSError:
            pass

    # 차트 기능 단일 정본(SSOT) 모듈 연결: 투자/경제 영상에만 주식 차트 및 매매 타점 연결점 제공
    if classification in ("investment", "mixed"):
        buttons.append([
            {"text": "📊 주요 종목 차트 4종 분석", "callback_data": "chart_view:pick:MAIN"},
            {"text": "🎯 코스피 타점 브리핑", "callback_data": "strategy:005930"},
        ])

    # 생성 이후 편의 기능 버튼 (이해 보조 중심)
    buttons.append([
        {"text": "⚡ 30초 핵심 요약", "callback_data": f"tbsummary:{video_id}"},
        {"text": "🔍 왜 생겼나? (원리)", "callback_data": f"tbmechanism:{video_id}"},
    ])
    buttons.append([
        {"text": "💼 내 투자와 연결점", "callback_data": f"tbtakeaway:{video_id}"},
        {"text": "📥 PDF 다운로드", "callback_data": f"tbdownload:{video_id}"},
    ])
    buttons.append([
        {"text": "📋 1초 요약 복사", "callback_data": f"tbcopy:{video_id}"},
        {"text": "📑 섹션별 전체보기", "callback_data": f"tbview:{video_id}"},
    ])
    buttons.append([
        {"text": "🌐 유튜브 원본 영상 바로보기 ↗", "url": f"https://youtu.be/{video_id}"},
    ])

    return buttons


def build_textbook_retry_buttons(video_id: str) -> dict:
    """실패 시 즉시 재시도할 수 있는 인라인 키보드 생성"""
    return {"inline_keyboard": [[
        {"text": "🔁 교재 다시 시도", "callback_data": f"tb_retry:{video_id}"},
    ]]}


async def send_textbook_card_news(
    video_id: str, title: str, chat_id: str | int, token: str = "", markdown_path: str = ""
) -> bool:
    """교재 대표 캡처 사진들을 묶어 원고 요약 텍스트와 함께 텔레그램 카드뉴스 앨범으로 전송한다."""
    if not token:
        token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        chat_id_str = str(chat_id)
        profile_map = {
            "5579592681": "/home/fred9303/.hermes/profiles/jiwoo_hermes_bot/.env",
        }
        env_path = profile_map.get(chat_id_str)
        if not env_path:
            env_path = HERMES_HOME / "profiles" / "hermes_antigravity_bot" / ".env"
        if Path(env_path).is_file():
            for line in Path(env_path).read_text().splitlines():
                if line.startswith("TELEGRAM_BOT_TOKEN="):
                    token = line.split("=", 1)[1].strip()
                    break

    if not token or not chat_id:
        return False

    images_dir = HERMES_HOME / "knowledge" / "textbooks" / "images" / video_id
    if not images_dir.is_dir():
        return False

    candidates = sorted(list(images_dir.glob("moment_*.jpg")) or list(images_dir.glob("*.jpg")))
    content_images = [p for p in candidates if not p.name.startswith("cover_")]
    if len(content_images) < 2:
        content_images = candidates
    if not content_images:
        return False

    selected = content_images[:6]
    total_cards = len(selected)

    sections = parse_markdown_sections(markdown_path)

    def extract_complete_section_card(sec_name: str, max_chars: int = 380) -> str:
        raw_text = sections.get(sec_name, "").strip()
        if not raw_text:
            return ""

        if "[인과 관계 요약 구조]" in raw_text:
            causal = raw_text.split("[인과 관계 요약 구조]", 1)[1].strip()
            lines = [l.strip() for l in causal.splitlines() if l.strip()]
            selected_causal = []
            cur_len = 0
            for l in lines:
                if cur_len + len(l) + 1 > max_chars:
                    break
                selected_causal.append(l)
                cur_len += len(l) + 1
            if selected_causal:
                return "\n".join(selected_causal)

        top_items = re.split(r"\n(?=\d+\.\s+)", raw_text)
        if len(top_items) > 1 and re.match(r"^\d+\.\s+", top_items[0].strip()):
            selected_items = []
            cur_len = 0
            for item in top_items:
                item_clean = item.strip()
                if len(item_clean) <= max_chars:
                    if cur_len + len(item_clean) + 2 <= max_chars:
                        selected_items.append(item_clean)
                        cur_len += len(item_clean) + 2
                    else:
                        break
                else:
                    sub_lines = [l.strip() for l in item_clean.splitlines() if l.strip()]
                    sub_sel = []
                    sub_len = 0
                    for sl in sub_lines:
                        if sub_len + len(sl) + 1 <= max_chars:
                            sub_sel.append(sl)
                            sub_len += len(sl) + 1
                        else:
                            break
                    if sub_sel and not selected_items:
                        selected_items.append("\n".join(sub_sel))
                    break
            if selected_items:
                return "\n\n".join(selected_items)

        cleaned = re.sub(r"\s+", " ", raw_text).strip()
        sentences = re.findall(r"[^.!?]+[.!?]+", cleaned)
        if not sentences:
            return cleaned[:max_chars].strip()

        collected = []
        cur_len = 0
        for s in sentences:
            s = s.strip()
            if not s:
                continue
            if collected and (cur_len + len(s) + 1 > max_chars):
                break
            collected.append(s)
            cur_len += len(s) + 1

        return " ".join(collected) if collected else sentences[0].strip()

    section_candidates = [
        ("📌", "핵심 주장", extract_complete_section_card("핵심 주장", 380) or extract_complete_section_card("한눈에 이해하기", 380)),
        ("💡", "핵심 논리", extract_complete_section_card("핵심 논리", 380) or extract_complete_section_card("내용을 쉽게 풀어 설명", 380)),
        ("🔍", "꼭 알아둘 팩트", extract_complete_section_card("핵심적으로 알아둘 것", 380)),
        ("📈", "화자의 전망", extract_complete_section_card("화자의 전망과 주장", 380)),
        ("⚖️", "한계와 시사점", extract_complete_section_card("한계와 생각할 점", 380)),
        ("🎯", "핵심 복습 포인트", extract_complete_section_card("복습", 380)),
    ]

    valid_sections = [(icon, label, txt) for icon, label, txt in section_candidates if txt]
    if not valid_sections:
        valid_sections = [("📌", "요약", f"[{title[:30]}]")]

    captions = []
    for idx in range(total_cards):
        if idx < len(valid_sections):
            icon, label, txt = valid_sections[idx]
            captions.append(f"{icon} [카드 {idx+1}/{total_cards}] {label}\n{txt}")
        else:
            captions.append(f"[{title[:30]}] 카드뉴스 {idx+1}/{total_cards}")

    import aiohttp
    success_count = 0
    url = f"https://api.telegram.org/bot{token}/sendPhoto"

    try:
        async with aiohttp.ClientSession() as session:
            for idx, img_path in enumerate(selected):
                cap = captions[idx]
                data = aiohttp.FormData()
                data.add_field("chat_id", str(chat_id))
                data.add_field("caption", cap)
                data.add_field("photo", open(img_path, "rb"), filename=img_path.name, content_type="image/jpeg")

                async with session.post(url, data=data, timeout=aiohttp.ClientTimeout(total=20)) as resp:
                    res_json = await resp.json()
                    if res_json.get("ok"):
                        success_count += 1
                await asyncio.sleep(0.3)

        return success_count > 0
    except Exception as exc:
        logger.warning("카드뉴스 전송 실패 (%s): %s", video_id, exc)
        return False
