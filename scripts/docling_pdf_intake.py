#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""0토큰 로컬 PDF -> Markdown/JSON 변환 및 NVMe FTS5 색인 적재기 (261223-DOCLING-PDF1).

- 우선순위: docling CLI(표·레이아웃 보존) -> pdfplumber -> pypdf -> PyMuPDF(fitz) 폴백
- 안전원칙:
  1. 인우/ 경로 절대 조회·접근 금지
  2. 원본 PDF 읽기 전용(delete=0)
  3. 공부앱 대상(study_mode) 시 코레일/KORAIL 0건 검증
  4. RAM 상주 0 (일회성 배치 실행 후 종료)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

def _resolve_hermes_home() -> Path:
    env_h = os.environ.get("HERMES_HOME", "").strip()
    if env_h:
        return Path(env_h)
    cand = Path.home() / ".hermes"
    if (cand / "data").exists():
        return cand
    real_cand = Path("/home/fred9303/.hermes")
    return real_cand if real_cand.exists() else cand


HERMES_HOME = _resolve_hermes_home()
DEFAULT_OUT_DIR = HERMES_HOME / "data/docling_md"
DEFAULT_FTS_DB = HERMES_HOME / "data/nvme_fts_index.db"
OCR_VENV_CANDIDATES = (
    Path.home() / ".local/ocr-venv/bin/python",
    Path("/home/fred9303/.local/ocr-venv/bin/python"),
)

PHYSICAL_GALLERY_PDFS = [
    Path("/mnt/nas_10tb/지우/자기계발/마사지법 피지컬갤러리.pdf"),
    Path("/mnt/nas_10tb/지우/자기계발/체헝교정(뮬리치료사) 피지컬갤러리.pdf"),
    Path("/mnt/nas_10tb/지우/자기계발/체형교정(호주) 피지컬갤러리.pdf"),
]


def _guard_path(path: Path) -> None:
    s = str(path.resolve() if path.exists() else path)
    if "인우" in s or "/인우/" in str(path):
        raise PermissionError(f"접근 금지 경로(인우 제외 원칙): {path}")


def _mem_available_mb() -> int:
    try:
        with open("/proc/meminfo", encoding="utf-8") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    kb = int(line.split()[1])
                    return kb // 1024
    except Exception:
        pass
    return 0


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _find_docling_bin() -> str | None:
    env_bin = os.environ.get("DOCLING_BIN", "").strip()
    if env_bin and Path(env_bin).is_file():
        return env_bin
    found = shutil.which("docling")
    if found:
        return found
    for cand in (
        HERMES_HOME / "venvs/docling/bin/docling",
        Path("/home/fred9303/.hermes/venvs/docling/bin/docling"),
        Path.home() / ".local/bin/docling",
        Path("/home/fred9303/.local/bin/docling"),
    ):
        if cand.is_file():
            return str(cand)
    return None


def _convert_with_docling(pdf_path: Path, tmp_dir: Path, timeout_sec: int = 300) -> dict[str, Any]:
    docling_bin = _find_docling_bin()
    if not docling_bin:
        raise RuntimeError("docling CLI 미설치")
    avail = _mem_available_mb()
    min_mb = int(os.environ.get("DOCLING_MIN_MEM_MB", "2500"))
    if avail and avail < min_mb:
        raise MemoryError(f"가용 메모리 부족({avail}MB < {min_mb}MB), 폴백 전환")

    tmp_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        docling_bin,
        str(pdf_path),
        "--to", "md",
        "--to", "json",
        "--output", str(tmp_dir),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_sec)
    if res.returncode != 0:
        raise RuntimeError(f"docling 실행 실패(rc={res.returncode}): {res.stderr[:300]}")

    stem = pdf_path.stem
    md_file = tmp_dir / f"{stem}.md"
    json_file = tmp_dir / f"{stem}.json"
    if not md_file.exists():
        mds = list(tmp_dir.glob("*.md"))
        if not mds:
            raise RuntimeError("docling Markdown 출력 없음")
        md_file = mds[0]
    md_text = md_file.read_text(encoding="utf-8", errors="replace")
    doc_json = None
    if json_file.exists():
        try:
            doc_json = json.loads(json_file.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            doc_json = None
    return {
        "engine": "docling",
        "markdown": md_text,
        "pages": None,
        "docling_json": doc_json,
    }


def _extract_with_pymupdf_inline(pdf_path: Path) -> dict[str, Any]:
    import fitz  # type: ignore

    doc = fitz.open(str(pdf_path))
    pages_out = []
    md_parts = [f"# {pdf_path.stem}\n"]
    for idx, page in enumerate(doc, start=1):
        text = page.get_text("text").strip()
        tables_md = []
        if hasattr(page, "find_tables"):
            try:
                tabs = page.find_tables()
                for t in getattr(tabs, "tables", []) or []:
                    rows = t.extract()
                    if rows:
                        hdr = [str(c or "").replace("\n", " ").strip() for c in rows[0]]
                        lines = [
                            "| " + " | ".join(hdr) + " |",
                            "| " + " | ".join(["---"] * len(hdr)) + " |",
                        ]
                        for r in rows[1:]:
                            cells = [str(c or "").replace("\n", " ").strip() for c in r]
                            if len(cells) < len(hdr):
                                cells += [""] * (len(hdr) - len(cells))
                            lines.append("| " + " | ".join(cells[:len(hdr)]) + " |")
                        tables_md.append("\n".join(lines))
            except Exception:
                pass
        pages_out.append({
            "page": idx,
            "char_count": len(text),
            "text": text,
            "tables": tables_md,
        })
        if text or tables_md:
            md_parts.append(f"\n## Page {idx}\n")
            if text:
                md_parts.append(text + "\n")
            for tm in tables_md:
                md_parts.append("\n" + tm + "\n")
    page_count = len(doc)
    doc.close()
    return {
        "engine": "pymupdf_fallback",
        "page_count": page_count,
        "markdown": "\n".join(md_parts),
        "pages": pages_out,
    }


def _extract_with_pymupdf_subprocess(pdf_path: Path) -> dict[str, Any]:
    import tempfile

    ocr_py = next((p for p in OCR_VENV_CANDIDATES if p.is_file()), None)
    if ocr_py is None:
        raise RuntimeError(f"PyMuPDF 폴백 인터프리터 없음: {OCR_VENV_CANDIDATES}")
    helper = (
        "import json, sys, fitz\n"
        "p, out_p = sys.argv[1], sys.argv[2]\n"
        "doc = fitz.open(p)\n"
        "pages = []\n"
        "for i, page in enumerate(doc, 1):\n"
        "    t = page.get_text('text').strip()\n"
        "    tables_md = []\n"
        "    if hasattr(page, 'find_tables'):\n"
        "        try:\n"
        "            tabs = page.find_tables()\n"
        "            for tb in getattr(tabs, 'tables', []) or []:\n"
        "                rows = tb.extract()\n"
        "                if rows:\n"
        "                    hdr = [str(c or '').replace('\\n', ' ').strip() for c in rows[0]]\n"
        "                    lines = ['| ' + ' | '.join(hdr) + ' |', '| ' + ' | '.join(['---'] * len(hdr)) + ' |']\n"
        "                    for r in rows[1:]:\n"
        "                        cells = [str(c or '').replace('\\n', ' ').strip() for c in r]\n"
        "                        if len(cells) < len(hdr): cells += [''] * (len(hdr) - len(cells))\n"
        "                        lines.append('| ' + ' | '.join(cells[:len(hdr)]) + ' |')\n"
        "                    tables_md.append('\\n'.join(lines))\n"
        "        except Exception:\n"
        "            pass\n"
        "    pages.append({'page': i, 'char_count': len(t), 'text': t, 'tables': tables_md})\n"
        "out = {'engine': 'pymupdf_fallback', 'page_count': len(doc), 'pages': pages}\n"
        "doc.close()\n"
        "with open(out_p, 'w', encoding='utf-8') as f:\n"
        "    json.dump(out, f, ensure_ascii=False)\n"
    )
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tf:
        tmp_json = Path(tf.name)
    try:
        res = subprocess.run(
            [str(ocr_py), "-c", helper, str(pdf_path), str(tmp_json)],
            capture_output=True,
            text=True,
            timeout=180,
        )
        if res.returncode != 0:
            raise RuntimeError(f"PyMuPDF 폴백 실패: {res.stderr[:300]}")
        data = json.loads(tmp_json.read_text(encoding="utf-8"))
    finally:
        tmp_json.unlink(missing_ok=True)
    md_parts = [f"# {pdf_path.stem}\n"]
    for pg in data["pages"]:
        if pg["text"] or pg.get("tables"):
            md_parts.append(f"\n## Page {pg['page']}\n")
            if pg["text"]:
                md_parts.append(pg["text"] + "\n")
            for tm in pg.get("tables") or []:
                md_parts.append("\n" + tm + "\n")
    data["markdown"] = "\n".join(md_parts)
    return data


def _extract_with_pdfplumber(pdf_path: Path) -> dict[str, Any]:
    import pdfplumber  # type: ignore

    pages_out = []
    md_parts = [f"# {pdf_path.stem}\n"]
    with pdfplumber.open(str(pdf_path)) as pdf:
        page_count = len(pdf.pages)
        for idx, page in enumerate(pdf.pages, start=1):
            text = (page.extract_text() or "").strip()
            tables_md = []
            for rows in page.extract_tables() or []:
                if rows:
                    hdr = [str(c or "").replace("\n", " ").strip() for c in rows[0]]
                    lines = [
                        "| " + " | ".join(hdr) + " |",
                        "| " + " | ".join(["---"] * len(hdr)) + " |",
                    ]
                    for r in rows[1:]:
                        cells = [str(c or "").replace("\n", " ").strip() for c in r]
                        if len(cells) < len(hdr):
                            cells += [""] * (len(hdr) - len(cells))
                        lines.append("| " + " | ".join(cells[:len(hdr)]) + " |")
                    tables_md.append("\n".join(lines))
            pages_out.append({
                "page": idx,
                "char_count": len(text),
                "text": text,
                "tables": tables_md,
            })
            if text or tables_md:
                md_parts.append(f"\n## Page {idx}\n")
                if text:
                    md_parts.append(text + "\n")
                for tm in tables_md:
                    md_parts.append("\n" + tm + "\n")
    return {
        "engine": "pdfplumber_fallback",
        "page_count": page_count,
        "markdown": "\n".join(md_parts),
        "pages": pages_out,
    }


def _extract_with_pypdf(pdf_path: Path) -> dict[str, Any]:
    from pypdf import PdfReader  # type: ignore

    reader = PdfReader(str(pdf_path))
    pages_out = []
    md_parts = [f"# {pdf_path.stem}\n"]
    for idx, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        pages_out.append({"page": idx, "char_count": len(text), "text": text, "tables": []})
        if text:
            md_parts.append(f"\n## Page {idx}\n\n{text}\n")
    return {
        "engine": "pypdf_fallback",
        "page_count": len(reader.pages),
        "markdown": "\n".join(md_parts),
        "pages": pages_out,
    }


def convert_pdf(
    pdf_path: Path,
    out_dir: Path = DEFAULT_OUT_DIR,
    prefer_docling: bool = True,
    reject_korail: bool = False,
) -> dict[str, Any]:
    _guard_path(pdf_path)
    if not pdf_path.is_file():
        raise FileNotFoundError(f"PDF 파일 없음: {pdf_path}")

    t0 = time.perf_counter()
    out_dir.mkdir(parents=True, exist_ok=True)
    fallback_reasons = []
    extracted = None

    if prefer_docling:
        try:
            tmp_dir = out_dir / "_docling_tmp" / pdf_path.stem
            extracted = _convert_with_docling(pdf_path, tmp_dir)
        except Exception as e:
            fallback_reasons.append(f"docling: {e}")

    if extracted is None:
        for name, fn in (
            ("pdfplumber", _extract_with_pdfplumber),
            ("pypdf", _extract_with_pypdf),
            ("pymupdf_inline", _extract_with_pymupdf_inline),
            ("pymupdf_subprocess", _extract_with_pymupdf_subprocess),
        ):
            try:
                extracted = fn(pdf_path)
                break
            except Exception as e:
                fallback_reasons.append(f"{name}: {e}")

    if extracted is None:
        raise RuntimeError("모든 PDF 변환 엔진 실패: " + " | ".join(fallback_reasons))

    md_text = extracted["markdown"]
    korail_hits = len(re.findall(r"코레일|KORAIL", md_text, flags=re.IGNORECASE))
    if reject_korail and korail_hits > 0:
        raise ValueError(f"코레일/KORAIL 금지 위반({korail_hits}건): {pdf_path}")

    stem = pdf_path.stem
    md_out = out_dir / f"{stem}.md"
    json_out = out_dir / f"{stem}.json"

    md_out.write_text(md_text, encoding="utf-8")
    meta = {
        "source_path": str(pdf_path),
        "title": stem,
        "delete": 0,
        "engine": extracted["engine"],
        "fallback_reasons": fallback_reasons,
        "page_count": extracted.get("page_count") or (len(extracted["pages"]) if extracted.get("pages") else None),
        "char_count": len(md_text),
        "korail_hits": korail_hits,
        "sha256": _sha256_file(pdf_path),
        "converted_at": time.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
        "elapsed_sec": round(time.perf_counter() - t0, 3),
        "md_path": str(md_out),
        "pages": extracted.get("pages"),
    }
    json_out.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "source_path": str(pdf_path),
        "md_path": str(md_out),
        "json_path": str(json_out),
        "engine": meta["engine"],
        "page_count": meta["page_count"],
        "char_count": meta["char_count"],
        "korail_hits": korail_hits,
        "elapsed_sec": meta["elapsed_sec"],
    }


def upsert_fts5(md_path: Path, title: str, db_path: Path = DEFAULT_FTS_DB) -> dict[str, Any]:
    _guard_path(md_path)
    if not md_path.is_file():
        raise FileNotFoundError(f"Markdown 파일 없음: {md_path}")
    body = md_path.read_text(encoding="utf-8", errors="replace")
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_path), timeout=15)
    try:
        con.execute("CREATE VIRTUAL TABLE IF NOT EXISTS docs_fts USING fts5(path, title, body)")
        con.execute("DELETE FROM docs_fts WHERE path = ?", (str(md_path),))
        con.execute(
            "INSERT INTO docs_fts (path, title, body) VALUES (?, ?, ?)",
            (str(md_path), title, body),
        )
        con.commit()
        total = con.execute("SELECT count(*) FROM docs_fts").fetchone()[0]
    finally:
        con.close()
    return {"db_path": str(db_path), "indexed_path": str(md_path), "total_rows": total}


def search_fts5(query: str, limit: int = 5, db_path: Path = DEFAULT_FTS_DB) -> list[dict[str, str]]:
    if not db_path.is_file():
        return []
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=15)
    try:
        rows = con.execute(
            "SELECT path, title, snippet(docs_fts, 2, '[', ']', '...', 18) "
            "FROM docs_fts WHERE docs_fts MATCH ? LIMIT ?",
            (query, limit),
        ).fetchall()
        if not rows and query.strip():
            like = f"%{query.strip()}%"
            rows = con.execute(
                "SELECT path, title, substr(body, max(1, instr(body, ?) - 30), 120) "
                "FROM docs_fts WHERE body LIKE ? OR title LIKE ? LIMIT ?",
                (query.strip(), like, like, limit),
            ).fetchall()
    finally:
        con.close()
    return [{"path": p, "title": t, "snippet": s} for p, t, s in rows]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="0토큰 로컬 PDF -> Markdown/JSON 변환 및 NVMe FTS5 색인")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_conv = sub.add_parser("convert", help="지정 PDF 또는 기본 피지컬갤러리 3종 변환")
    p_conv.add_argument("pdfs", nargs="*", help="변환할 PDF 경로(생략 시 피지컬갤러리 3종)")
    p_conv.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    p_conv.add_argument("--fts-db", default=str(DEFAULT_FTS_DB))
    p_conv.add_argument("--no-fts", action="store_true", help="FTS5 색인 생략")
    p_conv.add_argument("--no-docling", action="store_true", help="docling 건너뛰고 폴백 사용")
    p_conv.add_argument("--reject-korail", action="store_true", help="코레일/KORAIL 포함 시 중단")

    p_srch = sub.add_parser("search", help="NVMe FTS5 검색")
    p_srch.add_argument("query", help="검색어")
    p_srch.add_argument("--limit", type=int, default=5)
    p_srch.add_argument("--fts-db", default=str(DEFAULT_FTS_DB))

    args = ap.parse_args(argv)
    if args.cmd == "convert":
        targets = [Path(p) for p in args.pdfs] if args.pdfs else list(PHYSICAL_GALLERY_PDFS)
        results = []
        for pdf in targets:
            res = convert_pdf(
                pdf,
                out_dir=Path(args.out_dir),
                prefer_docling=not args.no_docling,
                reject_korail=args.reject_korail,
            )
            if not args.no_fts:
                fts_res = upsert_fts5(Path(res["md_path"]), Path(res["source_path"]).stem, Path(args.fts_db))
                res["fts"] = fts_res
            results.append(res)
        print(json.dumps({"ok": True, "count": len(results), "results": results}, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "search":
        hits = search_fts5(args.query, limit=args.limit, db_path=Path(args.fts_db))
        print(json.dumps({"ok": True, "query": args.query, "hits": hits}, ensure_ascii=False, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
