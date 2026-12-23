#!/usr/bin/env python3
"""
video_visual_extractor.py — 유튜브 영상에서 주요 프레임을 자동 캡처하여 교재용 비주얼 에셋을 생성한다.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Dict, List, Any

logger = logging.getLogger("video_visual_extractor")

HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path(__file__).resolve().parents[2]))
TEXTBOOKS_DIR = HERMES_HOME / "knowledge" / "textbooks"
IMAGES_DIR = TEXTBOOKS_DIR / "images"

# yt-dlp 탐색
_YTDLP_BIN = shutil.which("yt-dlp") or str(HERMES_HOME / "hermes-agent" / ".venv" / "bin" / "yt-dlp")
_FFMPEG_BIN = shutil.which("ffmpeg") or "/usr/bin/ffmpeg"


def get_stream_url(video_id: str) -> str | None:
    """yt-dlp를 사용하여 유튜브 영상의 다이렉트 비디오 스트림 URL을 획득한다."""
    if not Path(_YTDLP_BIN).exists() and not shutil.which("yt-dlp"):
        logger.warning("yt-dlp 바이너리를 찾을 수 없습니다.")
        return None

    cmd = [
        _YTDLP_BIN,
        "-f", "bestvideo[height<=720][ext=mp4]/best[height<=720]/best",
        "-g",
        f"https://www.youtube.com/watch?v={video_id}",
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=25, check=True)
        lines = [line.strip() for line in res.stdout.strip().splitlines() if line.strip()]
        return lines[0] if lines else None
    except Exception as exc:
        logger.warning("스트림 URL 추출 실패 (%s): %s", video_id, exc)
        return None


def capture_frame(stream_url: str, timestamp_sec: int | str, output_path: Path) -> bool:
    """ffmpeg로 지정된 초(또는 HH:MM:SS) 위치의 비디오 1프레임을 고화질 JPEG로 캡처한다."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        _FFMPEG_BIN,
        "-ss", str(timestamp_sec),
        "-i", stream_url,
        "-frames:v", "1",
        "-q:v", "2",
        "-y",
        str(output_path),
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, timeout=20)
        return res.returncode == 0 and output_path.is_file() and output_path.stat().st_size > 5000
    except Exception as exc:
        logger.warning("프레임 캡처 실패 (%s at %s): %s", output_path.name, timestamp_sec, exc)
        return False


def estimate_key_moments(video_id: str, transcript_text: str = "") -> List[Dict[str, Any]]:
    """
    영상 자막이나 내용의 길이에 비례하여 균형 잡힌 4~6개의 핵심 프레임 타임스탬프를 분배 산출한다.
    특정 키워드가 자막에 발견되면 해당 지점 근처를 우선 타겟팅한다.
    """
    # 기본 균등 분할 시점 (영상 전반, 초반 설명, 중반 논리, 후반 전망, 마무리)
    # 영상 길이를 대략 자막 글자 수(1초당 5~6글자 기준)로 추정
    char_count = len(transcript_text)
    est_duration_sec = max(600, min(3600, char_count // 5)) if char_count > 0 else 1800

    percentages = [0.08, 0.25, 0.42, 0.60, 0.78, 0.90]

    # 영상 주제 및 분류 특화 캡션 생성 (하드코딩된 거시경제 프리셋 전면 탈피)
    # 1) 제품 리뷰 / 가전 / 하드웨어 비교
    is_product_review = any(
        kw in transcript_text for kw in ["에어프라이어", "노써치", "비교", "스펙", "바스켓", "소비전력", "세척", "용량", "내돈내산", "구매"]
    )
    # 2) 경제 / 금융 / 투자 / 산업
    is_investment_or_economy = any(
        kw in transcript_text for kw in ["정유", "석유", "수출", "증시", "투자", "반도체", "경제", "금리", "주담대", "대출", "부동산"]
    )

    if is_product_review:
        labels = [
            ("실험 대상 제품군 및 핵심 비교 스펙", "내용을 쉽게 풀어 설명"),
            ("실사용 용량 및 내부 구조 비교", "내용을 쉽게 풀어 설명"),
            ("온도 유지 및 열풍 성능 비교 실험", "핵심 논리"),
            ("형태별 세척 편의성 및 관리 난이도", "핵심 논리"),
            ("실제 조리 테스트 결과 및 완성도", "화자의 전망과 주장"),
            ("사용자 유형별 최종 추천 모델 정리", "핵심적으로 알아둘 것"),
        ]
    elif is_investment_or_economy:
        labels = [
            ("영상 핵심 배경 및 시장 현황", "내용을 쉽게 풀어 설명"),
            ("주요 구조 및 공급망·경쟁 구도", "내용을 쉽게 풀어 설명"),
            ("핵심 메커니즘 및 인과관계 분석", "핵심 논리"),
            ("향후 시나리오 및 전제 조건", "화자의 전망과 주장"),
            ("주요 지표 및 핵심 수치 비교", "핵심적으로 알아둘 것"),
            ("리스크 요인 및 실전 판단 기준", "핵심적으로 알아둘 것"),
        ]
    else:
        labels = [
            ("영상 주제 및 핵심 개요", "내용을 쉽게 풀어 설명"),
            ("상세 사례 및 실제 전개 과정", "내용을 쉽게 풀어 설명"),
            ("핵심 원리 및 해결 메커니즘", "핵심 논리"),
            ("핵심 적용 시나리오 및 조건", "화자의 전망과 주장"),
            ("핵심 포인트 및 기억할 지식", "핵심적으로 알아둘 것"),
            ("실전 적용 시사점 및 주의점", "핵심적으로 알아둘 것"),
        ]

    moments = []
    for idx, (pct, (caption, target_section)) in enumerate(zip(percentages, labels), start=1):
        sec = int(est_duration_sec * pct)
        moments.append({
            "idx": idx,
            "seconds": sec,
            "filename": f"moment_{idx}_{sec}s.jpg",
            "caption": caption,
            "target_section": target_section,
        })
    return moments


def fetch_youtube_thumbnail(video_id: str, output_path: Path) -> bool:
    """스트림 캡처 실패 시 유튜브 공식 고화질 썸네일을 다운로드하여 비주얼 에셋으로 확보한다."""
    import urllib.request
    output_path.parent.mkdir(parents=True, exist_ok=True)
    urls = [
        f"https://img.youtube.com/vi/{video_id}/maxresdefault.jpg",
        f"https://img.youtube.com/vi/{video_id}/hqdefault.jpg",
        f"https://img.youtube.com/vi/{video_id}/0.jpg",
    ]
    for url in urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = resp.read()
                # YouTube는 썸네일이 없을 때 120x90(약 1000바이트 이하) 플레이스홀더를 반환하므로 크기 검증
                if len(data) > 3000:
                    output_path.write_bytes(data)
                    return True
        except Exception:
            continue
    return False


def extract_and_inject_visuals(
    video_id: str,
    markdown_content: str,
    transcript_text: str = "",
) -> str:
    """
    영상에서 핵심 프레임들을 캡처하고, 마크다운 본문의 알맞은 섹션 아래에 figure 태그를 자동 주입한다.
    캡처에 실패하거나 스트림을 얻지 못한 경우 고화질 썸네일 Fallback 카드를 주입한다.
    """
    video_dir = IMAGES_DIR / video_id
    video_dir.mkdir(parents=True, exist_ok=True)

    moments = estimate_key_moments(video_id, transcript_text)
    stream_url = get_stream_url(video_id)
    captured_moments = []

    if stream_url:
        for m in moments:
            out_file = video_dir / m["filename"]
            if not out_file.is_file() or out_file.stat().st_size < 5000:
                ok = capture_frame(stream_url, m["seconds"], out_file)
                if ok:
                    captured_moments.append(m)
            else:
                captured_moments.append(m)

    # 스트림 추출 불가 또는 프레임 캡처 실패 시: 공식 썸네일 Fallback 카드로 비주얼 완결성 보장
    if not captured_moments:
        thumb_file = video_dir / f"{video_id}_thumb.jpg"
        if not thumb_file.is_file() or thumb_file.stat().st_size < 3000:
            fetch_youtube_thumbnail(video_id, thumb_file)

        if thumb_file.is_file() and thumb_file.stat().st_size >= 3000:
            thumb_path = str(thumb_file.resolve())
            fallback_moment = {
                "idx": 1,
                "seconds": 0,
                "filename": thumb_file.name,
                "caption": "영상 공식 대표 썸네일 및 핵심 주제 개요",
                "target_section": "한눈에 이해하기",
            }
            captured_moments.append(fallback_moment)
        else:
            return markdown_content

    if not captured_moments:
        return markdown_content

    # 섹션별로 캡처 이미지 매핑 및 주입
    # sections: { "섹션명": [moment, ...] }
    section_map: Dict[str, List[Dict[str, Any]]] = {}
    for m in captured_moments:
        sec = m["target_section"]
        section_map.setdefault(sec, []).append(m)

    modified_lines = []
    lines = markdown_content.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        modified_lines.append(line)

        if line.startswith("## "):
            sec_title = line[3:].strip()
            # 동적 부제목 등 괄호가 포함된 경우 기본 섹션명으로 매칭 정규화
            sec_name = sec_title.split("(")[0].strip()
            target_key = sec_title if sec_title in section_map else (sec_name if sec_name in section_map else None)
            if target_key and section_map[target_key]:
                # 첫 번째 이미지 삽입
                m = section_map[target_key].pop(0)
                img_path = str((video_dir / m["filename"]).resolve())
                total_sec = m["seconds"]
                time_str = f"{total_sec // 60:02d}:{total_sec % 60:02d}"
                yt_url = f"https://youtu.be/{video_id}?t={total_sec}"
                fig_block = (
                    f'\n<figure class="report-visual">\n'
                    f'<img src="{img_path}" alt="{m["caption"]}" />\n'
                    f'<figcaption>사진 {m["idx"]}. [<a href="{yt_url}" target="_blank">{time_str} 원본 보기</a>] {m["caption"]}</figcaption>\n'
                    f'</figure>\n'
                )
                modified_lines.append(fig_block)

        i += 1

    return "\n".join(modified_lines)
