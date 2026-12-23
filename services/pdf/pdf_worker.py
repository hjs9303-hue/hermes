#!/usr/bin/env python3
"""
pdf_worker.py — PDF/OCR 분석 워커.
run_pdf_analysis()를 실행하고 결과를 nas_learnings/canonical_text/pdf_analysis/에 저장.
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger("pdf_worker")

HERMES_HOME = Path("/home/fred9303/.hermes")
if str(HERMES_HOME) not in sys.path:
    sys.path.insert(0, str(HERMES_HOME))

from libs.pdf.analysis.run_pdf_analysis import run_pdf_analysis


def process_once(doc_name: str, doc_content: str) -> dict:
    result = run_pdf_analysis(doc_name=doc_name, doc_content=doc_content)
    status = result.get("status") or "unknown"
    logger.info("pdf processed: doc_name=%s status=%s", doc_name, status)
    return result


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description="pdf worker")
    parser.add_argument("--doc_name", required=True)
    parser.add_argument("--doc_content", required=True)
    args = parser.parse_args()

    result = process_once(args.doc_name, args.doc_content)
    print(result)
    return 0 if str(result.get("status", "")).startswith("saved") else 1


if __name__ == "__main__":
    raise SystemExit(main())
