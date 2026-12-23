#!/usr/bin/env python3
"""
헤르메스 투자 및 모닝 브리핑용 고화질 카드뉴스 이미지 생성 엔진.
정사각형(1080x1080) 규격으로 다크 오로라 테마 카드 이미지를 생성한다.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import List, Optional
from PIL import Image, ImageDraw, ImageFont

FONT_TITLE_PATH = "/usr/share/fonts/truetype/nanum/NanumSquareB.ttf"
FONT_BODY_PATH = "/usr/share/fonts/truetype/nanum/NanumSquareR.ttf"
FONT_BOLD_PATH = "/usr/share/fonts/truetype/nanum/NanumSquareRoundB.ttf"


def _wrap_text(text: str, font: ImageFont.FreeTypeFont, max_width: int, draw: ImageDraw.ImageDraw) -> List[str]:
    """긴 문자열을 지정된 픽셀 너비에 맞춰 줄바꿈한다."""
    lines: List[str] = []
    paragraphs = text.split("\n")
    for para in paragraphs:
        if not para.strip():
            lines.append("")
            continue
        cur_line = ""
        for word in para.split(" "):
            test_line = f"{cur_line} {word}".strip() if cur_line else word
            bbox = draw.textbbox((0, 0), test_line, font=font)
            if (bbox[2] - bbox[0]) <= max_width:
                cur_line = test_line
            else:
                if cur_line:
                    lines.append(cur_line)
                cur_line = word
        if cur_line:
            lines.append(cur_line)
    return lines


def render_card_image(
    title: str,
    category: str,
    items: List[str],
    card_index: int = 1,
    total_cards: int = 1,
    footer_text: str = "HERMES 개인 AI 연구소",
) -> Image.Image:
    """단일 1080x1080 카드뉴스 이미지를 렌더링하여 반환한다."""
    width, height = 1080, 1080
    bg_color = (11, 15, 25)  # #0b0f19
    img = Image.new("RGB", (width, height), color=bg_color)
    draw = ImageDraw.Draw(img)

    # 1. 상단 그라디언트/오로라 효과 시뮬레이션 (원형 소프트 글로우)
    glow_color = (37, 99, 235, 45)  # #2563eb
    glow_img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow_img)
    glow_draw.ellipse([(-100, -100), (600, 500)], fill=(37, 99, 235, 40))
    glow_draw.ellipse([(600, 700), (1200, 1200)], fill=(16, 185, 129, 25))
    img.paste(Image.alpha_composite(Image.new("RGBA", (width, height), (11, 15, 25, 255)), glow_img).convert("RGB"))
    draw = ImageDraw.Draw(img)

    # 폰트 로드
    font_category = ImageFont.truetype(FONT_BOLD_PATH, 28)
    font_title = ImageFont.truetype(FONT_TITLE_PATH, 54)
    font_body = ImageFont.truetype(FONT_BODY_PATH, 32)
    font_bold = ImageFont.truetype(FONT_BOLD_PATH, 34)
    font_footer = ImageFont.truetype(FONT_BODY_PATH, 24)
    font_page = ImageFont.truetype(FONT_BOLD_PATH, 28)

    # 2. 상단 카테고리 뱃지 & 페이지 인디케이터
    badge_bg = (30, 41, 59)
    badge_text_color = (96, 165, 250)
    draw.rounded_rectangle([70, 70, 70 + len(category) * 28 + 40, 124], radius=16, fill=badge_bg)
    draw.text((90, 82), category, font=font_category, fill=badge_text_color)

    # 페이지 번호 (우측 상단)
    page_str = f"{card_index} / {total_cards}"
    draw.text((920, 82), page_str, font=font_page, fill=(148, 163, 184))

    # 3. 메인 타이틀
    title_lines = _wrap_text(title, font_title, 940, draw)
    y_cursor = 160
    for line in title_lines:
        draw.text((70, y_cursor), line, font=font_title, fill=(255, 255, 255))
        y_cursor += 70

    # 구분선
    y_cursor += 15
    draw.line([(70, y_cursor), (1010, y_cursor)], fill=(51, 65, 85), width=2)
    y_cursor += 45

    # 4. 카드 본문 항목 박스
    max_text_width = 860
    for item in items:
        if y_cursor > 900:
            break
        # 항목 박스 배경
        box_y_start = y_cursor
        item_lines = _wrap_text(item, font_body, max_text_width, draw)
        box_height = len(item_lines) * 48 + 36

        draw.rounded_rectangle(
            [70, box_y_start, 1010, box_y_start + box_height],
            radius=16,
            fill=(26, 34, 53),
            outline=(51, 65, 85),
            width=1,
        )
        # 왼쪽 악센트 바
        draw.rounded_rectangle(
            [70, box_y_start, 78, box_y_start + box_height],
            radius=4,
            fill=(59, 130, 246),
        )

        line_y = box_y_start + 18
        for l_idx, l_txt in enumerate(item_lines):
            # 첫 줄은 약간 더 밝게
            color = (248, 250, 252) if l_idx == 0 else (203, 213, 225)
            draw.text((105, line_y), l_txt, font=font_body, fill=color)
            line_y += 48

        y_cursor += box_height + 24

    # 5. 하단 푸터
    draw.line([(70, 990), (1010, 990)], fill=(30, 41, 59), width=1)
    draw.text((70, 1012), footer_text, font=font_footer, fill=(100, 116, 139))
    draw.text((850, 1012), "HERMES BRIEF", font=font_footer, fill=(71, 85, 105))

    return img


def generate_card_news_from_sections(
    title: str,
    sections: List[dict],
    output_dir: str = "/tmp/card_news",
) -> List[str]:
    """섹션 리스트를 받아 다중 카드뉴스 이미지 파일로 저장하고 경로 목록을 반환한다."""
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    total = len(sections)
    saved_paths: List[str] = []

    for idx, sec in enumerate(sections, 1):
        sec_title = sec.get("title", title)
        sec_category = sec.get("category", "투자 브리핑")
        sec_items = sec.get("items", [])

        img = render_card_image(
            title=sec_title,
            category=sec_category,
            items=sec_items,
            card_index=idx,
            total_cards=total,
        )
        file_path = os.path.join(output_dir, f"card_{idx:02d}.png")
        img.save(file_path, "PNG", quality=95)
        saved_paths.append(file_path)

    return saved_paths


if __name__ == "__main__":
    sample_sections = [
        {
            "category": "글로벌 시황",
            "title": "미국 증시 관세 조정 및 안도 랠리",
            "items": [
                "철강·알루미늄 50% 관세 유지 속 파생제품 면제 및 신고 간소화",
                "국채 금리 안정세와 저가 매수세 유입으로 지수 갭상승 마감",
                "지정학적 리스크 잔존으로 분할 매수 원칙 엄수 필요",
            ],
        },
        {
            "category": "투자 전략",
            "title": "무한매수 4.0 및 VR 실전 대응",
            "items": [
                "TQQQ 전반전 0.5회분 LOC 및 지정가 +10% 익절 자동 설정",
                "SOXL 적정 밴드 내 관망 유지 (변동성 지표 확인)",
                "원화 기준 대기 현금 30% 보존으로 기습 하락 대비",
            ],
        },
    ]
    paths = generate_card_news_from_sections("헤르메스 모닝 투자 브리핑", sample_sections)
    print(f"Generated {len(paths)} cards: {paths}")
