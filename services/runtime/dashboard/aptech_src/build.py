#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aptech_src build: parts + 04_body/ chunks -> aptech.html

정본(single source of truth)
- 01_head_open.html 02_styles.css 03_head_close.html 05_app.js 06_tail.html : 그대로
- 04_body/  : 본문 HTML 과 인라인 <script> 를 파일 하나씩(00.html, 01.js, ...) 나눠 둔 폴더.
              파일 이름 순서대로 이어 붙인다. 04_body/ 를 고치면 여기서 다시 조립한다.

쓰는 법
  python3 build.py --check   라이브와 같은지 크기·지문 검사만
  python3 build.py --write   조립해서 aptech.html 로 쓴다(먼저 라이브를 백업)
"""
import argparse, hashlib, os, sys

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
OUT_PATH = os.path.join(os.path.dirname(SRC_DIR), "aptech.html")
PARTS = ["01_head_open.html", "02_styles.css", "03_head_close.html",
         "04_body", "05_app.js", "06_tail.html"]


def _chunk_files(d):
    # 261220-1750D: 백업 조각·폴더 제외, 빈 폴더는 실패로 알린다
    names = sorted(n for n in os.listdir(d)
                   if not n.startswith(".") and ".bak" not in n
                   and not n.endswith(("~", ".orig"))
                   and os.path.isfile(os.path.join(d, n)))
    if not names:
        raise ValueError("조각 폴더가 비어 있어요: %s" % d)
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
    if not data:
        print("FAIL assemble: 빈 합본")
        sys.exit(2)
    if check_only:
        if not os.path.exists(OUT_PATH):
            print("check %s: live missing" % OUT_PATH)
            sys.exit(2)
        with open(OUT_PATH, "rb") as f:
            live = f.read()
        ok = (data == live)
        print("check %s: match=%s, build_size=%d, live_size=%d, sha256=%s"
              % (OUT_PATH, ok, len(data), len(live), hashlib.sha256(data).hexdigest()))
        sys.exit(0 if ok else 1)
    # 261218-9944: 쓰기 전에 라이브 백업을 남긴다
    import time as _t
    if os.path.exists(OUT_PATH):
        bkdir = os.path.join(SRC_DIR, "backups")
        os.makedirs(bkdir, exist_ok=True)
        with open(OUT_PATH, "rb") as _f:
            _old = _f.read()
        if _old != data:
            bk = os.path.join(bkdir, "aptech.html.bak_%s" % _t.strftime("%Y%m%d_%H%M%S"))
            with open(bk, "wb") as _f:
                _f.write(_old)
            print("backup:", bk)
    with open(OUT_PATH, "wb") as f:
        f.write(data)
    print("built %s: size=%d, sha256=%s" % (OUT_PATH, len(data), hashlib.sha256(data).hexdigest()))


if __name__ == "__main__":
    # 261220-1750D: --help·모르는 인자·무인자는 라이브를 덮지 않는다
    ap = argparse.ArgumentParser(description="aptech_src 조각을 aptech.html로 조립")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true", help="라이브와 같은지만 검사")
    group.add_argument("--write", action="store_true", help="라이브를 합본으로 교체")
    args = ap.parse_args()
    try:
        build(check_only=not args.write)
    except (OSError, ValueError) as exc:
        print("FAIL assemble:", exc)
        sys.exit(2)


def main():
    pass
