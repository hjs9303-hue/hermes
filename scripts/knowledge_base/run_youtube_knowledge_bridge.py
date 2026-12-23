#!/usr/bin/env python3
"""
run_youtube_knowledge_bridge.py — 지식화 브리지 랩퍼 (deprecated)

이 파일은 youtube_pipeline.py bridge 명령으로 대체되었습니다.
역할: youtube_pipeline.py bridge 위委托 호출.

사용법 (권장):
    python youtube_pipeline.py bridge --limit 50
    python youtube_pipeline.py bridge --dry-run

하위 호환:
    python run_youtube_knowledge_bridge.py [--limit N] [--dry-run]
    --video-id는 미지원이며 의도하지 않은 일괄 실행을 막기 위해 거부합니다.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# youtube_pipeline.py 가 있는 디렉터리 추가
_SCRIPTS_KB = Path(__file__).resolve().parent
if str(_SCRIPTS_KB) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_KB))

from youtube_pipeline import cmd_bridge  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="지식화 브리지 (deprecated → youtube_pipeline.py bridge)")
    parser.add_argument("--video-id", default=None, help="미지원: 지정 시 일괄 실행을 차단")
    parser.add_argument("--limit", type=int, default=5, help="최대 처리 수 (안전 기본값 5)")
    parser.add_argument("--dry-run", action="store_true", help="실행 없이 대상만 나열")
    args = parser.parse_args()

    if args.video_id is not None:
        parser.error("--video-id is not supported by the bridge; refusing an unscoped batch")

    result = cmd_bridge(limit=args.limit, dry_run=args.dry_run)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
