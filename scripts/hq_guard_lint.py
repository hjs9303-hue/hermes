#!/usr/bin/env python3
"""hq_guard_lint — `if __name__ == "__main__":` 뒤에 정의된 함수·클래스를 찾는다.

왜: 그 뒤에 def 가 있으면 `python3 파일.py` 로 실행할 때 main() 이 먼저 돌아
정의가 아직 없어 NameError 로 죽는다. 2026-12-13~14 에 같은 병이 두 번 났다
(hq_truth 의 store_drift, queue_board 의 _check_syntax_gate_for_done — 뒤엣것은
모든 티켓 완료를 막았다). 토큰 0으로 매 5분 검사한다.

출력: {"ok": true, "가드뒤정의": N, "목록": ["파일:줄 이름", ...]}
"""
import glob
import json
import os
import re

HOME = os.path.expanduser("~")
TARGETS = [os.path.join(HOME, ".hermes", "scripts", "*.py"),
           os.path.join(HOME, "bridge_modules", "*.py")]
GUARD = re.compile(r'^if\s+__name__\s*==\s*["\']__main__["\']\s*:')
DEF = re.compile(r'^(def|class)\s+([A-Za-z_][A-Za-z0-9_]*)\s*[(:]')
_RE_CACHE = {}

import sys as _sys
USAGE = '사용법: hq_guard_lint.py [파일·글롭 패턴...]  (무인자=기본 대상 검사)'
_args = _sys.argv[1:]
if _args in (['-h'], ['--help']):
    print(USAGE)
    raise SystemExit(0)
if any(a.startswith('-') for a in _args):
    print(USAGE, file=_sys.stderr)
    raise SystemExit(2)
if _args:  # 시험용: 파일·글롭을 직접 받는다
    TARGETS = _args

found = []
for pattern in TARGETS:
    for path in glob.glob(pattern):
        if ".bak" in os.path.basename(path):
            continue
        try:
            _txt = open(path, encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
        if "__main__" not in _txt:
            continue
        lines = _txt.splitlines()
        guard_at = None
        for i, line in enumerate(lines, 1):
            if GUARD.match(line):
                guard_at = i
                break
        if not guard_at:
            continue
        for i in range(guard_at, len(lines)):
            m = DEF.match(lines[i])
            if not m:
                continue
            name = m.group(2)
            # 진짜 병은 '가드 뒤에 정의'가 아니라 **정의보다 먼저 쓰이는** 경우다.
            # (가드 뒤에 정의해도, 그 정의가 호출보다 위에 있으면 실행에 문제가 없다.)
            used_before = False
            _pat = _RE_CACHE.get(name)
            if _pat is None:
                _pat = re.compile(r'(?<![\w.])' + re.escape(name) + r'\s*\(')
                _RE_CACHE[name] = _pat
            for j in range(0, i):
                line = lines[j]
                if DEF.match(line):
                    continue
                if _pat.search(line):
                    used_before = True
                    break
            if used_before:
                found.append("%s:%d %s" % (os.path.basename(path), i + 1, name))

print(json.dumps({"ok": True, "가드뒤정의": len(found), "목록": found[:20]},
                 ensure_ascii=False))
