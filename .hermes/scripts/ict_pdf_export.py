#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ICT 30일 교재 PDF 책자 내보내기 (261221-ICT-PLAN30-V2).

ict_30day_plan.json(SSOT) → 인쇄 전용 HTML(@page + break-inside: avoid +
Noto Sans KR @font-face + SVG data URI/절대경로) → Chromium --print-to-pdf.

사용:
  python3 ict_pdf_export.py            # 전체 30일 PDF
  python3 ict_pdf_export.py --day 5    # Day 5 한 장만 (검증용)
  ICT_PDF_V1=0 ...                     # 즉시 OFF (아무것도 만들지 않음)

출력: ~/.hermes/data/invest_overlay/ict/ict_30day_plan.pdf
      (+ html 은 같은 폴더 ict_30day_print.html)
"""
import base64
import html
import json
import os
import subprocess
import sys
from pathlib import Path

HOME = Path.home()
BASE = HOME / ".hermes/data/invest_overlay/ict"
JSON_PATH = BASE / "ict_30day_plan.json"
OUT_HTML = BASE / "ict_30day_print.html"
OUT_PDF = BASE / "ict_30day_plan.pdf"

FONT_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansKR-Regular.otf",
]
CHROME_CANDIDATES = ["/usr/bin/chromium-browser", "/snap/bin/chromium", "chromium", "google-chrome"]


def _font_face():
    for f in FONT_CANDIDATES:
        if Path(f).exists():
            return f"@font-face{{font-family:'NotoKR';src:local('Noto Sans CJK KR'),local('Noto Sans KR');font-weight:400;}}"
    return ""


def _svg_data_uri(path):
    """외부 SVG 경로가 cwd 따라 깨지지 않게 data URI 로 박는다."""
    try:
        raw = Path(path).read_bytes()
        return "data:image/svg+xml;base64," + base64.b64encode(raw).decode()
    except Exception:
        return ""


def _frame_data_uri(path):
    try:
        raw = Path(path).read_bytes()
        return "data:image/jpeg;base64," + base64.b64encode(raw).decode()
    except Exception:
        return ""


def build_html(days):
    css = _font_face() + """
@page { size: A4; margin: 16mm 14mm 16mm 14mm;
  @bottom-center { content: counter(page) " / " counter(pages); font-size: 9pt; color: #888; } }
* { box-sizing: border-box; }
body { font-family: 'NotoKR','Noto Sans KR','Noto Sans CJK KR',sans-serif; color:#1b1b1b;
  font-size: 10.5pt; line-height: 1.6; margin:0; }
h1 { font-size: 20pt; margin: 0 0 6mm; }
h2.day { font-size: 15pt; margin: 0 0 3mm; page-break-before: always; break-before: page; }
h3 { font-size: 11.5pt; margin: 4mm 0 1.5mm; color:#2b3a4a; }
p, li { orphans: 3; widows: 3; }
.block { break-inside: avoid; page-break-inside: avoid; }
.quiz, .q, .drill, .slot { break-inside: avoid; page-break-inside: avoid; }
.quiz { border:1px solid #ccd; border-radius:4px; padding:2.5mm 3mm; margin:2mm 0; }
.quiz ol { margin: 1mm 0 0 5mm; padding:0; }
.ans { color:#0a6b3b; font-size:9.5pt; }
.img { text-align:center; margin: 2mm 0; }
.img img { max-width: 100%; max-height: 70mm; }
.slot ul { margin: 1mm 0 0 5mm; padding: 0; }
.small { color:#666; font-size: 9pt; }
"""
    out = ["<!doctype html><html lang='ko'><head><meta charset='utf-8'>",
           "<title>ICT 30일 교재</title><style>", css, "</style></head><body>",
           "<h1>ICT 30일 공부 플랜 교재</h1>",
           "<p class='small'>개념 학습용 · 매매 신호 아님 · 0토큰 정적 파싱(@ict_circle 대본 72편)</p>"]
    for d in days:
        out.append(f"<h2 class='day'>Day {d.get('day')} — {html.escape(str(d.get('title') or ''))} "
                   f"({html.escape(str(d.get('axis') or ''))})</h2>")
        sec = d.get("sections") or {}
        for name, body in sec.items():
            out.append(f"<h3>{html.escape(str(name))}</h3>")
            paras = str(body).split("\n")
            out.append("<div class='block'>")
            for p in paras:
                p = p.strip()
                if not p:
                    continue
                if p.startswith("- "):
                    out.append("<div class='slot'><ul><li>" + html.escape(p[2:]) + "</li></ul></div>")
                else:
                    out.append("<p>" + html.escape(p) + "</p>")
            out.append("</div>")
        svg = _svg_data_uri(BASE / str(d.get("svg") or ""))
        if svg:
            out.append(f"<div class='img'><img src='{svg}' alt='Day {d.get('day')} 도식'></div>")
        fr = _frame_data_uri(BASE / str(d.get("frame") or "")) if d.get("frame") else ""
        if fr:
            out.append(f"<div class='img'><img src='{fr}' alt='Day {d.get('day')} 대표 구간'></div>")
        out.append("<h3>4지선다 퀴즈</h3>")
        for j, q in enumerate(d.get("quiz") or []):
            opts = q.get("options") or []
            out.append("<div class='quiz'><b>Q" + str(j + 1) + ". " + html.escape(str(q.get('q'))) + "</b><ol>")
            for o in opts:
                out.append("<li>" + html.escape(str(o)) + "</li>")
            ans = q.get("answer")
            txt = opts[ans] if isinstance(ans, int) and 0 <= ans < len(opts) else ""
            out.append("</ol><div class='ans'>정답: " + html.escape(str(txt)) + " — " +
                       html.escape(str(q.get("explain") or "")) + "</div></div>")
        out.append("<h3>차트 타점 드릴</h3>")
        for k, dr in enumerate(d.get("drills") or []):
            out.append("<div class='drill'><p>" + str(k + 1) + ". (" + html.escape(str(dr.get('type'))) +
                       ") " + html.escape(str(dr.get('prompt'))) + "</p></div>")
    out.append("</body></html>")
    return "\n".join(out)


def _export_playwright(html_path, out_pdf):
    """ui-check venv 의 Playwright chromium 로 인쇄한다(스냅 chromium 은 홈 경로 접근 거부)."""
    code = (
        "import sys\n"
        "from playwright.sync_api import sync_playwright\n"
        "src, dst = sys.argv[1], sys.argv[2]\n"
        "with sync_playwright() as p:\n"
        "    b = p.chromium.launch()\n"
        "    pg = b.new_page()\n"
        "    pg.goto('file://' + src, wait_until='load')\n"
        "    pg.wait_for_timeout(600)\n"
        "    pg.pdf(path=dst, format='A4', print_background=True, display_header_footer=True,\n"
        "           header_template='<div></div>',\n"
        "           footer_template='<div style=\"font-size:8pt;width:100%;text-align:center;color:#888\">'\n"
        "                         '<span class=\"pageNumber\"></span> / <span class=\"totalPages\"></span></div>')\n"
        "    b.close()\n"
    )
    py = HOME / ".hermes/venvs/ui-check/bin/python"
    if not py.exists():
        return {"ok": False, "why": "ui-check venv 없음"}
    r = subprocess.run([str(py), "-c", code, str(html_path), str(out_pdf)],
                       capture_output=True, text=True, timeout=240)
    return {"rc": r.returncode, "stderr": (r.stderr or "")[-400:]}


def export(days, out_pdf=None):
    out_pdf = Path(out_pdf or OUT_PDF)
    OUT_HTML.write_text(build_html(days), encoding="utf-8")
    res = _export_playwright(OUT_HTML, out_pdf)
    ok = out_pdf.exists() and out_pdf.stat().st_size > 20000
    return {"ok": ok, "rc": res.get("rc"), "pdf": str(out_pdf),
            "size": out_pdf.stat().st_size if out_pdf.exists() else 0,
            "stderr": res.get("stderr", "")[-200:]}


def main():
    if os.environ.get("ICT_PDF_V1", "1") == "0":
        print("ICT_PDF_V1=0 → PDF 내보내기 정지")
        return 0
    if not JSON_PATH.exists():
        print(f"[FAIL] {JSON_PATH} 없음")
        return 1
    data = json.loads(JSON_PATH.read_text(encoding="utf-8"))
    days = data.get("days") or []
    args = sys.argv[1:]
    if "--day" in args:
        n = int(args[args.index("--day") + 1])
        days = [d for d in days if int(d.get("day") or 0) == n]
        if not days:
            print(f"[FAIL] Day {n} 없음")
            return 1
    res = export(days)
    print(json.dumps(res, ensure_ascii=False)[:500])
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
