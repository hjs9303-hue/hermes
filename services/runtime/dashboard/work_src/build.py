#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""work_src build: 부품 + 04_body/ + modules/ -> work-app/index.html

정본(single source of truth)
- 01_head_open.html 02_styles.css 03_head_close.html 06_tail.html : 그대로
- 04_body/  : 본문 HTML (00_main.html) 과 <script> 여는 줄 (01_script_open.js)
- modules/  : 인라인 JS 를 기능별로 나눈 조각. 파일 이름 순서대로 이어 붙인다.
              조각은 통째로 한 <script> 안에 들어가므로 각 조각은 문법이 성립한다.

쓰는 법
  python3 build.py --check   라이브와 같은지 크기·지문 검사만 (라이브 안 건드림)
  python3 build.py --write   라이브를 백업(.bak_kr33)하고 합본으로 교체, 0444 로 잠금
"""
import argparse
import hashlib
import os
import re
import sys
import time

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
DASH = os.path.dirname(SRC_DIR)
OUT_PATH = os.path.join(DASH, "work-app", "index.html")
PARTS = ["01_head_open.html", "02_styles.css", "03_head_close.html",
         "04_body", "modules", "06_tail.html"]


def _chunk_files(d):
    # 261220-1745C: 백업 조각·하위 폴더를 합본에 넣지 않고, 빈 폴더는 실패로 알린다
    names = sorted(
        n for n in os.listdir(d)
        if not n.startswith(".") and ".bak" not in n and not n.endswith(("~", ".orig"))
        and os.path.isfile(os.path.join(d, n))
    )
    if not names:
        raise ValueError("조각 폴더가 비어 있어요: %s" % d)
    return [os.path.join(d, n) for n in names]


def assemble():
    chunks = []
    for p in PARTS:
        fp = os.path.join(SRC_DIR, p)
        if os.path.isdir(fp):
            for c in _chunk_files(fp):
                with open(c, "rb") as f:
                    chunks.append(f.read())
        else:
            with open(fp, "rb") as f:
                chunks.append(f.read())
    return _inline_shared_assets(b"".join(chunks))


def _inline_shared_assets(data):
    """공개 경로(pages.dev) 프록시는 /static/* 를 401로 막는다(2026-12-21 실측:
    업무앱 공용 자산 5건 401). /static/ 아래 CSS/JS 참조를 전부 인라인해
    공개에서도 핵심 자산이 죽지 않게 한다(교번·공부·음악과 같은 방식).
    JS 안의 </script> 문자열(주석 포함)은 <\\/script> 로 바꿔 태그 조기
    종료를 막는다 — pwa-install.js 주석의 </script> 가 인라인 태그를
    끊어 JS 오류 1건 + 본문으로 새어 나온 코드의 가로 넘침 92px 를 만들었다.
    script 의 data-* 속성은 document.currentScript 로 읽으므로 남긴다.
    """
    html = data.decode('utf-8')
    def _read(url):
        rel = url.split('?')[0].lstrip('/')
        with open(os.path.join(DASH, rel), encoding='utf-8') as f:
            return rel, f.read()
    def _css(m):
        rel, css = _read(m.group(1))
        return '<style data-inline="%s">\n%s\n</style>' % (
            rel, css.replace('</style', '<\\/style'))
    html = re.sub(r'<link[^>]+rel="stylesheet"[^>]+href="(/static/[^"]+)"[^>]*>', _css, html)
    html = re.sub(r'<link[^>]+href="(/static/[^"]+\.css[^"]*)"[^>]+rel="stylesheet"[^>]*>', _css, html)
    def _js(m):
        attrs = m.group(1)
        url = re.search(r'\bsrc="([^"]+)"', attrs).group(1)
        rel, js = _read(url)
        keep = "".join(' %s="%s"' % kv for kv in
                       re.findall(r'(data-[a-z-]+)="([^"]*)"', attrs))
        return '<script data-inline="%s"%s>\n%s\n</script>' % (
            rel, keep, js.replace('</script', '<\\/script'))
    html = re.sub(r'<script([^>]*\bsrc="/static/[^"]+"[^>]*)>\s*</script>', _js, html)
    left = re.findall(r'(?:src|href)="/static/[^"]+"', html)
    assert not left, '인라인 안 된 /static 참조 남음: %s' % left
    return html.encode('utf-8')

def build(check_only=False):
    try:
        data = assemble()
    except (OSError, ValueError) as exc:
        print("FAIL assemble:", exc)
        sys.exit(2)
    if not data:
        print("FAIL assemble: 빈 합본")
        sys.exit(2)
    sha = hashlib.sha256(data).hexdigest()
    if check_only:
        if not os.path.exists(OUT_PATH):
            print("check %s: live missing" % OUT_PATH)
            sys.exit(2)
        with open(OUT_PATH, "rb") as f:
            live = f.read()
        ok = (data == live)
        print("check %s: match=%s, build_size=%d, live_size=%d, sha256=%s"
              % (OUT_PATH, ok, len(data), len(live), sha))
        sys.exit(0 if ok else 1)
    if os.path.exists(OUT_PATH):
        bak = OUT_PATH + ".bak_kr33_work_src_" + time.strftime("%Y%m%d_%H%M%S")
        with open(OUT_PATH, "rb") as f:
            old = f.read()
        with open(bak, "wb") as f:
            f.write(old)
        print("backup", bak)
        try:
            os.chmod(OUT_PATH, 0o644)
        except OSError:
            pass
    with open(OUT_PATH, "wb") as f:
        f.write(data)
    try:
        os.chmod(OUT_PATH, 0o444)
    except OSError:
        pass
    print("built %s: size=%d, sha256=%s" % (OUT_PATH, len(data), sha))


if __name__ == "__main__":
    # 261220-1745C: --help·모르는 인자는 라이브를 덮지 않는다(인자 없음/--write만 쓰기)
    ap = argparse.ArgumentParser(description="work_src 조각을 work-app/index.html로 조립")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true", help="라이브와 같은지만 검사")
    group.add_argument("--write", action="store_true", help="라이브를 합본으로 교체")
    args = ap.parse_args()
    build(check_only=args.check)
