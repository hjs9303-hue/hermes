#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261213-165 대시보드 캐시 버전 자동 넣기.

화면 html 이 부르는 /static/... 파일의 ?v= 값을 파일 내용 해시로 다시 적는다.
사람이 손으로 버전을 올리지 않아도, 파일이 바뀌면 다음 실행에서 버전이 따라 바뀐다.
server.py 는 건드리지 않는다.

사용:
  python3 bump_asset_versions.py            # 실제 반영
  python3 bump_asset_versions.py --dry-run  # 무엇이 바뀔지만 보기
"""
import argparse
import hashlib
import io
import os
import re
import shutil
import sys
import time

DASH = os.environ.get("DASHBOARD_DIR", "/home/fred9303/.hermes/services/runtime/dashboard")
LOG = os.path.expanduser("~/.hermes/logs/asset_version_bump.log")

# 화면 파일들. 새 화면이 생기면 여기에 추가한다.
PAGES = ["index.html", "collab.html", "study.html", "music.html", "invest.html", "aptech.html"]

QUEUE = "/home/fred9303/.hermes/local_queue/백로그_큐/진행중"


def busy_pages():
    """진행중 티켓이 target 으로 잡고 있는 화면 파일 이름 집합."""
    out = set()
    try:
        for who in os.listdir(QUEUE):
            d = os.path.join(QUEUE, who)
            if not os.path.isdir(d):
                continue
            for fn in os.listdir(d):
                if not fn.endswith(".md"):
                    continue
                try:
                    head = io.open(os.path.join(d, fn), encoding="utf-8").read(4000)
                except Exception:
                    continue
                for line in head.splitlines():
                    if line.lower().startswith("target:"):
                        for tok in re.split(r"[,\s]+", line.split(":", 1)[1]):
                            tok = tok.strip().strip('"\'')
                            if tok.endswith(".html"):
                                out.add(os.path.basename(tok))
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return out

# /static/...?v=...  — 앞에 https://... 가 붙은 외부 주소는 /static/ 이 아니라서 걸리지 않는다.
PAT = re.compile(r'(/static/[A-Za-z0-9_./\-]+)\?v=[^"\'\s&>]*')


def log(msg):
    line = "[%s] %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
    print(line)
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with io.open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


def asset_hash(rel):
    """'/static/js/a.js' -> 내용 해시 8자. 파일이 없으면 None."""
    path = os.path.join(DASH, rel.lstrip("/"))
    if not os.path.isfile(path):
        return None
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()[:8]


def bump_page(page, dry_run):
    path = os.path.join(DASH, page)
    if not os.path.isfile(path):
        return 0
    src = io.open(path, encoding="utf-8").read()
    changed = []

    def repl(m):
        rel, = m.groups()
        hv = asset_hash(rel)
        if not hv:
            return m.group(0)          # 없는 파일은 그대로 둔다
        new = "%s?v=%s" % (rel, hv)
        if new != m.group(0):
            changed.append((m.group(0), new))
        return new

    out = PAT.sub(repl, src)
    if not changed:
        return 0
    # 실제로 바꿀 게 있을 때만: 방금 누가 고치고 있으면 이번 회차는 건너뛴다 (덮어쓰기 사고 방지).
    # 진짜 충돌 방지는 위 busy_pages()(진행중 티켓 target)가 맡고, 이건 쓰는 도중의 반쯤 쓴 파일을
    # 읽지 않기 위한 짧은 안전장치다. 다음 회차(10분)에서 다시 시도한다.
    min_age = float(os.environ.get("KR3_MIN_AGE", "20"))
    age = time.time() - os.stat(path).st_mtime
    if age < min_age and not dry_run:
        log("SKIP %s — %d초 전에 수정됨(작업 중으로 봄, %d곳 대기)" % (page, int(age), len(changed)))
        return 0
    if dry_run:
        for a, b in changed:
            log("[dry] %s  %s -> %s" % (page, a, b))
        return len(changed)

    stamp = time.strftime("%Y%m%d_%H%M%S")
    shutil.copy2(path, path + ".bak_kr3_" + stamp)
    io.open(path, "w", encoding="utf-8").write(out)
    for a, b in changed:
        log("%s  %s -> %s" % (page, a, b))
    try:
        mirror_src(page, changed)
    except Exception as exc:
        log("SKIP 정본 반영 %s — %s" % (page, str(exc)[:120]))
    return len(changed)


def mirror_src(page, changed):
    """261217-137(제안 218): 라이브에 적은 ?v= 값을 정본(src)에도 같이 적는다.

    이 도구는 라이브 html 만 고쳐 왔다. 그래서 모듈 파일이 바뀐 뒤에는
    라이브의 ?v= 와 정본의 ?v= 가 달라져 app_src_guard 가 '정본 vs 라이브 어긋남'으로 잡았다.
    같은 치환을 정본 조각에도 넣으면 check 가 다시 match=True 로 돌아온다.
    """
    stem = os.path.splitext(os.path.basename(page))[0]
    sdir = os.path.join(os.path.dirname(os.path.join(DASH, page)), stem + "_src")
    if not os.path.isdir(sdir):
        return 0
    n = 0
    for root, _dirs, files in os.walk(sdir):
        for fn in files:
            if not fn.endswith((".html", ".css", ".js")):
                continue
            fp = os.path.join(root, fn)
            try:
                body = io.open(fp, encoding="utf-8").read()
            except Exception:
                continue
            orig = body
            for a, b in changed:
                body = body.replace(a, b)
            if body != orig:
                io.open(fp, "w", encoding="utf-8").write(body)
                n += 1
    if n:
        log("%s 정본 %d개 파일에 같은 버전값을 적음" % (page, n))
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--quiet", action="store_true", help="바뀐 게 없으면 로그를 남기지 않는다")
    args = ap.parse_args()

    total = 0
    busy = busy_pages()
    if busy:
        log("작업 중인 화면이라 건너뜀: %s" % ", ".join(sorted(busy)))
    for page in PAGES:
        if page in busy:
            continue
        try:
            total += bump_page(page, args.dry_run)
        except Exception as e:
            log("ERROR %s: %s" % (page, e))
    if total:
        log("버전 %d곳 갱신%s" % (total, " (dry-run)" if args.dry_run else ""))
    elif not args.quiet:
        log("바뀐 버전 없음")
    return 0


if __name__ == "__main__":
    sys.exit(main())
