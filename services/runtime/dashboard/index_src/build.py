#!/usr/bin/env python3
"""index_src build → zr_modules/app_builder (110탄 통합 shim · _inline_css/_bundle_css·JS번들 · 롤백 APP_BUILDER_V1=0).

261227-INDEX-SLIM-SSOT (슬롯1·홈화면해체-1 후속):
  261226 라이브 슬림화(인라인 200자+ <script>/<style> 32블록 → static/shared/index-app-NN.js|css)를
  빌드 경로로 끌어올려 `build.py --check` 가 라이브와 match=True 가 되게 한다.
  조립(app_builder._index_assemble) 결과에 외부화 후처리를 건다.
  롤백: INDEX_SLIM_EXTERNALIZE_V1=0 → 예전처럼 인라인 그대로.
  라이브 index.html 은 0444 잠금이므로 --write 때만 잠금을 풀고(0644) 끝나면 0444 로 되잠근다.
"""
import hashlib
import os
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[4] / "scripts" / "zr_modules"))
import app_builder

PARTS = ["01_head_open.html", "03_head_close.html", "04_body", "05_app.js", "06_tail.html"]

_SLIM_RE = re.compile(r"<(script|style)\b([^>]*)>(.*?)</\1>(\s*)", re.S)
_SLIM_MIN = 200


def _slim_externalize(html: str, dash: pathlib.Path) -> str:
    """200자 초과 인라인 <script>/<style> 블록을 static/shared/index-app-NN.js|css 로 외부화."""
    shared = dash / "static" / "shared"
    out, pos = [], 0
    cjs = ccs = 0
    for m in _SLIM_RE.finditer(html):
        inner = m.group(3)
        if len(inner) <= _SLIM_MIN:
            continue
        kind = "js" if m.group(1) == "script" else "css"
        if kind == "js":
            cjs += 1
            n = cjs
        else:
            ccs += 1
            n = ccs
        name = "index-app-%02d.%s" % (n, kind)
        fp = shared / name
        body = None
        if fp.exists():
            txt = fp.read_text(encoding="utf-8", errors="replace")
            nl = txt.find("\n")
            if nl >= 0:
                body = txt[nl + 1:]
            if body is not None and body.rstrip("\n") != inner.rstrip("\n"):
                body = None
        if body is None:
            try:
                shared.mkdir(parents=True, exist_ok=True)
                header = "/* index-app %02d — index.html 인라인 %s 분리 (261227). 원본 블록 %d자 */\n" % (
                    n, "스크립트" if kind == "js" else "스타일", len(inner))
                fp.write_text(header + inner + ("" if inner.endswith("\n") else "\n"), encoding="utf-8")
            except OSError:
                continue  # 못 쓰면 인라인 유지(안전)
        v = hashlib.sha256(fp.read_bytes()).hexdigest()[:8]
        attrs = m.group(2)
        if kind == "css":
            idm = re.search(r'id="([^"]+)"', attrs)
            idattr = (' id="%s"' % idm.group(1)) if idm else ""
            tag = '<link rel="stylesheet"%s href="/static/shared/%s?v=%s">%s' % (idattr, name, v, m.group(4))
        else:
            attrs = re.sub(r'\ssrc="[^"]*"', "", attrs).rstrip()
            tag = '<script%s src="/static/shared/%s?v=%s"></script>%s' % (attrs, name, v, m.group(4))
        out.append(html[pos:m.start()])
        out.append(tag)
        pos = m.end()
    if not out:
        return html
    out.append(html[pos:])
    return "".join(out)


def _slim_enabled() -> bool:
    return os.environ.get("INDEX_SLIM_EXTERNALIZE_V1", "1").strip() != "0"


_orig_index_assemble = app_builder._index_assemble


# ── 261227-372 디자인 조합 조립 (D01·D10) ──────────────────────────────
# 홈 첫 화면 상단: 큰 숫자 3개(오늘 완료·진행중·대기) · 긴급 1건 · 최근 성공 시각.
# ui_kit_5 공용 부품(ui_kit_5.css|js · design_combo.css · combo_home.js)을 끼운다.
# 롤백: DESIGN_COMBO_V1=0 → 주입 생략(예전 그대로). 런타임 ?combo=0 → 상단 조립만 숨김.
# 270102: 조합 CSS 버전을 실제 파일 내용 해시로 붙인다(고정 f145d149 는 파일이 바뀌어도 캐시가 남았다).
def _combo_asset_v(name: str) -> str:
    try:
        f = pathlib.Path(__file__).resolve().parent.parent / "static/shared/ui_kit_5" / name
        return hashlib.md5(f.read_bytes()).hexdigest()[:8]
    except Exception:
        return "f145d149"

_COMBO_HEAD = (
    '<link rel="stylesheet" href="/static/shared/ui_kit_5/ui_kit_5.css?v=ff86aa62">\n'
    '<link rel="stylesheet" href="/static/shared/ui_kit_5/design_combo.css?v=' + _combo_asset_v("design_combo.css") + '">\n'
    '<script src="/static/shared/ui_kit_5/ui_kit_5.js?v=36899610" defer></script>\n'
    '<script src="/static/shared/ui_kit_5/combo_home.js?v=deb9d1e1" defer></script>\n'
)
_COMBO_HOME_HTML = (
    '<!-- 261227-372 D01·D10 홈 상단 요약: 큰 숫자 3개 · 긴급 1건 · 최근 성공 시각 (ui_kit_5 조립 · 롤백 DESIGN_COMBO_V1=0) -->\n'
    '<section id="uk5-home-top" data-uk5-combo="home" aria-label="오늘 한눈에: 오늘 완료·진행중·대기·긴급 1건·최근 성공 시각">\n'
    '  <div class="uk5-home-nums">\n'
    '    <div class="uk5-home-num"><span class="uk5-home-k">오늘 완료</span><span class="uk5-home-v"><b id="uk5h-done">–</b><span class="uk5-home-u">건</span></span></div>\n'
    '    <div class="uk5-home-num"><span class="uk5-home-k">진행중</span><span class="uk5-home-v"><b id="uk5h-doing">–</b><span class="uk5-home-u">건</span></span></div>\n'
    '    <div class="uk5-home-num"><span class="uk5-home-k">대기</span><span class="uk5-home-v"><b id="uk5h-wait">–</b><span class="uk5-home-u">건</span></span></div>\n'
    '  </div>\n'
    '  <div class="uk5-home-urgent"><span class="uk5-status uk5-status-unk" id="uk5h-status">미확인</span><span class="uk5-home-urgent-t" id="uk5h-urgent-t">긴급 항목을 확인하는 중…</span></div>\n'
    '  <div class="uk5-home-foot"><span class="uk5-sub" id="uk5h-last">최근 성공 시각 확인 중…</span><a class="uk5-chip" href="/collab.html">운영 관제 →</a></div>\n'
    '</section>\n'
)


def _combo_enabled() -> bool:
    return os.environ.get("DESIGN_COMBO_V1", "1").strip() != "0"


def _combo_home(html: str) -> str:
    if not _combo_enabled():
        return html
    if 'id="uk5-home-top"' in html:
        return html
    if "</head>" in html and "ui_kit_5/ui_kit_5.css" not in html:
        html = html.replace("</head>", _COMBO_HEAD + "</head>", 1)
    idx = html.find('<div id="ops6bar"')
    if idx >= 0:
        html = html[:idx] + _COMBO_HOME_HTML + html[idx:]
    else:
        print("index combo anchor missing: #ops6bar", file=sys.stderr)
    return html


def _index_assemble_slim(src, parts=None):
    names, data = _orig_index_assemble(src, parts=parts)
    if _slim_enabled():
        try:
            data = _slim_externalize(data.decode("utf-8"), src.parent).encode("utf-8")
        except Exception as exc:  # 외부화 실패 시 기존 인라인 유지
            print("index slim externalize skip:", exc, file=sys.stderr)
    try:
        data = _combo_home(data.decode("utf-8")).encode("utf-8")
    except Exception as exc:  # 조립 실패 시 기존 화면 유지
        print("index combo skip:", exc, file=sys.stderr)
    return names, data


app_builder._index_assemble = _index_assemble_slim


def assemble():
    return app_builder.assemble_bytes("index")


if __name__ == "__main__":
    args = sys.argv[1:]
    live = pathlib.Path(__file__).resolve().parent.parent / "index.html"
    writing = ("--write" in args) and ("--check" not in args) and ("-h" not in args) and ("--help" not in args)
    unlocked = False
    if writing and live.exists() and (live.stat().st_mode & 0o200) == 0:
        os.chmod(live, 0o644)
        unlocked = True
    try:
        rc = app_builder.main(args, "index")
    finally:
        if unlocked and live.exists() and (live.stat().st_mode & 0o777) != 0o444:
            os.chmod(live, 0o444)
    raise SystemExit(rc)
