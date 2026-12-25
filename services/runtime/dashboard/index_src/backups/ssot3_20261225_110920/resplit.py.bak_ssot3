#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""index_src resplit — 라이브 index.html 을 조각 모듈로 다시 쪼갠다(SSOT 일원화, 2026-12-25 ssot3).

- 정본 방향: 01_head_open.html + 03_head_close.html + 04_body/* + 05_app.js + 06_tail.html
             → index.html 조립본 (build.py PARTS 순서로 그대로 이어 붙임)
- 라이브 index.html 의 최신 구조(공용 CSS 외부화 · 인라인 블록)를 그대로 받아 쪼갠다.
  · 01_head_open.html : <!DOCTYPE …> ~ 토큰/레이아웃 링크 줄 직전
  · 03_head_close.html : 토큰·레이아웃 링크 줄( full_app_qa 가 이 파일에서 확인 ) ~ <body> 직후
                         safe-bottom-pad <style> 블록 끝까지
  · 04_body/ : 본문 HTML 조각 + 최상위 <style>·인라인 <script> 블록 (NNN_*.part, 이름순 = 문서순)
  · 05_app.js : 마지막 인라인 <script> 본문(JS)
  · 06_tail.html : 그 </script> 부터 끝(</body></html>)
- 02_styles.css 는 CSS 외부화(/shared/home-core.css 등)로 비었고 더 이상 조립에 쓰지 않는다
  → backups/ssot3_<stamp>/02_styles.css.bak_ssot3 로 옮겨 보관한다(delete=0).
- 조립 결과는 라이브와 바이트 단위로 같다(build.py --check → match=True).
- --write 전에 기존 01/03/05/06/04_body/build.py 를 backups/ssot3_<stamp>/ 에 보관한다.

실행: python3 resplit.py [--write]   (무인자 = 검사만)
"""
import datetime
import hashlib
import json
import pathlib
import re
import shutil
import sys

SRC = pathlib.Path(__file__).resolve().parent
DASH = SRC.parent
LIVE = DASH / "index.html"
BODY = SRC / "04_body"
MANP = SRC / "manifest.json"
STAMP = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")

TOKEN_ANCHOR = '<link rel="stylesheet" href="/shared/multi-style-tokens.css'
SAFE_ANCHOR = '<style id="safe-bottom-pad-261223">'
BLOCK = re.compile(r"<style\b[^>]*>.*?</style\s*>|<script\b([^>]*)>.*?</script\s*>", re.S | re.I)
IDRE = re.compile(r"""\bid\s*=\s*["']([A-Za-z0-9_.-]+)["']""")


def _kind(block):
    return "style" if block[:6].lower().startswith("<style") else "script"


def split_blocks(region):
    """영역을 (kind, text) 조각으로. 이어 붙이면 영역과 바이트 동일."""
    out = []
    pos = 0
    for m in BLOCK.finditer(region):
        blk = m.group(0)
        if _kind(blk) == "script":
            open_tag = blk[: blk.find(">") + 1].lower()
            if re.search(r"\bsrc\s*=", open_tag):
                continue  # 외부 스크립트 태그는 앞뒤 HTML 조각에 그대로 둔다
        if m.start() > pos:
            out.append(("html", region[pos:m.start()]))
        out.append((_kind(blk), blk))
        pos = m.end()
    if pos < len(region):
        out.append(("html", region[pos:]))
    return out


def _names(parts):
    names = []
    for i, (kind, txt) in enumerate(parts):
        slug = ""
        if kind in ("style", "script"):
            mm = IDRE.search(txt[:400])
            if mm:
                slug = "_" + mm.group(1)
        names.append("%03d_%s%s.part" % (i, kind, slug))
    return names


def split_live(live):
    i = live.index(TOKEN_ANCHOR)
    a = live.rfind("\n", 0, i) + 1
    if a != i and live[a:i].strip():
        raise SystemExit("토큰 링크 줄 머리가 깨끗하지 않습니다 — 중단")
    j = live.index(SAFE_ANCHOR, a)
    e = live.index("</style>", j) + len("</style>")
    last_close = live.rindex("</script>")
    open_start = live.rindex("<script", 0, last_close)
    open_tag = live[open_start:live.index(">", open_start) + 1]
    if re.search(r"\bsrc\s*=", open_tag, re.I):
        raise SystemExit("마지막 스크립트가 외부 스크립트입니다 — 중단")
    open_end = live.index(">", open_start) + 1
    p01 = live[:a]
    p03 = live[a:e]
    region = live[e:open_end]
    p05 = live[open_end:last_close]
    p06 = live[last_close:]
    if p01 + p03 + region + p05 + p06 != live:
        raise SystemExit("경계 재조립이 라이브와 다릅니다 — 중단")
    parts = split_blocks(region)
    if "".join(t for _, t in parts) != region:
        raise SystemExit("04_body 재조립이 라이브와 다릅니다 — 중단")
    return p01, p03, parts, p05, p06


def main(argv):
    do_write = "--write" in argv
    with open(LIVE, "r", encoding="utf-8", newline="") as f:
        live = f.read()
    live_bytes = LIVE.read_bytes()
    if live.encode("utf-8") != live_bytes:
        raise SystemExit("UTF-8 왕복 불일치 — 중단")
    p01, p03, parts, p05, p06 = split_live(live)
    names = _names(parts)
    rebuilt = p01 + p03 + "".join(t for _, t in parts) + p05 + p06
    if rebuilt != live:
        raise SystemExit("전체 재조립이 라이브와 다릅니다 — 중단")
    rep = {"head_open": len(p01), "head_close": len(p03), "body_parts": len(parts),
           "app_js": len(p05), "tail": len(p06),
           "live_sha256": hashlib.sha256(live_bytes).hexdigest()[:12],
           "live_bytes": len(live_bytes), "roundtrip_ok": True, "written": False}
    if not do_write:
        print(json.dumps(rep, ensure_ascii=False))
        return 0

    bk = SRC / "backups" / ("ssot3_" + STAMP)
    bk.mkdir(parents=True, exist_ok=True)
    # 기존 파일 전부 보관(.bak_ssot3) — delete=0: 옮기거나 복사만 한다
    for fn in ("01_head_open.html", "02_styles.css", "03_head_close.html", "05_app.js", "06_tail.html"):
        p = SRC / fn
        if p.is_file():
            shutil.copy2(p, bk / (fn + ".bak_ssot3"))
    for fn in ("build.py", "manifest.json", "resplit.py"):
        p = SRC / fn
        if p.is_file():
            shutil.copy2(p, bk / (fn + ".bak_ssot3"))
    shutil.copy2(LIVE, bk / "index.html.bak_ssot3")
    prev_body = bk / "04_body_prev"
    prev_body.mkdir(exist_ok=True)
    if BODY.is_dir():
        for p in sorted(BODY.iterdir()):
            if p.is_file():
                shutil.move(str(p), str(prev_body / p.name))
    BODY.mkdir(exist_ok=True)
    # 02_styles.css 는 더 이상 쓰지 않는다 — 백업 폴더로 옮겨 보관
    old_css = SRC / "02_styles.css"
    if old_css.is_file():
        shutil.move(str(old_css), str(bk / "02_styles.css.bak_ssot3.prev"))

    with open(SRC / "01_head_open.html", "w", encoding="utf-8", newline="") as f:
        f.write(p01)
    with open(SRC / "03_head_close.html", "w", encoding="utf-8", newline="") as f:
        f.write(p03)
    for n, (_, txt) in zip(names, parts):
        with open(BODY / n, "w", encoding="utf-8", newline="") as f:
            f.write(txt)
    with open(SRC / "05_app.js", "w", encoding="utf-8", newline="") as f:
        f.write(p05)
    with open(SRC / "06_tail.html", "w", encoding="utf-8", newline="") as f:
        f.write(p06)

    # 파일에서 다시 읽어 조립 검증 (build.py 와 같은 규칙)
    chunks = [pathlib.Path(SRC / "01_head_open.html").read_bytes(),
              pathlib.Path(SRC / "03_head_close.html").read_bytes()]
    chunk_names = ["01_head_open.html", "03_head_close.html"]
    for n in sorted(x.name for x in BODY.iterdir() if x.is_file() and not x.name.startswith(".") and ".bak" not in x.name):
        chunks.append((BODY / n).read_bytes())
        chunk_names.append("04_body/" + n)
    chunks.append(pathlib.Path(SRC / "05_app.js").read_bytes())
    chunk_names.append("05_app.js")
    chunks.append(pathlib.Path(SRC / "06_tail.html").read_bytes())
    chunk_names.append("06_tail.html")
    joined = b"".join(chunks)
    if joined != live_bytes:
        raise SystemExit("파일 재조립 검증 실패 — 백업에서 복구: %s" % bk)

    sha = hashlib.sha256(live_bytes).hexdigest()
    man = {"target": "../index.html", "source_sha256": sha, "size": len(live_bytes),
           "parts": chunk_names,
           "resplit_at": datetime.datetime.now().isoformat(timespec="seconds"),
           "resplit_note": "2026-12-25 ssot3: live index.html -> 01/03/04_body/05/06 (build.py --check match=True); 02_styles.css retired(CSS externalized)"}
    MANP.write_text(json.dumps(man, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    rep.update({"written": True, "backup": str(bk), "parts": len(chunk_names)})
    print(json.dumps(rep, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
