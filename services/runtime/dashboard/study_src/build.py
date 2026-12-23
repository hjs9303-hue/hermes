#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""study_src build: modules/*.html (기능별) -> study.html

정본(single source of truth)은 study_src/modules/ 의 기능별 모듈이다.
파일 이름 순서(00-head, 01-header, 02-view-home, ... 13-scripts-tail)대로
이어 붙인 뒤, 핵심 CSS/JS(모듈이 /study-app/ 아래로 참조하는 로컬 자산)를
전부 인라인해 study.html 을 만든다 (2026-12-21 공개 경로 사고: pages.dev
프록시가 /static/* 를 401로 막아 카카오 인앱에서 깨졌다. 교번·음악처럼
핵심은 인라인, 자산 파일은 정본으로 그대로 두고 빌드가 품는다).
JS 로직은 static/study_modules/js/ 의 기능별 파일이 정본이고,
13-scripts-tail.html 은 그 로딩 순서만 담는다.
자산 파일만 고쳤으면 build.py --write 를 다시 돌려야 라이브에 반영된다.
옛 조각(01_head_open 등)은 _legacy_parts_20261218/ 에 보관만 한다.

쓰는 법
  python3 build.py --check   라이브와 같은지 크기·지문 검사만
  python3 build.py --write   조립해서 study.html 로 쓴다(먼저 라이브를 백업)
"""
import hashlib, os, re, shutil, sys, datetime

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
MOD_DIR = os.path.join(SRC_DIR, "modules")
OUT_PATH = os.path.join(os.path.dirname(SRC_DIR), "study.html")


DASH_DIR = os.path.dirname(SRC_DIR)

def _inline_assets(html):
    """모듈의 로컬 stylesheet/script 참조를 파일 내용으로 바꿔 인라인한다.

    순서·위치는 그대로 둔다. script의 data-* 속성(pwa-install 등)은
    document.currentScript 로 읽으므로 인라인 태그에 남긴다.
    """
    def _read(url):
        rel = url.split("?")[0].lstrip("/")
        if rel.startswith("study-app/"):
            rel = rel[len("study-app/"):]
        fp = os.path.join(DASH_DIR, rel)
        with open(fp, encoding="utf-8") as f:
            return rel, f.read()
    def _css(m):
        rel, css = _read(m.group(1))
        return '<style data-inline="%s">\n%s\n</style>' % (rel, css.replace("</style", "<\\/style"))
    html = re.sub(r'<link[^>]+rel="stylesheet"[^>]+href="([^"]+)"[^>]*>', _css, html)
    html = re.sub(r'<link[^>]+href="([^"]+\.css[^"]*)"[^>]+rel="stylesheet"[^>]*>', _css, html)
    def _js(m):
        attrs = m.group(1)
        url = re.search(r'\bsrc="([^"]+)"', attrs).group(1)
        rel, js = _read(url)
        keep = "".join(' %s="%s"' % kv for kv in
                       re.findall(r'(data-[a-z-]+)="([^"]*)"', attrs))
        return '<script data-inline="%s"%s>\n%s\n</script>' % (
            rel, keep, js.replace("</script", "<\\/script"))
    html = re.sub(r'<script([^>]*\bsrc="[^"]+"[^>]*)>\s*</script>', _js, html)
    return html

def assemble():
    names = sorted(n for n in os.listdir(MOD_DIR)
                   if n.endswith(".html") and not n.startswith("."))
    chunks = []
    for n in names:
        with open(os.path.join(MOD_DIR, n), "rb") as f:
            chunks.append(f.read())
    html = b"".join(chunks).decode("utf-8")
    return names, _inline_assets(html).encode("utf-8")

# 261221-SGEM2: qa-* 노출·내부 문구 잔존 가드. 조립 결과와 정적 JS/CSS(백업 제외)를
# 검사해 내부 검수 표식이 화면 파일에 섞이면 --check/--write 모두 실패시킨다.
FORBIDDEN_PATTERNS = [
    (re.compile(rb"qa-[a-z0-9]", re.I), "qa-* 내부 표식"),
    ("390px 배치".encode("utf-8"), "내부 문구(390px 배치)"),
    (b"mobile_390_layout", "내부 문구(mobile_390_layout)"),
    # 261221-STUDY-UI-CLEAN1 재발 방지: 도식 미확인 라벨·법령 동일설명 반복
    ("아직 확인 안 됨</span>".encode("utf-8"), "도식 카드 미확인 라벨 재노출"),
    ("조문·숫자·기한을 단원별로 나눠".encode("utf-8"), "법령 카드 동일 설명 반복"),
]
STATIC_DIR = os.path.join(os.path.dirname(SRC_DIR), "static", "study_modules")


def guard_hits(data):
    hits = []
    targets = [("study.html(조립)", data)]
    for sub in ("js", "css"):
        d = os.path.join(STATIC_DIR, sub)
        if not os.path.isdir(d):
            continue
        for n in sorted(os.listdir(d)):
            if n.endswith((".js", ".css")) and ".bak" not in n:
                with open(os.path.join(d, n), "rb") as f:
                    targets.append(("static/study_modules/%s/%s" % (sub, n), f.read()))
    for label, blob in targets:
        for pat, desc in FORBIDDEN_PATTERNS:
            found = pat.search(blob) if hasattr(pat, "search") else (pat if pat in blob else None)
            if found:
                hits.append("%s: %s" % (label, desc))
    return hits


def build(check_only=False):
    names, data = assemble()
    hits = guard_hits(data)
    if hits:
        print("guard FAIL: " + "; ".join(hits), file=sys.stderr)
        sys.exit(1)
    if check_only:
        with open(OUT_PATH, "rb") as f:
            live = f.read()
        ok = (data == live)
        print("check %s: match=%s, guard=ok, modules=%d, build_size=%d, live_size=%d, sha256=%s"
              % (OUT_PATH, ok, len(names), len(data), len(live),
                 hashlib.sha256(data).hexdigest()))
        sys.exit(0 if ok else 1)
    if os.path.exists(OUT_PATH):
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        shutil.copy2(OUT_PATH, OUT_PATH + ".bak_build_" + stamp)
    with open(OUT_PATH, "wb") as f:
        f.write(data)
    print("built %s: modules=%d, size=%d, sha256=%s"
          % (OUT_PATH, len(names), len(data), hashlib.sha256(data).hexdigest()))


USAGE = """쓰는 법 (recognised-args-only)
  python3 build.py --check   라이브와 같은지 크기·지문 검사만
  python3 build.py --write   조립해서 study.html 로 쓴다(먼저 라이브를 백업)
그 밖의 인자(무인자·--help 포함)는 아무것도 쓰지 않고 이 도움말만 출력한다."""

if __name__ == "__main__":
    args = [a for a in sys.argv[1:]]
    unknown = [a for a in args if a not in ("--check", "--write")]
    if args in (["-h"], ["--help"]):
        print(USAGE)
        sys.exit(0)
    if unknown or (("--check" in args) and ("--write" in args)) or not args or len(args) != len(set(args)):
        print(USAGE, file=sys.stderr)
        sys.exit(2)
    build(check_only=("--check" in args))
