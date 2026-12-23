#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""news_src build: modules/ 조각 -> news-feed.js, 껍데기 정본 -> news.html·news2.html

261222-ALIGN-TOK2: 껍데기 HTML 정본은 news_src/news.html·news_src/news2.html 이다.
공통 토큰 태그(common_design_tokens.css·theme-switcher.js)는 정본에 들어 있고,
빌드가 토큰 태그 없이는 검사·쓰기를 거부하므로 재배포해도 토큰이 사라지지 않는다.
라이브 껍데기를 직접 고치지 말고 정본을 고친 뒤 build.py --write 로 내보낸다.

정본(single source of truth): news_src/modules/*.js 를 이름 순서대로 이어 붙인 것이
대시보드 news-feed.js 다. 조각 하나만 고치고 build.py --write 로 합본을 낸다.

쓰는 법
  python3 build.py --check   라이브와 같은지 크기·지문 검사만 (라이브 안 건드림)
  python3 build.py --write   라이브를 백업(.bak_kr33)하고 합본으로 교체, 0444 로 잠금
"""
import argparse
import hashlib
import os
import sys
import time

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
DASH = os.path.dirname(SRC_DIR)
OUT_PATH = os.path.join(DASH, "news-feed.js")
MOD_DIR = os.path.join(SRC_DIR, "modules")
# 261222-ALIGN-TOK2: 껍데기 정본 (news_src/<이름> -> 대시보드/<이름>)
SHELLS = ["news.html", "news2.html"]
TOKEN_TAGS = [b"common_design_tokens.css", b"theme-switcher.js"]


def assemble():
    chunks = []
    for n in sorted(os.listdir(MOD_DIR)):
        # 261220-1750B: 백업 조각·폴더를 합본에 넣지 않는다
        if n.startswith(".") or ".bak" in n or n.endswith(("~", ".orig")):
            continue
        if not os.path.isfile(os.path.join(MOD_DIR, n)):
            continue
        with open(os.path.join(MOD_DIR, n), "rb") as f:
            chunks.append(f.read())
    return b"".join(chunks)



def shell_data(name):
    """껍데기 정본을 읽고 공통 토큰 태그가 둘 다 있는지 강제한다."""
    path = os.path.join(SRC_DIR, name)
    if not os.path.exists(path):
        print("FAIL shell %s: 정본 없음 (%s)" % (name, path))
        sys.exit(2)
    with open(path, "rb") as f:
        data = f.read()
    missing = [t.decode() for t in TOKEN_TAGS if t not in data]
    if missing:
        print("FAIL shell %s: 공통 토큰 태그 없음 %s" % (name, missing))
        sys.exit(2)
    return data


def build_shells(check_only=False):
    """껍데기 정본을 라이브와 견주거나(--check) 라이브로 내보낸다(--write)."""
    ok_all = True
    for name in SHELLS:
        data = shell_data(name)
        live_path = os.path.join(DASH, name)
        if check_only:
            if not os.path.exists(live_path):
                print("check %s: live missing" % live_path)
                ok_all = False
                continue
            with open(live_path, "rb") as f:
                live = f.read()
            ok = (data == live)
            ok_all = ok_all and ok
            print("check %s: match=%s, build_size=%d, live_size=%d, token_tags=%d"
                  % (live_path, ok, len(data), len(live), len(TOKEN_TAGS)))
            continue
        if os.path.exists(live_path):
            with open(live_path, "rb") as f:
                old = f.read()
            if old == data:
                print("shell %s: 이미 정본과 같음 (size=%d)" % (name, len(data)))
                continue
            bak = live_path + ".bak_261222-ALIGN-TOK2_" + time.strftime("%Y%m%d_%H%M%S")
            with open(bak, "wb") as f:
                f.write(old)
            print("backup", bak)
            try:
                os.chmod(live_path, 0o664)
            except OSError:
                pass
        with open(live_path, "wb") as f:
            f.write(data)
        print("built %s: size=%d, token_tags=%d" % (live_path, len(data), len(TOKEN_TAGS)))
    return ok_all


def build(check_only=False):
    data = assemble()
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
        shells_ok = build_shells(check_only=True)
        sys.exit(0 if (ok and shells_ok) else 1)
    if os.path.exists(OUT_PATH):
        bak = OUT_PATH + ".bak_kr33_news_src_" + time.strftime("%Y%m%d_%H%M%S")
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
    build_shells(check_only=False)


if __name__ == "__main__":
    # 261220-1750B: --help·모르는 인자·무인자는 라이브를 덮지 않는다
    ap = argparse.ArgumentParser(description="news_src 조각을 news-feed.js로 조립")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true", help="라이브와 같은지만 검사")
    group.add_argument("--write", action="store_true", help="라이브를 합본으로 교체")
    args = ap.parse_args()
    build(check_only=not args.write)
