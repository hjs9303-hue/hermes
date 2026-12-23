#!/usr/bin/env python3
"""릴리즈형 교재 Markdown을 읽기 좋은 PDF로 변환한다."""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
STYLE = ROOT / "knowledge" / "textbooks" / "textbook-print.css"


def render_pdf(source: Path, output: Path | None = None) -> Path:
    source = source.resolve()
    output = (output or source.with_suffix(".pdf")).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    command = [
        "pandoc",
        str(source),
        "-o",
        str(output),
        "--from=markdown",
        "--resource-path",
        str(source.parent),
        "--pdf-engine=weasyprint",
        "--css",
        str(STYLE),
        "--metadata",
        "title=",
        "-V",
        "mainfont=Noto Sans CJK KR",
        "-V",
        "CJKmainfont=Noto Sans CJK KR",
    ]
    # Resolve relative figures beside the Markdown source, not beside the
    # repository root. Absolute CSS/output paths keep the shared renderer stable.
    subprocess.run(command, check=True, cwd=source.parent, timeout=60)
    return output


def validate_pdf(path: Path) -> None:
    """완료본으로 전달하기 전 최소 PDF 무결성을 확인한다."""
    if not path.is_file() or path.stat().st_size < 100:
        raise RuntimeError("PDF 파일이 없거나 비어 있습니다.")
    if not path.read_bytes()[:5].startswith(b"%PDF-"):
        raise RuntimeError("유효한 PDF 헤더가 없습니다.")
    try:
        import fitz
        document = fitz.open(path)
        try:
            if document.page_count < 1:
                raise RuntimeError("PDF 페이지가 없습니다.")
        finally:
            document.close()
    except ImportError:
        # 운영 이미지에 PyMuPDF가 없더라도 헤더·크기 검사는 반드시 한다.
        return


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    print(render_pdf(args.source, args.output))


if __name__ == "__main__":
    main()
