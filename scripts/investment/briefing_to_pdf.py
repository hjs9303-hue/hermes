import os
import shutil
import subprocess
import tempfile
from pathlib import Path

try:
    from weasyprint import HTML
    from weasyprint.text.fonts import FontConfiguration
except ImportError:
    HTML = None
    FontConfiguration = None
import markdown
import sys
from datetime import datetime

def markdown_to_pdf(md_path: str, pdf_path: str) -> bool:
    """Convert markdown file to compact Korean PDF with dynamic page fitting."""
    try:
        with open(md_path, 'r', encoding='utf-8') as f:
            md_content = f.read()
        
        # Normalize markdown table syntax: || → | (prevent broken table rendering)
        md_content = md_content.replace('||', '|')
        
        # Convert markdown to HTML
        html_body = markdown.markdown(
            md_content,
            extensions=['tables', 'fenced_code', 'nl2br']
        )
        
        # Full HTML with Korean font support and compact layout
        html_full = f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<style>
@page {{
    size: A4;
    margin: 1.2cm 1cm 1.5cm 1cm;
    @bottom-center {{
        content: "Page " counter(page) " / " counter(pages);
        font-size: 7px;
        color: #999;
    }}
}}
body {{
    font-family: "NanumSquareRound", "Noto Sans CJK KR", "Malgun Gothic", sans-serif;
    font-size: 10px;
    line-height: 1.5;
    color: #333;
    max-width: 100%;
    word-wrap: break-word;
    overflow-wrap: break-word;
    padding: 4px 0;
}}
h1 {{
    font-size: 16px;
    color: #1a1a2e;
    border-bottom: 2px solid #16213e;
    padding-bottom: 5px;
    margin-top: 15px;
    margin-bottom: 8px;
    page-break-before: always;
}}
h1:first-of-type {{
    page-break-before: avoid;
}}
h2 {{
    font-size: 13px;
    color: #16213e;
    border-left: 3px solid #0f3460;
    padding-left: 8px;
    margin-top: 18px;
    margin-bottom: 8px;
    page-break-inside: avoid;
    page-break-after: avoid;
    page-break-before: auto;
}}
h3 {{
    font-size: 11px;
    color: #0f3460;
    margin-top: 10px;
    margin-bottom: 4px;
    page-break-after: avoid;
}}
p {{
    margin: 5px 0 10px 0;
    text-align: justify;
}}
table {{
    border-collapse: collapse;
    width: 100%;
    margin: 6px 0;
    font-size: 9px;
    border: 1px solid #ccc;
    page-break-inside: avoid;
}}
th {{
    background-color: #1a1a2e;
    color: white;
    padding: 5px 7px;
    text-align: center;
    font-weight: 600;
    border: 1px solid #1a1a2e;
    font-size: 9px;
}}
td {{
    padding: 4px 7px;
    border: 1px solid #ddd;
    text-align: center;
    font-size: 9px;
}}
tr:nth-child(even) {{
    background-color: #f5f6fa;
}}
tr:nth-child(odd) {{
    background-color: #ffffff;
}}
blockquote {{
    border-left: 3px solid #0f3460;
    background: #f8f9fc;
    padding: 6px 10px;
    margin: 10px 0;
    font-size: 10px;
    color: #444;
    page-break-inside: avoid;
}}
section {{
    page-break-inside: avoid;
}}
code {{
    background: #f4f4f4;
    padding: 1px 4px;
    border-radius: 2px;
    font-size: 9px;
    font-family: "D2Coding", "Consolas", monospace;
}}
pre {{
    background: #f0f0f0;
    color: #222;
    padding: 8px 10px;
    border-radius: 4px;
    border: 1px solid #ddd;
    overflow-x: auto;
    font-size: 9px;
    line-height: 1.3;
    white-space: pre-wrap;
    word-break: break-all;
    page-break-inside: avoid;
    margin: 6px 0;
}}
strong {{
    color: #1a1a2e;
}}
ul, ol {{
    padding-left: 18px;
    margin: 3px 0;
}}
li {{
    margin-bottom: 2px;
    font-size: 10px;
}}
hr {{
    border: none;
    border-top: 1px solid #ddd;
    margin: 10px 0;
}}
</style>
</head>
<body>
{html_body}
</body>
</html>"""
        
        # Render PDF. WeasyPrint is preferred; LibreOffice is the local
        # fallback so a missing optional Python package does not break the
        # daily delivery job.
        if HTML is not None:
            font_config = FontConfiguration()
            HTML(string=html_full).write_pdf(pdf_path, font_config=font_config)
        elif shutil.which("libreoffice"):
            target = Path(pdf_path)
            target.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix="hermes_briefing_") as temp_dir:
                html_path = Path(temp_dir) / "briefing.html"
                html_path.write_text(html_full, encoding="utf-8")
                result = subprocess.run(
                    ["libreoffice", "--headless", "--convert-to", "pdf",
                     "--outdir", str(target.parent), str(html_path)],
                    capture_output=True, text=True, timeout=120,
                )
                generated = target.parent / "briefing.pdf"
                if result.returncode != 0 or not generated.exists():
                    raise RuntimeError(result.stderr.strip() or "LibreOffice PDF 변환 실패")
                os.replace(generated, target)
        else:
            raise RuntimeError("WeasyPrint와 LibreOffice를 모두 사용할 수 없습니다")
        
        print(f"PDF 생성 완료: {pdf_path}")
        return True
        
    except Exception as e:
        print(f"PDF 생성 실패: {type(e).__name__}: {e}")
        return False


if __name__ == "__main__":
    md_path = "/home/fred9303/.hermes/docs/investment/detailed_briefing_20260915.md"
    pdf_path = "/home/fred9303/.hermes/docs/investment/detailed_briefing_20260915.pdf"
    
    # Allow custom output path
    if len(sys.argv) > 1:
        pdf_path = sys.argv[1]
    
    success = markdown_to_pdf(md_path, pdf_path)
    sys.exit(0 if success else 1)
