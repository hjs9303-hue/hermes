#!/usr/bin/env python3
"""HWP -> PDF 변환기. LibreOffice headless 사용. 원본 추적 메타 포함."""
from __future__ import annotations

import subprocess, shutil, json
from pathlib import Path
from dataclasses import dataclass, asdict
from datetime import datetime

HWP_EXT = {'.hwp', '.hwpx'}
LIBREOFFICE = shutil.which('libreoffice') or shutil.which('soffice')


@dataclass
class ConversionResult:
    original_path: str
    original_type: str
    converted_path: str
    converted_type: str = "pdf"
    success: bool = False
    error: str = ""
    page_count: int = 0
    converted_at: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def convert_to_pdf(path: Path) -> ConversionResult:
    if path.suffix.lower() not in HWP_EXT:
        return ConversionResult(
            original_path=str(path),
            original_type=path.suffix.lower().lstrip('.'),
            converted_path="",
            error="not_hwp"
        )

    if not LIBREOFFICE:
        return ConversionResult(
            original_path=str(path),
            original_type=path.suffix.lower().lstrip('.'),
            converted_path="",
            error="libreoffice_not_installed"
        )

    outdir = path.parent
    proc = subprocess.run(
        [LIBREOFFICE, '--headless', '--convert-to', 'pdf', '--outdir', str(outdir), str(path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
     timeout=60)

    result = ConversionResult(
        original_path=str(path),
        original_type=path.suffix.lower().lstrip('.'),
        converted_path="",
        converted_type="pdf",
        success=False,
        error="",
        converted_at=datetime.now().isoformat(),
    )

    if proc.returncode != 0:
        result.error = proc.stderr.decode('utf-8', errors='ignore')[:500]
        return result

    pdf = outdir / (path.stem + '.pdf')
    if not pdf.exists():
        result.error = "pdf_output_missing"
        return result

    result.converted_path = str(pdf)
    result.success = True

    # Try to count pages with pymupdf
    try:
        import fitz  # pymupdf
        doc = fitz.open(pdf)
        result.page_count = len(doc)
        doc.close()
    except Exception:
        result.page_count = None

    return result


def convert_dir(path: Path) -> list[ConversionResult]:
    results = []
    for p in sorted(path.glob('*')):
        if p.suffix.lower() in HWP_EXT:
            results.append(convert_to_pdf(p))
    return results
