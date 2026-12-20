#!/usr/bin/env python3
"""HWP/HWPX → 마크다운 추출기 (261217-89, keyring_3_3).

원본은 건드리지 않는다(임시 폴더에 복사 후 변환).
- LibreOffice headless 로 docx 변환 → python-docx 로 문단·표를 문서 순서대로 읽어 마크다운으로.
- 표가 깨졌을 의심이 들면(MISSING 칸·열 수 불일치·빈 칸 과다·그림만 있는 표) 그 자리에
  `[!표 깨짐: ...]` 표시를 넣는다.
- LibreOffice 변환이 실패하면 .hwp 는 olefile PrvText 미리보기로 떨어지고(mode=preview),
  그 사실을 머리에 적는다.
사용:
  python3 hwp_to_md.py <파일.hwp|.hwpx|폴더> [-o 출력.md]
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HWP_EXT = {".hwp", ".hwpx"}
SOFFICE = shutil.which("soffice") or shutil.which("libreoffice")

BROKEN = "> [!표 깨짐"


def _cell_text(cell):
    t = cell.text or ""
    t = t.replace("\r", "").replace("\n", "<br>")
    return t.strip()


def _table_to_md(tbl, idx):
    """docx 표 → (마크다운 문자열, 문제 목록)."""
    problems = []
    rows = tbl.rows
    grid = [[_cell_text(c) for c in r.cells] for r in rows]
    if not grid:
        return "", ["빈 표"]
    ncol = max(len(r) for r in grid)
    # 칸 수가 다른 행 → 깨진 자리 표시
    for i, r in enumerate(grid):
        if len(r) != ncol:
            problems.append(f"{i+1}행 칸 수 {len(r)} ≠ {ncol}")
    # 칸이 비어 있는 비율
    total = sum(len(r) for r in grid)
    empty = sum(1 for r in grid for c in r if not c)
    if total and empty / total > 0.5:
        problems.append(f"빈 칸 {empty}/{total}")
    # 셀이 '표를 그림으로' 들어온 경우(문자 없이 그림만)
    xml = tbl._tbl.xml if hasattr(tbl, "_tbl") else ""
    if "<w:drawing" in xml and total and empty == total:
        problems.append("표 안이 그림뿐(이미지 표)")
    # 마크다운으로
    def fmt(r):
        r = (r + [""] * ncol)[:ncol]
        return "| " + " | ".join(c.replace("|", "\\|") for c in r) + " |"
    lines = [fmt(grid[0]), "|" + "---|" * ncol]
    for r in grid[1:]:
        lines.append(fmt(r))
    md = "\n".join(lines)
    if problems:
        md += f"\n\n{BROKEN}: 표 {idx} — {'; '.join(problems)}]"
    return md, problems


def _docx_to_md(docx_path):
    """문서 본문 순서 그대로 문단과 표를 마크다운으로."""
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    d = docx.Document(str(docx_path))
    body = d.element.body
    out = []
    tno = 0
    table_problems = []
    # 문단만 있는 경우 빠르게
    for child in body.iterchildren():
        tag = child.tag.split("}")[-1] if "}" in child.tag else child.tag
        if tag == "p":
            p = Paragraph(child, d)
            txt = p.text.strip()
            if txt:
                out.append(txt)
        elif tag == "tbl":
            tno += 1
            t = Table(child, d)
            md, prob = _table_to_md(t, tno)
            if md:
                out.append(md)
            if prob:
                table_problems.append((tno, prob))
    return "\n\n".join(out), {"tables": tno, "table_problems": table_problems}


def _preview_hwp(path):
    try:
        import olefile
        ole = olefile.OleFileIO(str(path))
        try:
            raw = ole.openstream("PrvText").read()
        finally:
            ole.close()
        return raw.decode("utf-16-le", errors="replace")
    except Exception as e:
        return f"[HWP 미리보기 추출도 실패: {e}]"


def convert(path: Path, keep_docx: bool = False, out_dir: Path | None = None):
    """경로 하나 → (마크다운 문자열, 메타 dict)."""
    path = Path(path)
    meta = {"src": str(path), "src_type": path.suffix.lower().lstrip("."),
            "mode": "", "tables": 0, "table_problems": [], "docx": ""}
    if path.suffix.lower() not in HWP_EXT:
        meta["mode"] = "skip"
        meta["error"] = "not_hwp"
        return "", meta
    # 진짜 HWP/HWPX 인지 본다: HWP=OLE(d0 cf 11 e0), HWPX=ZIP(PK)
    try:
        head = path.open("rb").read(8)
    except OSError as e:
        meta["mode"] = "error"
        meta["error"] = str(e)[:100]
        return "", meta
    if not (head.startswith(b"\xd0\xcf\x11\xe0") or head.startswith(b"PK")):
        meta["mode"] = "error"
        meta["error"] = "HWP/HWPX 파일 형식이 아님"
        return "", meta
    tmp = Path(tempfile.mkdtemp(prefix="hwp2md_"))
    try:
        src = tmp / ("in" + path.suffix.lower())
        shutil.copyfile(path, src)
        if not SOFFICE:
            meta["mode"] = "preview"
            meta["error"] = "libreoffice_not_installed"
            return _preview_hwp(src), meta
        r = subprocess.run([SOFFICE, "--headless", "--convert-to", "docx",
                            "--outdir", str(tmp), str(src)],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           timeout=180)
        out = tmp / "in.docx"
        if r.returncode != 0 or not out.exists():
            meta["mode"] = "preview"
            meta["error"] = (r.stderr or b"").decode("utf-8", "ignore")[:200] or "docx_missing"
            return _preview_hwp(src), meta
        md, info = _docx_to_md(out)
        meta.update(mode="docx", tables=info["tables"],
                    table_problems=info["table_problems"])
        if keep_docx and out_dir:
            out_dir.mkdir(parents=True, exist_ok=True)
            dst = out_dir / (path.stem + ".docx")
            shutil.copyfile(out, dst)
            meta["docx"] = str(dst)
        return md, meta
    except Exception as e:
        meta["mode"] = "preview"
        meta["error"] = str(e)[:200]
        return _preview_hwp(tmp / ("in" + path.suffix.lower())) if (tmp / ("in" + path.suffix.lower())).exists() else "", meta
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def to_markdown(path: Path):
    md, meta = convert(path)
    head = ["---", f"source: {Path(path).name}", f"type: {meta['src_type']}",
            f"extract_mode: {meta['mode']}"]
    if meta.get("error"):
        head.append(f"note: {meta['error']}")
    if meta["mode"] == "preview":
        head.append("note: LibreOffice 변환 실패 → 미리보기 텍스트만(표 없음)")
    head.append("---")
    return "\n".join(head) + "\n\n" + (md or "").strip() + "\n", meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("target")
    ap.add_argument("-o", "--out", default="")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    t = Path(a.target)
    files = [t] if t.is_file() else sorted(p for p in t.iterdir() if p.suffix.lower() in HWP_EXT)
    if not files:
        print("HWP 파일이 없습니다:", t)
        return 1
    if len(files) == 1 and a.out:
        md, meta = to_markdown(files[0])
        Path(a.out).write_text(md, encoding="utf-8")
        print(f"OK {files[0].name} → {a.out} · mode={meta['mode']} tables={meta['tables']} problems={len(meta['table_problems'])}")
        return 0
    for f in files:
        md, meta = to_markdown(f)
        outp = Path(a.out).with_suffix(".md") if a.out else f.with_suffix(".md")
        outp.write_text(md, encoding="utf-8")
        print(f"OK {f.name} → {outp} · mode={meta['mode']} tables={meta['tables']} problems={len(meta['table_problems'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
