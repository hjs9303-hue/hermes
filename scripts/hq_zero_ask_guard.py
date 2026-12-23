#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261221-COMM1 (keyring_4): 총괄_함 0바이트 빈 답장 가드.

총괄_함/ 의 REPLY_*.md 중 크기 0인 파일을 찾아
  (1) 반영완료/ 로 넘기지 않고
  (2) 공유/제미나이_발신함/ 에 ASK_ 재요청을 만들고
  (3) state/hq_zero_ask_seen.json 으로 같은 파일을 두 번 재요청하지 않는다.

쓰기:
  hq_zero_ask_guard.py            # 실제 재요청 생성
  hq_zero_ask_guard.py --dry-run  # 목록만
  hq_zero_ask_guard.py --selftest # 합성 폴더로 검증 (실제 폴더 미사용)
종료코드: 0 정상, 1 오류.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time

SHARED = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유"
STATE = "/home/fred9303/.hermes/state/hq_zero_ask_seen.json"


def _load_seen(path):
    try:
        d = json.loads(open(path, encoding="utf-8").read())
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save_seen(path, seen):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(seen, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _ask_body(rel_name, stamp_human):
    slug = rel_name[len("REPLY_ASK_"):] if rel_name.startswith("REPLY_ASK_") else rel_name[len("REPLY_"):]
    return """# ASK 재요청 — 0바이트 빈 답장 자동 재요청

- **원본 회신 파일**: `%s`
- **회수 위치**: `공유/총괄_함/%s` (크기 0바이트, 감지 %s)
- **가드**: 0바이트 빈 문서는 `반영완료/`로 넘기지 않고 이 ASK_ 재요청을 만든다(261221-COMM1).

## 요청
아래 자문 요청에 대한 회신 본문을 다시 작성해 `공유/총괄_함/REPLY_%s` 로 올려 주세요.

## 왜 재요청하나
- 이전 회신이 **0바이트**로 도착해 내용이 비어 있었습니다. 빈 문서는 반영으로 볼 수 없습니다.
- 같은 요청을 두 번 보내는 낭비를 줄이려면 회신을 올리기 전에 **본문 길이가 0이 아닌지** 확인해 주세요.

## 원래 요청
%s
""" % (rel_name, rel_name, stamp_human, slug, slug.replace("_", " "))


def scan(box, outbox, seen, dry_run=False):
    made, skipped, errors = [], [], []
    if not os.path.isdir(box):
        return made, skipped, [("총괄_함 없음", box)]
    stamp = time.strftime("%Y%m%d_%H%M%S")
    human = time.strftime("%Y-%m-%d %H:%M")
    for name in sorted(os.listdir(box)):
        p = os.path.join(box, name)
        if not os.path.isfile(p) or not name.startswith("REPLY_"):
            continue
        try:
            size = os.path.getsize(p)
        except OSError as e:
            errors.append((name, str(e)))
            continue
        if size != 0:
            continue
        key = name
        if seen.get(key):
            skipped.append((name, "이미 재요청함(%s)" % seen[key]))
            continue
        slug = name[len("REPLY_ASK_"):] if name.startswith("REPLY_ASK_") else name[len("REPLY_"):]
        ask_name = "ASK_%s_%s" % (stamp, slug)
        if dry_run:
            made.append(ask_name)
            continue
        try:
            os.makedirs(outbox, exist_ok=True)
            dst = os.path.join(outbox, ask_name)
            tmp = dst + ".kr4tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                fh.write(_ask_body(name, human))
            os.replace(tmp, dst)
            seen[key] = ask_name
            made.append(ask_name)
        except OSError as e:
            errors.append((name, str(e)))
    return made, skipped, errors


def selftest():
    root = tempfile.mkdtemp(prefix="hqzero_")
    box = os.path.join(root, "총괄_함")
    out = os.path.join(root, "제미나이_발신함")
    st = os.path.join(root, "seen.json")
    os.makedirs(box)
    open(os.path.join(box, "REPLY_ASK_x_빈것.md"), "w").close()          # 0바이트 → 재요청
    open(os.path.join(box, "REPLY_ASK_x_정상.md"), "w").write("본문")     # 정상 → 제외
    open(os.path.join(box, "다른문서.md"), "w").close()                  # REPLY_ 아님 → 제외
    seen = {}
    m1, s1, e1 = scan(box, out, seen, dry_run=False)
    ok1 = len(m1) == 1 and not e1 and os.path.getsize(os.path.join(out, m1[0])) > 0
    _save_seen(st, seen)
    seen2 = _load_seen(st)
    m2, s2, e2 = scan(box, out, seen2, dry_run=False)
    ok2 = len(m2) == 0 and len(s2) == 1          # 두 번째 회차엔 재요청 안 함
    m3, _, _ = scan(box, out, {}, dry_run=True)
    ok3 = len(m3) == 1                            # dry-run 은 목록만
    print("selftest: first=%s idempotent=%s dryrun=%s" % (ok1, ok2, ok3))
    return 0 if (ok1 and ok2 and ok3) else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--shared", default=SHARED)
    ap.add_argument("--state", default=STATE)
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    box = os.path.join(a.shared, "총괄_함")
    out = os.path.join(a.shared, "제미나이_발신함")
    seen = _load_seen(a.state)
    made, skipped, errors = scan(box, out, seen, dry_run=a.dry_run)
    if not a.dry_run:
        try:
            _save_seen(a.state, seen)
        except OSError as e:
            errors.append(("state 저장", str(e)))
    print("0바이트 재요청 %d건 · 건너뜀 %d · 오류 %d%s" % (
        len(made), len(skipped), len(errors), " (dry-run)" if a.dry_run else ""))
    for m in made:
        print("  +", m)
    for s in skipped:
        print("  -", s[0], "|", s[1])
    for e in errors:
        print("  !", e[0], "|", e[1])
    return 1 if errors else 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
