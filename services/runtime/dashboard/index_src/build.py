#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""index_src build: parts + 04_body/ chunks -> index.html

정본(single source of truth)
- 01_head_open.html 02_styles.css 03_head_close.html 05_app.js 06_tail.html : 그대로
- 04_body/ : 본문 HTML 과 인라인 <script> 를 파일 하나씩 나눠 둔 폴더. 파일 이름 순서대로 잇는다.
  (05_app.js 는 04_body/ 마지막에 열린 <script> 안 내용이고 06_tail.html 이 닫는다.)

쓰는 법
  python3 build.py --check   라이브와 같은지 크기·지문 검사만
  python3 build.py --write   조립해서 index.html 로 쓴다(먼저 라이브를 백업)
"""
import hashlib, os, sys

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
OUT_PATH = os.path.join(os.path.dirname(SRC_DIR), "index.html")
PARTS = ["01_head_open.html", "02_styles.css", "03_head_close.html",
         "04_body", "05_app.js", "06_tail.html"]


def _chunk_files(d):
    names = sorted(n for n in os.listdir(d)
                   if not n.startswith(".") and ".bak" not in n
                   and os.path.isfile(os.path.join(d, n)))  # 261220-913: 백업 조각이 본문에 섞여 홈이 두 벌 그려지던 것 방지
    return [os.path.join(d, n) for n in names]


def build(check_only=False):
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
    data = b"".join(chunks)
    if check_only:
        with open(OUT_PATH, "rb") as f:
            live = f.read()
        ok = (data == live)
        print("check %s: match=%s, build_size=%d, live_size=%d, sha256=%s"
              % (OUT_PATH, ok, len(data), len(live), hashlib.sha256(data).hexdigest()))
        sys.exit(0 if ok else 1)
    with open(OUT_PATH, "wb") as f:
        f.write(data)
    print("built %s: size=%d, sha256=%s" % (OUT_PATH, len(data), hashlib.sha256(data).hexdigest()))


USAGE = "사용법: build.py [--check|--write]  (인자 없음/--write=조립해서 index.html 쓰기, --check=검사만, -h/--help=이 도움말)"
if __name__ == "__main__":
    _args = sys.argv[1:]
    if _args in (["-h"], ["--help"]):
        print(USAGE); sys.exit(0)
    if _args not in ([], ["--check"], ["--write"]):
        print(USAGE, file=sys.stderr); sys.exit(2)
    build(check_only=_args == ["--check"])
