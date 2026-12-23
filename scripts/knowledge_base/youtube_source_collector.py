"""공통 YouTube 원천자료 수집기.

교재와 독서 리포트는 이 모듈이 반환한 자막 파일만 근거로 사용한다.
출력 형식은 각 파이프라인이 담당하고, 수집 방식과 원천 메타데이터는
한 곳에서 관리한다.
"""
from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path


def fetch_subtitles_with_ytdlp(video_id: str) -> tuple[str, str]:
    """Return (text, method); no video bytes are downloaded."""
    with tempfile.TemporaryDirectory(prefix="hermes-subs-") as temp_dir:
        output = str(Path(temp_dir) / "subtitle.%(ext)s")
        command = [
            "yt-dlp", "--skip-download", "--write-subs", "--write-auto-subs",
            "--sub-langs", "ko,ko-KR,en", "--sub-format", "vtt",
            "--no-warnings", "-o", output,
            f"https://www.youtube.com/watch?v={video_id}",
        ]
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=45, check=False)
        except (OSError, subprocess.SubprocessError):
            return "", "yt-dlp-subtitles"
        files = sorted(Path(temp_dir).glob("subtitle*.vtt"))
        if result.returncode != 0 or not files:
            return "", "yt-dlp-subtitles"
        raw = files[0].read_text(encoding="utf-8", errors="replace")
    lines: list[str] = []
    previous = ""
    for line in raw.splitlines():
        value = line.strip()
        if not value or value == "WEBVTT" or "-->" in value or value.isdigit() or value.startswith(("NOTE", "Kind:", "Language:")):
            continue
        value = re.sub(r"<[^>]+>", "", value)
        value = re.sub(r"&(?:amp|lt|gt);", " ", value).strip()
        if value and value != previous:
            lines.append(value)
            previous = value
    return "\n".join(lines), "yt-dlp-subtitles"
