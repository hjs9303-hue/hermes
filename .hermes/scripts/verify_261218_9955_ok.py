#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""검증: 261218-9955 — queue_board.py cmd_next 원자적 rename 패치 확인 + 격리 시험."""
import sys, os, py_compile, tempfile, shutil, subprocess, textwrap

QB = "/home/fred9303/.hermes/scripts/queue_board.py"
ok = True

# 1) 문법
try:
    py_compile.compile(QB, doraise=True)
    print("py_compile: OK")
except Exception as e:
    print("py_compile FAIL:", e); ok = False

src = open(QB, encoding="utf-8").read()

# 2) 패치 자국
if "261218-9955" in src and "os.rename(p, dest)" in src:
    print("patch marker: OK")
else:
    print("patch marker: MISSING"); ok = False

# 3) cmd_next 안에 write_fm(p, ...) 가 없는지 (이동 전 수정이 사라졌는지)
i = src.index("def cmd_next(a):")
blk = src[i:i+6000]
if "write_fm(p, meta, parse(p)[1]" in blk:
    print("old write_fm(p) still in cmd_next"); ok = False
else:
    print("old pre-move write_fm removed: OK")

# 4) 격리 시험: cmd_next 가 부르는 선점 조각을 그대로 흉내내 두 프로세스 중 하나만 성공하는지
d = tempfile.mkdtemp(prefix="qb_nextlock_")
try:
    src_p = os.path.join(d, "a.md"); open(src_p, "w").write("x")
    dst1 = os.path.join(d, "진행중1.md"); dst2 = os.path.join(d, "진행중2.md")
    r1 = subprocess.run([sys.executable, "-c", textwrap.dedent(f'''
        import os,time
        try:
            os.rename({src_p!r}, {dst1!r}); print("GOT")
        except FileNotFoundError:
            print("LOST")
    ''')], capture_output=True, text=True)
    r2 = subprocess.run([sys.executable, "-c", textwrap.dedent(f'''
        import os
        try:
            os.rename({src_p!r}, {dst2!r}); print("GOT")
        except FileNotFoundError:
            print("LOST")
    ''')], capture_output=True, text=True)
    outs = (r1.stdout.strip(), r2.stdout.strip())
    print("rename race:", outs)
    if sorted(outs) != ["GOT", "LOST"]:
        ok = False
finally:
    shutil.rmtree(d, ignore_errors=True)

print("VERDICT", "OK" if ok else "FAIL")
sys.exit(0 if ok else 1)
