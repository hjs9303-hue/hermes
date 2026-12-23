#!/usr/bin/python3
# -*- coding: utf-8 -*-
"""smart_ocr.py — 스캔 PDF 판별 → OCR → 수식·표 페이지 200dpi PNG 추출.

왜: 스캔본을 그냥 OCR만 하면 수식·표가 깨져서 사람이 검수할 수가 없다.
그래서 (1) 페이지별로 텍스트가 있는지 먼저 재고, (2) 스캔 페이지에만
ocrmypdf/tesseract(kor+eng)로 텍스트층을 입히고, (3) 수식·표·그림이 있는
페이지는 고해상도 PNG로 같이 뽑아 원본과 OCR 결과를 나란히 볼 수 있게 한다.

사용:
  /usr/bin/python3 smart_ocr.py <input.pdf> [옵션]

옵션:
  --outdir DIR      결과 폴더 (기본: <pdf폴더>/<pdf이름>_ocr)
  --dpi N           PNG 해상도 (기본 200)
  --lang LANG       tesseract 언어 (기본 kor+eng)
  --pages SPEC      처리 페이지 (예: 1-10,15,20-) — 판별·PNG 모두 적용
  --max-pages N     앞에서 N쪽만 (빠른 점검용)
  --detect-only     판별만 하고 OCR·PNG는 하지 않음
  --no-ocr          OCR은 건너뛰고 PNG만
  --force-ocr       텍스트가 있어도 OCR 강제 실행(--redo-ocr 대신 재실행)
  --jobs N          ocrmypdf 병렬도 (기본 2)
  --png-limit N     PNG 최대 장수 (기본 120, 0=무제한)
  --quiet           진행 로그 최소화
  --json            마지막에 결과 요약 JSON 한 줄 출력

출력(기본):
  <outdir>/<이름>_ocr.pdf     OCR 텍스트층이 입혀진 PDF (OCR 실행 시)
  <outdir>/text.txt           페이지 구분 텍스트(OCR 후 텍스트)
  <outdir>/pages/p0012.png    수식·표·그림 페이지 200dpi 원본 이미지
  <outdir>/report.md          사람이 읽는 요약(어느 쪽이 스캔/검수 대상인지)
  <outdir>/meta.json          기계용 메타(페이지별 지표, 판정, 산출물 경로)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime

MATH_CHARS = set("∑∫√±≤≥×÷πΔ∂≈≠∞∮∝∠⊥∥°ⁿ²³⁻¹½¼¾∼≒⇒⇔→←↑↓∈∉⊂⊃∪∩")
MATH_PATTERNS = [
    re.compile(r"\d+\s*/\s*\d+"),          # 분수
    re.compile(r"\d+\s*[×x]\s*10"),        # 지수 표기
    re.compile(r"[²³⁻¹]"),                 # 위/아래첨자
    re.compile(r"\b[PVTQmhkg][0-9]?\s*="),  # 기호 등식(P=, V=, T= …)
]
MIN_TEXT_CHARS = 60      # 이보다 적으면 스캔(이미지) 페이지로 본다
DARK = 0.55              # 선 검출: 행/열의 검은 픽셀 비율


def log(args, msg):
    if not args.quiet:
        print(msg, flush=True)


def run(cmd, timeout=3600, quiet=False):
    t0 = time.time()
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if not quiet and p.returncode != 0:
        print("  ! rc=%s %s\n    %s" % (p.returncode, " ".join(cmd[:3]),
                                        (p.stderr or "")[-400:].replace("\n", " ")), flush=True)
    return p, time.time() - t0


def parse_pages(spec: str, n: int):
    """'1-10,15,20-' → 0-based 정렬 리스트. 실패하면 None."""
    if not spec:
        return list(range(n))
    out = []
    for part in spec.replace(" ", "").split(","):
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            start = int(a) if a else 1
            end = int(b) if b else n
            out.extend(range(start, min(end, n) + 1))
        else:
            out.append(int(part))
    return sorted({p - 1 for p in out if 1 <= p <= n})


def grid_lines(pix):
    """렌더된 페이지에서 표 격자(가로/세로 긴 선) 개수를 센다."""
    try:
        import numpy as np
    except Exception:
        return 0, 0
    w, h, n = pix.width, pix.height, pix.n
    if w < 10 or h < 10:
        return 0, 0
    buf = np.frombuffer(pix.samples, dtype=np.uint8)
    try:
        arr = buf.reshape(h, w, n)[:, :, :3].astype(np.uint16).sum(axis=2) / 3.0
    except Exception:
        return 0, 0
    dark = arr < 128
    row_frac = dark.mean(axis=1)
    col_frac = dark.mean(axis=0)
    hrows = int((row_frac > DARK).sum())
    vcols = int((col_frac > DARK).sum())
    return hrows, vcols


def page_metrics(page, text, pix=None):
    digits = sum(c.isdigit() for c in text)
    math_hits = sum(1 for c in text if c in MATH_CHARS)
    for pat in MATH_PATTERNS:
        math_hits += len(pat.findall(text))
    drawings = 0
    try:
        drawings = len(page.get_drawings())
    except Exception:
        pass
    img_cov = 0.0
    try:
        info = page.get_image_info()
        area = abs(page.rect.width * page.rect.height) or 1.0
        img_cov = min(1.0, sum(abs(i["bbox"][2] - i["bbox"][0]) * abs(i["bbox"][3] - i["bbox"][1])
                               for i in info) / area)
    except Exception:
        pass
    hrows = vcols = 0
    if pix is not None:
        hrows, vcols = grid_lines(pix)
    return {
        "chars": len(text.strip()),
        "digits_ratio": round(digits / max(1, len(text)), 3),
        "math_hits": math_hits,
        "drawings": drawings,
        "grid_rows": hrows,
        "grid_cols": vcols,
        "img_cov": round(img_cov, 3),
    }


def judge(m):
    """페이지 성격과 '사람 검수용 PNG' 필요 여부를 판정."""
    scan = m["chars"] < MIN_TEXT_CHARS
    table = (m["grid_rows"] >= 4 and m["grid_cols"] >= 4) or m["drawings"] >= 24
    formula = m["math_hits"] >= 6 or (m["math_hits"] >= 3 and m["digits_ratio"] > 0.2)
    figure = m["img_cov"] >= 0.25 and not table
    kind = "scan" if scan else ("mixed" if m["img_cov"] > 0.5 else "text")
    return {
        "kind": kind,
        "scan": scan,
        "table": bool(table),
        "formula": bool(formula),
        "figure": bool(figure),
        "needs_png": bool(table or formula or (scan and m["chars"] < 200) or figure),
    }


def main():
    ap = argparse.ArgumentParser(description="스캔 PDF 판별 → OCR → 수식·표 페이지 200dpi PNG")
    ap.add_argument("input")
    ap.add_argument("--outdir")
    ap.add_argument("--dpi", type=int, default=200)
    ap.add_argument("--lang", default="kor+eng")
    ap.add_argument("--pages", default="")
    ap.add_argument("--max-pages", type=int, default=0)
    ap.add_argument("--detect-only", action="store_true")
    ap.add_argument("--no-ocr", action="store_true")
    ap.add_argument("--force-ocr", action="store_true")
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--png-limit", type=int, default=120)
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    src = os.path.abspath(args.input)
    if not os.path.isfile(src):
        sys.exit("입력 PDF가 없습니다: " + src)
    stem = os.path.splitext(os.path.basename(src))[0]
    outdir = args.outdir or os.path.join(os.path.dirname(src), stem + "_ocr")
    os.makedirs(outdir, exist_ok=True)
    pagedir = os.path.join(outdir, "pages")
    os.makedirs(pagedir, exist_ok=True)

    try:
        import pymupdf as fitz  # PyMuPDF 1.24+
    except Exception:
        try:
            import fitz  # 구버전 이름
        except Exception:
            sys.exit("PyMuPDF가 필요합니다. /usr/bin/python3 로 실행하세요 (예: /usr/bin/python3 smart_ocr.py ...)")

    t_start = time.time()
    doc = fitz.open(src)
    n = doc.page_count
    pages = parse_pages(args.pages, n)
    if args.max_pages:
        pages = pages[:args.max_pages]
    log(args, f"[1/4] {os.path.basename(src)} — {n}쪽 중 {len(pages)}쪽 판별")

    # 1) 판별
    rows = {}
    need = []
    for pno in pages:
        page = doc[pno]
        text = page.get_text("text") or ""
        try:
            pix = page.get_pixmap(dpi=72)
        except Exception:
            pix = None
        m = page_metrics(page, text, pix)
        rows[pno] = {"metrics": m, "judge": judge(m), "text_pre_ocr": len(text.strip())}
        if rows[pno]["judge"]["scan"]:
            need.append(pno)
    doc.close()

    scans = [p for p in pages if rows[p]["judge"]["scan"]]
    log(args, f"      텍스트 {len(pages)-len(scans)}쪽 / 스캔 {len(scans)}쪽"
              + (f" (스캔 예: {', '.join(str(p+1) for p in scans[:8])})" if scans else ""))

    ocr_cmd = shutil.which("ocrmypdf")
    tess = shutil.which("tesseract")
    ocr_done = False
    ocr_pdf = ""
    ocr_time = 0.0
    if scans and not args.detect_only and not args.no_ocr:
        if not ocr_cmd:
            log(args, "      ! ocrmypdf 없음 — tesseract로 개별 페이지 대체 OCR 시도")
        if ocr_cmd:
            ocr_pdf = os.path.join(outdir, stem + "_ocr.pdf")
            cmd = [ocr_cmd, "--language", args.lang, "--output-type", "pdf",
                   "--rotate-pages", "--deskew", "--optimize", "1",
                   "--jobs", str(args.jobs), "--skip-text"]
            if args.pages:
                cmd += ["--pages", args.pages]
            if args.force_ocr:
                cmd += ["--force-ocr"]
            cmd += [src, ocr_pdf]
            log(args, f"[2/4] OCR: ocrmypdf lang={args.lang} jobs={args.jobs} → {ocr_pdf}")
            p, dt = run(cmd, timeout=7200)
            ocr_time = round(dt, 1)
            ocr_done = p.returncode in (0, 6) and os.path.exists(ocr_pdf)   # 6 = 이미 텍스트 있음
            if not ocr_done:
                log(args, "      ! ocrmypdf 실패 — 페이지별 tesseract로 대체")
        if not ocr_done and tess:
            log(args, "[2/4] 대체 OCR: 페이지별 tesseract")
            ocr_pdf = os.path.join(outdir, stem + "_ocr.pdf")
            doc = fitz.open(src)
            for pno in scans:
                png = os.path.join(pagedir, f"_tmp_{pno+1:04d}.png")
                doc[pno].get_pixmap(dpi=300).save(png)
                txt = os.path.join(pagedir, f"_tmp_{pno+1:04d}")
                p, _ = run([tess, png, txt, "-l", args.lang], timeout=900, quiet=True)
                try:
                    page = doc[pno]
                    layer = open(txt + ".txt", encoding="utf-8", errors="replace").read()
                    page.insert_textbox(fitz.Rect(2, 2, page.rect.width - 2, page.rect.height - 2),
                                        layer, fontsize=1, overlay=True, render_mode=3)
                except Exception:
                    pass
                for f in (png, txt + ".txt"):
                    try:
                        os.remove(f)
                    except OSError:
                        pass
            doc.save(ocr_pdf, garbage=3, deflate=True)
            doc.close()
            ocr_done = os.path.exists(ocr_pdf)
            log(args, f"      저장: {ocr_pdf}")
    elif scans:
        log(args, "[2/4] OCR 건너뜀 (--detect-only/--no-ocr)")

    # 3) OCR 후 텍스트 읽기 + 지표 재계산
    doc2 = fitz.open(ocr_pdf if (ocr_done and os.path.exists(ocr_pdf)) else src)
    text_lines = []
    png_made = []
    for pno in pages:
        page = doc2[pno]
        text = page.get_text("text") or ""
        rows[pno]["text_len"] = len(text.strip())
        try:
            pix = page.get_pixmap(dpi=72)
        except Exception:
            pix = None
        m = page_metrics(page, text, pix)
        rows[pno]["metrics_post"] = m
        j = judge(m)
        if rows[pno]["judge"]["scan"]:
            j["scan"] = True
            j["kind"] = "scan"
            j["needs_png"] = True
        rows[pno]["judge"] = j
        text_lines.append(f"\n===== p.{pno+1} =====\n{text}")
        if j["needs_png"] and not args.detect_only:
            if args.png_limit and len(png_made) >= args.png_limit:
                continue
            out_png = os.path.join(pagedir, f"p{pno+1:04d}.png")
            try:
                page.get_pixmap(dpi=args.dpi).save(out_png)
                png_made.append(out_png)
            except Exception as e:
                log(args, f"      ! p.{pno+1} PNG 실패: {e}")
    try:
        doc2.close()
    except Exception:
        pass

    with open(os.path.join(outdir, "text.txt"), "w", encoding="utf-8") as f:
        f.write("".join(text_lines))
    log(args, f"[3/4] 텍스트 저장 text.txt / 검수 PNG {len(png_made)}장 ({args.dpi}dpi)")

    # 4) 보고서
    review = [p for p in pages if rows[p]["judge"].get("needs_png")]
    lines = [
        f"# OCR 보고서 — {os.path.basename(src)}",
        "",
        f"- 처리: {datetime.now().strftime('%Y-%m-%d %H:%M')} · {len(pages)}/{n}쪽 유효 판별",
        f"- 판정: 텍스트 {len(pages)-len(scans)}쪽 · 스캔 {len(scans)}쪽"
        + (f" · OCR {'완료' if ocr_done else '미실행'}" + (f" ({ocr_time}s)" if ocr_time else "")),
        (f"- 검수 대상(수식·표·그림) {len(review)}쪽 · PNG {len(png_made)}장 ({args.dpi}dpi)"
         if not args.detect_only else
         f"- 검수 대상(수식·표·그림) {len(review)}쪽 · PNG 미생성(--detect-only: 판별만)"),
        f"- 산출물: `{os.path.relpath(outdir, os.path.dirname(src))}`",
        "",
        "| 쪽 | 종류 | 글자 | 수식 | 표(격자) | 그림 | PNG |",
        "|---|---|---|---|---|---|---|",
    ]
    for pno in pages[:400]:
        r = rows[pno]
        j, m = r["judge"], r.get("metrics_post") or r["metrics"]
        png_rel = f"pages/p{pno+1:04d}.png" if os.path.join(pagedir, f"p{pno+1:04d}.png") in png_made else "-"
        lines.append(f"| {pno+1} | {j['kind']} | {m['chars']} | {'O' if j['formula'] else '-'} | "
                     f"{'O' if j['table'] else '-'} | {'O' if j['figure'] else '-'} | {png_rel} |")
    if len(pages) > 400:
        lines.append(f"| … | (나머지 {len(pages)-400}쪽 생략) | | | | | |")
    lines += ["", "## 다음 단계", "",
              "1. 텍스트는 `text.txt`로 넘기고, 수식·표가 있는 쪽은 `pages/*.png`를 눈으로 대조한다.",
              "2. OCR이 깨진 쪽(수식 많은 페이지)은 원본 PNG를 사람에게 보여주고, 수치는 원본 기준으로 고친다.",
              "3. 확정된 텍스트만 학습 파이프라인(clean_learning_materials 신뢰 폴더)으로 넘긴다."]
    open(os.path.join(outdir, "report.md"), "w", encoding="utf-8").write("\n".join(lines) + "\n")

    meta = {
        "input": src,
        "pages_total": n,
        "pages_processed": [p + 1 for p in pages],
        "scanned_pages": [p + 1 for p in scans],
        "png_pages": [int(os.path.basename(x)[1:5]) for x in png_made],
        "ocr_done": ocr_done,
        "ocr_pdf": ocr_pdf,
        "ocr_seconds": ocr_time,
        "dpi": args.dpi,
        "lang": args.lang,
        "elapsed_seconds": round(time.time() - t_start, 1),
        "outputs": {
            "text": os.path.join(outdir, "text.txt"),
            "report": os.path.join(outdir, "report.md"),
            "pages": pagedir,
        },
        "page_metrics": {str(p + 1): {"pre": rows[p].get("metrics"),
                                      "post": rows[p].get("metrics_post"),
                                      "judge": rows[p]["judge"]} for p in pages},
    }
    with open(os.path.join(outdir, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)

    log(args, f"[4/4] report.md / meta.json → {outdir}  ({meta['elapsed_seconds']}s)")
    if args.json:
        print(json.dumps({k: meta[k] for k in
                          ("input", "pages_total", "scanned_pages", "png_pages",
                           "ocr_done", "ocr_seconds", "elapsed_seconds")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
