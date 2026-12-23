#!/usr/bin/env python3
"""
youtube_worker.py — 유튜브 분석 워커.
youtube_assets 1건을 받아 run_youtube_analysis() → youtube_storage_writer.save_youtube_asset() 실행.
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger("youtube_worker")

HERMES_HOME = Path("/home/fred9303/.hermes")
if str(HERMES_HOME) not in sys.path:
    sys.path.insert(0, str(HERMES_HOME))

from libs.youtube.analysis.run_youtube_analysis import run_youtube_analysis
from libs.youtube.analysis.youtube_storage_writer import save_youtube_asset
from scripts.knowledge_base.youtube_knowledge_bridge import save_youtube_asset_to_knowledge


def process_once(video_id: str, transcript: str = "", summary: str = "", title: str = "") -> dict:
    result = run_youtube_analysis(
        video_id=video_id,
        transcript=transcript,
        summary=summary,
        title=title,
        bridge_fn=save_youtube_asset_to_knowledge,
    )
    status = result.get("status") or "unknown"
    logger.info("youtube processed: video_id=%s status=%s", video_id, status)
    return result


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description="youtube worker")
    parser.add_argument("--video_id", required=True)
    parser.add_argument("--transcript", default="")
    parser.add_argument("--summary", default="")
    parser.add_argument("--title", default="")
    args = parser.parse_args()

    result = process_once(args.video_id, args.transcript, args.summary, args.title)
    print(result)
    return 0 if str(result.get("status", "")).startswith("saved") or result.get("status") == "skipped" or result.get("status") == "SUCCESS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
