#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261217-124 생활앱 유주 기록 탭 완료 검사 — 파일·잠금·사진 경로·화면 응답."""
import json
import pathlib
import re
import subprocess
import sys
import urllib.error
import urllib.request

DASH = pathlib.Path("/home/fred9303/.hermes/services/runtime/dashboard")
BASE = "http://127.0.0.1:8082"
TOK = pathlib.Path("/tmp/life_tok.txt")
fails = []


def ok(msg):
    print("OK", msg)


def bad(msg):
    fails.append(msg)
    print("NG", msg)


def code(path, cookie=None):
    h = {"Cookie": cookie} if cookie else {}
    try:
        with urllib.request.urlopen(urllib.request.Request(BASE + path, headers=h), timeout=15) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception as e:
        return "ERR:%s" % e


# 1) 파일
files = ["life.html", "life_src/template.html", "life_src/build_life.py",
         "life_src/modules/00-core.js", "life_src/modules/10-home.js",
         "life_src/modules/30-nav.js", "life_src/modules/60-yuju.js",
         "routes/life.py", "life_src/dist/life.html"]
for f in files:
    p = DASH / f
    if p.is_file() and p.stat().st_size > 500:
        ok("파일 %s (%dB)" % (f, p.stat().st_size))
    else:
        bad("파일 없음/빈 파일 %s" % f)

# 2) 라이브 합본에 유주 탭 코드
live = (DASH / "life.html").read_text(encoding="utf-8")
for token in ("renderYuju", "isYujuTask", "api/yuju/photo", "isRecord", "taskItems", "YUJU_KINDS"):
    if token in live:
        ok("라이브 코드 %s" % token)
    else:
        bad("라이브 코드 빠짐 %s" % token)

# 3) JS 문법 (합본 스크립트)
js = re.search(r"<script>(.*?)</script>", live, re.S)
if js:
    tmp = pathlib.Path("/tmp/verify_124_body.js")
    tmp.write_text(js.group(1), encoding="utf-8")
    r = subprocess.run(["node", "--check", str(tmp)], capture_output=True, text=True, timeout=60)
    (ok if r.returncode == 0 else bad)("JS 문법(node --check)")
else:
    bad("스크립트 블록을 찾지 못함")

# 4) 파이썬 문법
r = subprocess.run([sys.executable, "-m", "py_compile", str(DASH / "routes" / "life.py")],
                   capture_output=True, text=True, timeout=60)
(ok if r.returncode == 0 else bad)("routes/life.py py_compile")

# 5) 잠금과 열림
cookie = TOK.read_text().strip() if TOK.is_file() else ""
pairs = [("/life-app", 401), ("/life-app/test", 401), ("/life-app/api/items", 401)]
for path, want in pairs:
    got = code(path)
    (ok if got == want else bad)("잠금 없음 %s → %s (기대 %s)" % (path, got, want))
if cookie:
    for path, want in [("/life-app", 200), ("/life-app/test", 200)]:
        got = code(path, cookie)
        (ok if got == want else bad)("쿠키 %s → %s (기대 %s)" % (path, got, want))
    try:
        with urllib.request.urlopen(urllib.request.Request(BASE + "/life-app/api/items",
                                                           headers={"Cookie": cookie}), timeout=15) as r2:
            d = json.load(r2)
        (ok if d.get("ok") else bad)("api/items ok=%s items=%d" % (d.get("ok"), len(d.get("items") or [])))
    except Exception as e:
        bad("api/items 읽기 실패 %s" % e)
else:
    bad("시험용 쿠키 파일 없음(/tmp/life_tok.txt)")

# 6) 사진 저장 자리
photo_dir = pathlib.Path("/mnt/nas_10tb/사진백업/유주_기록")
(ok if photo_dir.is_dir() else bad)("사진 폴더 %s" % photo_dir)

print("\n결과:", "통과" if not fails else "실패 %d건" % len(fails))
sys.exit(0 if not fails else 1)
