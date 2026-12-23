#!/usr/bin/env python3
"""
multimodal_document_parser.py
PDF/HWP/PPT/EPUB에서 텍스트, 표, 이미지, 수식을 추출한다.

Usage:
    python multimodal_document_parser.py --input <file> --output <dir>

Output:
    output_dir/
        text.json          # 텍스트 청크
        tables.json        # 추출된 표
        formulas.json      # 수식 목록
        images/            # 추출된 이미지 (있는 경우)
        metadata.json      # 문서 메타데이터
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Optional

from knowledge_object import (
    KnowledgeObject,
    KnowledgeObjectType,
    SourceInfo,
    create_knowledge_object,
)


def detect_file_type(filepath: str) -> str:
    """파일 확장자로 문서 유형 감지."""
    ext = Path(filepath).suffix.lower()
    mapping = {
        ".pdf": "pdf",
        ".hwp": "hwp",
        ".pptx": "pptx",
        ".ppt": "ppt",
        ".epub": "epub",
        ".txt": "text",
        ".md": "text",
        ".docx": "docx",
        ".jpg": "image",
        ".jpeg": "image",
        ".png": "image",
        ".webp": "image",
    }
    return mapping.get(ext, "unknown")


def extract_text(filepath: str) -> str:
    """파일에서 텍스트 추출. 유형별 분기."""
    ftype = detect_file_type(filepath)

    if ftype == "pdf":
        return _extract_pdf_text(filepath)
    elif ftype == "hwp":
        return _extract_hwp_text(filepath)
    elif ftype == "pptx":
        return _extract_pptx_text(filepath)
    elif ftype == "epub":
        return _extract_epub_text(filepath)
    elif ftype == "text":
        return _read_plain_text(filepath)
    elif ftype == "docx":
        return _extract_docx_text(filepath)
    elif ftype == "image":
        return _extract_image_text(filepath)
    else:
        return f"[지원하지 않는 파일 유형: {ftype}]"


def _extract_image_text(filepath: str) -> str:
    """단일 이미지에서 텍스트 추출 (tesseract CLI)."""
    try:
        import subprocess
        result = subprocess.run(
            ["tesseract", "-l", "kor+eng", str(filepath), "stdout"],
            capture_output=True,
            text=True,
            timeout=60,
        )
        text = result.stdout.strip()
        if not text:
            result = subprocess.run(
                ["tesseract", str(filepath), "stdout"],
                capture_output=True,
                text=True,
                timeout=60,
            )
            text = result.stdout.strip()
        return text
    except FileNotFoundError:
        return "[오류: tesseract 미설치]"
    except Exception as e:
        return f"[이미지 OCR 실패: {e}]"


def _extract_pdf_text(filepath: str) -> str:
    """PDF 텍스트 추출."""
    try:
        import fitz  # PyMuPDF
    except ImportError:
        return "[오류: PyMuPDF 미설치. pip install pymupdf]"

    doc = fitz.open(filepath)
    pages = []
    for page_num in range(len(doc)):
        page = doc[page_num]
        text = page.get_text()
        if text.strip():
            pages.append(f"[p.{page_num + 1}]\n{text}")
    doc.close()
    return "\n\n".join(pages)


def _extract_pdf_structured(filepath: str) -> dict:
    """PDF에서 구조화된 데이터 추출 (표, 이미지, 수식)."""
    result = {"text": "", "tables": [], "images": [], "formulas": []}

    try:
        import fitz
    except ImportError:
        result["text"] = "[오류: PyMuPDF 미설치]"
        return result

    doc = fitz.open(filepath)
    text_pages = []

    for page_num in range(len(doc)):
        page = doc[page_num]

        # 텍스트
        text = page.get_text()
        if text.strip():
            text_pages.append(f"[p.{page_num + 1}]\n{text}")

        # 이미지 추출
        img_list = page.get_images(full=True)
        for img_index, img in enumerate(img_list, start=1):
            xref = img[0]
            pix = fitz.Pixmap(doc, xref)
            if pix.n > 4:
                pix = fitz.Pixmap(fitz.csRGB, pix)
            img_path = f"page_{page_num + 1}_img_{img_index}.png"
            result["images"].append({
                "page": page_num + 1,
                "path": img_path,
                "width": pix.width,
                "height": pix.height,
            })
            pix.save(os.path.join("images", img_path))
            pix = None

        # 표 추출 (간략화)
        tabs = page.find_tables()
        for tab in tabs:
            try:
                df = tab.to_pandas()
                result["tables"].append({
                    "page": page_num + 1,
                    "rows": len(df),
                    "headers": list(df.columns),
                    "sample": df.head(5).to_dict(orient="records"),
                })
            except Exception:
                import traceback; traceback.print_exc()

        # 수식 감지 (LaTeX 패턴)
        import re
        latex_pattern = r'\$\$?[^\$]+\$\$?'
        formulas = re.findall(latex_pattern, text)
        for formula in formulas:
            result["formulas"].append({
                "page": page_num + 1,
                "latex": formula.strip("$"),
            })

    doc.close()
    result["text"] = "\n\n".join(text_pages)
    return result


def _extract_hwp_text(filepath: str) -> str:
    """HWP 텍스트 추출."""
    try:
        import olefile  # type: ignore
    except ImportError:
        return "[오류: olefile 미설치. pip install olefile]"

    try:
        ole = olefile.OleFileIO(filepath)
        stream = ole.openstream("PrvText")
        raw = stream.read()
        text = raw.decode("utf-16-le", errors="replace")
        ole.close()
        return text
    except Exception as e:
        return f"[HWP 추출 실패: {e}]"


def _extract_pptx_text(filepath: str) -> str:
    """PPTX 텍스트 추출."""
    try:
        from pptx import Presentation
    except ImportError:
        return "[오류: python-pptx 미설치. pip install python-pptx]"

    try:
        prs = Presentation(filepath)
        slides = []
        for i, slide in enumerate(prs.slides, 1):
            texts = []
            for shape in slide.shapes:
                if hasattr(shape, "text") and shape.text.strip():
                    texts.append(shape.text)
            if texts:
                slides.append(f"[slide {i}]\n" + "\n".join(texts))
        return "\n\n".join(slides)
    except Exception as e:
        return f"[PPTX 추출 실패: {e}]"


def _extract_epub_text(filepath: str) -> str:
    """EPUB 텍스트 추출."""
    try:
        from ebooklib import epub
        from bs4 import BeautifulSoup
    except ImportError:
        return "[오류: ebooklib/beautifulsoup4 미설치]"

    try:
        book = epub.read_epub(filepath)
        chapters = []
        for item in book.get_items():
            if item.get_type() == 9:  # XHTML
                soup = BeautifulSoup(item.get_content(), "html.parser")
                text = soup.get_text(separator="\n", strip=True)
                if text.strip():
                    chapters.append(text)
        return "\n\n".join(chapters)
    except Exception as e:
        return f"[EPUB 추출 실패: {e}]"


def _read_plain_text(filepath: str) -> str:
    """일반 텍스트 파일 읽기."""
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            return f.read()
    except UnicodeDecodeError:
        with open(filepath, "r", encoding="euc-kr") as f:
            return f.read()


def _extract_docx_text(filepath: str) -> str:
    """DOCX 텍스트 추출."""
    try:
        import docx2txt
        return docx2txt.process(filepath)
    except ImportError:
        return "[오류: docx2txt 미설치. pip install docx2txt]"


def parse_document(filepath: str, extract_images: bool = True) -> tuple[list[KnowledgeObject], dict]:
    """
    문서를 파싱하여 KnowledgeObject 리스트와 메타데이터 반환.

    Returns:
        objects: KnowledgeObject 리스트
        metadata: 문서 메타데이터
    """
    path = Path(filepath)
    ftype = detect_file_type(filepath)
    filename = path.name
    stem = path.stem

    objects: list[KnowledgeObject] = []
    metadata = {
        "source_path": str(path.absolute()),
        "filename": filename,
        "file_type": ftype,
        "title": stem,
        "page_count": 0,
        "char_count": 0,
    }

    if ftype == "pdf":
        structured = _extract_pdf_structured(filepath)
        text = structured["text"]
        metadata["page_count"] = text.count("[p.")
        metadata["char_count"] = len(text)
        metadata["tables_found"] = len(structured["tables"])
        metadata["images_found"] = len(structured["images"])
        metadata["formulas_found"] = len(structured["formulas"])

        # 메인 텍스트 객체
        obj = create_knowledge_object(
            content=text,
            title=stem,
            obj_type=KnowledgeObjectType.TEXT,
            source_path=str(path.absolute()),
            confidence=0.8,
        )
        objects.append(obj)

        # 표 객체
        for i, table in enumerate(structured["tables"]):
            table_obj = create_knowledge_object(
                content=json.dumps(table, ensure_ascii=False),
                title=f"{stem} - 표 {i + 1}",
                obj_type=KnowledgeObjectType.TABLE,
                source_path=str(path.absolute()),
                page_range=str(table.get("page", "")),
                confidence=0.7,
            )
            objects.append(table_obj)

        # 수식 객체
        for i, formula in enumerate(structured["formulas"]):
            formula_obj = create_knowledge_object(
                content=formula["latex"],
                title=f"{stem} - 수식 {i + 1}",
                obj_type=KnowledgeObjectType.FORMULA,
                source_path=str(path.absolute()),
                page_range=str(formula.get("page", "")),
                confidence=0.6,
            )
            objects.append(formula_obj)

    else:
        # PDF 외 텍스트 기반 문서
        text = extract_text(filepath)
        metadata["char_count"] = len(text)

        obj = create_knowledge_object(
            content=text,
            title=stem,
            obj_type=KnowledgeObjectType.TEXT,
            source_path=str(path.absolute()),
            confidence=0.7,
        )
        objects.append(obj)

    return objects, metadata


def main():
    parser = argparse.ArgumentParser(description="다중모달 문서 파서")
    parser.add_argument("--input", required=True, help="입력 파일 경로")
    parser.add_argument("--output", required=True, help="출력 디렉터리")
    parser.add_argument("--no-images", action="store_true", help="이미지 추출 생략")
    args = parser.parse_args()

    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    print(f"파싱 중: {args.input}")
    objects, metadata = parse_document(args.input, extract_images=not args.no_images)

    # 결과 저장
    results = {
        "metadata": metadata,
        "objects": [o.to_dict() for o in objects],
    }

    output_file = output_dir / f"{Path(args.input).stem}_parsed.json"
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    print(f"완료: {len(objects)}개 객체 추출")
    print(f"출력: {output_file}")
    print(f"  텍스트: {metadata.get('char_count', 0)}자")
    print(f"  표: {metadata.get('tables_found', 0)}개")
    print(f"  수식: {metadata.get('formulas_found', 0)}개")


if __name__ == "__main__":
    main()
