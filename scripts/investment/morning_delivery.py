#!/usr/bin/env python3
"""
Morning Delivery — 매일 아침 상세 브리핑 PDF를 자동 생성하여 텔레그램으로 발송합니다.
"""
# ── 정본 환경 로드 (최상단에서 가장 먼저) ─────────────────────────
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from load_canonical_env import load_canonical_env
load_canonical_env("jiwoo_investing_bot")
# ──────────────────────────────────────────────────────────────────

import os
import json
import subprocess
from datetime import datetime

# ── 경로 설정 ──
_HERMES_ROOT = Path("/home/fred9303/.hermes")
BRIEFING_MD = _HERMES_ROOT / "docs" / "investment" / "detailed_briefing_20260915.md"
BRIEFING_PDF = _HERMES_ROOT / "docs" / "investment" / "detailed_briefing_20260915.pdf"
BRIEFING_TO_PDF = _HERMES_ROOT / "scripts" / "investment" / "briefing_to_pdf.py"

# ── 텔레그램 전송 설정 ──
TELEGRAM_API = "https://api.telegram.org/bot"
BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "5579592681")

DEFAULT_MESSAGE = """📊 **오늘의 상세 브리핑**

거시경제 연결 → SMC 시그널 → 실전 매매 체계 → 리스크 관리

5개 종목 + 금리/환율/원유 분석 포함
교육교재 스타일로 작성되었습니다."""


def generate_pdf() -> bool:
    try:
        result = subprocess.run(
            [sys.executable, str(BRIEFING_TO_PDF)],
            capture_output=True, text=True, timeout=120
        )
        return result.returncode == 0
    except Exception as e:
        print(f"PDF 생성 실패: {e}", file=sys.stderr)
        return False


def send_telegram(pdf_path: Path) -> bool:
    import requests
    try:
        with open(pdf_path, "rb") as f:
            files = {"document": (pdf_path.name, f, "application/pdf")}
            data = {"chat_id": CHAT_ID, "caption": DEFAULT_MESSAGE}
            resp = requests.post(f"{TELEGRAM_API}{BOT_TOKEN}/sendDocument", files=files, data=data, timeout=30)
        return resp.status_code == 200
    except Exception as e:
        print(f"텔레그램 전송 실패: {e}", file=sys.stderr)
        return False


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    print("브리핑 PDF 생성 중...")
    if not generate_pdf():
        print("PDF 생성 실패", file=sys.stderr)
        return 1
    
    if not BRIEFING_PDF.exists():
        print("PDF 파일이 생성되지 않음", file=sys.stderr)
        return 1

    if args.dry_run:
        print(f"DRY-RUN: {BRIEFING_PDF} 생성 완료")
        return 0

    print("텔레그램 전송 중...")
    if not send_telegram(BRIEFING_PDF):
        print("전송 실패", file=sys.stderr)
        return 1

    print("완료")
    return 0


if __name__ == "__main__":
    sys.exit(main())
