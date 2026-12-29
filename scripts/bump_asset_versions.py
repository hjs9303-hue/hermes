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
import json
import os
import re
import shutil
import sys
import time

DASH = os.environ.get("DASHBOARD_DIR", "/home/fred9303/.hermes/services/runtime/dashboard")
LOG = os.path.expanduser("~/.hermes/logs/asset_version_bump.log")

# 화면 파일들. 새 화면이 생기면 여기에 추가한다.
PAGES = ["index.html", "collab.html", "study.html", "music.html", "invest.html", "aptech.html", "shift.html", "watch.html"]

# 261229-595: 진행중 티켓의 target_file/files 도 '그 화면을 잡은 것'으로 센다.
#   예전에는 진행중/<who>/ 하위만 보고 'target:' 줄만 읽어서 busy_pages() 가 늘 빈 집합이었다
#   (티켓은 target_file:/files: 를 쓰고, 진행중 루트에 파일이 놓이기도 한다).
#   시험용: BUMP_QUEUE_DIR 로 진행중 폴더를 바꿔 끼울 수 있다.
QUEUE = os.environ.get("BUMP_QUEUE_DIR") or "/home/fred9303/.hermes/local_queue/백로그_큐/진행중"
BASELINE = os.environ.get("BUMP_BASELINE") or "/home/fred9303/.hermes/state/ui_build_sha_baseline.json"


def _busy_from_text(head):
    """티켓 머리말에서 target:/target_file:/files: 줄의 .html 파일을 모은다.
    이름만 적힌 토큰('study.html')은 화면 이름으로, 경로가 붙은 토큰('reading-v2/index.html')은
    경로 그대로 넣는다 — basename 으로 뭉개면 다른 폴더의 index.html 까지 그 화면으로 오인한다."""
    out = set()
    for line in head.splitlines():
        low = line.lower()
        if not (low.startswith("target:") or low.startswith("target_file:") or low.startswith("files:")):
            continue
        val = line.split(":", 1)[1] if ":" in line else ""
        for tok in re.split(r"[,\s]+", val):
            tok = tok.strip().strip("\"'[]{}")
            if not tok.lower().endswith(".html"):
                continue
            if "/" in tok:
                out.add(os.path.normpath(tok))
            else:
                out.add(tok)
    return out


def busy_pages():
    """진행중 티켓이 target/target_file/files 로 잡고 있는 화면 파일 이름 집합."""
    out = set()
    try:
        cand = []
        for name in os.listdir(QUEUE):
            full = os.path.join(QUEUE, name)
            if os.path.isdir(full):
                for fn in os.listdir(full):
                    if fn.endswith(".md") and ".bak" not in fn:
                        cand.append(os.path.join(full, fn))
            elif name.endswith(".md") and ".bak" not in name:
                cand.append(full)
        for fp in cand:
            try:
                head = io.open(fp, encoding="utf-8").read(4000)
            except Exception:
                continue
            out |= _busy_from_text(head)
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


def asset_hash(rel, algo="md5"):
    """'/static/js/a.js' -> 내용 해시 8자. 파일이 없으면 None.
    261229-595: 화면마다 쓰는 해시가 다르다(index_src 는 sha256[:8], shift 는 md5[:8]).
    지금 화면에 적힌 ?v= 가 sha256 과 맞으면 sha256 을, 아니면 md5 를 쓴다(빌드 검사와 어긋나지 않게)."""
    path = os.path.join(DASH, rel.lstrip("/"))
    if not os.path.isfile(path):
        return None
    h = hashlib.sha256() if algo == "sha" else hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()[:8]


def page_hash_algo(src):
    """화면에 이미 적힌 ?v= 하나라도 sha256[:8] 과 같으면 'sha', 아니면 'md5'."""
    for m in PAT.finditer(src):
        rel = m.group(1)
        ver = m.group(0).split("?v=", 1)[1]
        hv_sha = asset_hash(rel, "sha")
        if hv_sha and ver == hv_sha:
            return "sha"
    return "md5"


def bump_page(page, dry_run):
    path = os.path.join(DASH, page)
    if not os.path.isfile(path):
        return 0
    src = io.open(path, encoding="utf-8").read()
    changed = []

    _algo = page_hash_algo(src)

    def repl(m):
        rel, = m.groups()
        hv = asset_hash(rel, _algo)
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
    mode0 = os.stat(path).st_mode & 0o777
    ro = (mode0 & 0o222) == 0
    try:
        # 261229-595: 화면 html 이 0444 잠금이면 쓰기가 PermissionError 로 죽어 ?v= 가 영영 안 바뀌었다.
        #   잠깐 0644 로 열고 쓰고, 원래 모드(0444)로 곧바로 되돌린다(safe_edit.py 와 같은 방식).
        if ro:
            os.chmod(path, 0o644)
        io.open(path, "w", encoding="utf-8").write(out)
    finally:
        if ro:
            os.chmod(path, mode0)
    for a, b in changed:
        log("%s  %s -> %s" % (page, a, b))
    try:
        mirror_src(page, changed)
    except Exception as exc:
        log("SKIP 정본 반영 %s — %s" % (page, str(exc)[:120]))
    _prune_baseline(changed)
    return len(changed)


def _prune_baseline(changed):
    """261229-595: ?v= 를 실제 해시로 바꿔 준 항목은 ui_dynamic_gate 기준선에서 지운다(기준선 초기화).
    기준선 형식: "<asset>|v|actual_sha8" 목록. 남은 불일치만 남긴다. 롤백: BUMP_BASELINE_PRUNE_V1=0."""
    if os.environ.get("BUMP_BASELINE_PRUNE_V1", "1").strip() == "0":
        return 0
    try:
        if not os.path.isfile(BASELINE):
            return 0
        old = json.load(io.open(BASELINE, encoding="utf-8"))
        if not isinstance(old, list) or not old:
            return 0
        fixed = set()
        for a, b in changed:
            try:
                rel_old = a.split("?v=", 1)[0]
                v_old = a.split("?v=", 1)[1]
            except IndexError:
                continue
            fixed.add((rel_old, v_old))
        keep = []
        for sig in old:
            parts = str(sig).split("|")
            if len(parts) >= 2 and (parts[0], parts[1]) in fixed:
                continue
            keep.append(sig)
        if len(keep) == len(old):
            return 0
        tmp = BASELINE + ".tmp.%d" % os.getpid()
        io.open(tmp, "w", encoding="utf-8").write(json.dumps(keep, ensure_ascii=False, indent=1))
        os.replace(tmp, BASELINE)
        log("기준선 정리 %d → %d" % (len(old), len(keep)))
        return len(old) - len(keep)
    except Exception as exc:
        log("기준선 정리 SKIP — %s" % str(exc)[:120])
        return 0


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
            if not fn.endswith((".html", ".css", ".js", ".part")):  # .part: collab_src 조각(261229-595)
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
        if page in busy or os.path.normpath(os.path.join(DASH, page)) in busy:
            continue
        try:
            total += bump_page(page, args.dry_run)
        except Exception as e:
            log("ERROR %s: %s" % (page, e))
    if total:
        log("버전 %d곳 갱신%s" % (total, " (dry-run)" if args.dry_run else ""))
    elif not args.quiet:
        log("바뀐 버전 없음")
    # 기계가 읽는 요약 한 줄(주기 훅·검증용): BUMP total=N busy=K
    print("BUMP total=%d busy=%d%s" % (total, len(busy), " dry_run=1" if args.dry_run else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
