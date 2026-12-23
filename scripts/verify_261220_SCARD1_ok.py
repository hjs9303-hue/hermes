#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261220-SCARD1 검증 껍데기: 카드 풀이 부품이 4개 모듈에 있고 라이브에 인라인됐는지."""
import pathlib, subprocess, sys

D = pathlib.Path("/home/fred9303/.hermes/services/runtime/dashboard")
JS = D / "static/study_modules/js"
ok = True
def chk(name, cond):
    global ok
    print(("PASS " if cond else "FAIL ") + name)
    ok = ok and cond

run = (JS / "study_run.js").read_text(encoding="utf-8")
diag = (JS / "study_diagrams.js").read_text(encoding="utf-8")
traps = (JS / "study_traps2027.js").read_text(encoding="utf-8")
qb = (JS / "study_qbank.js").read_text(encoding="utf-8")
live = (D / "study.html").read_text(encoding="utf-8")

chk("study_run.js studyCardPlay 정의", "function studyCardPlay(items, opts)" in run)
chk("study_run.js 이전 버튼", "runPrevBtn" in run)
chk("study_diagrams.js 카드로 풀기 버튼 2곳", diag.count("sd-cardplay") >= 4)
chk("study_traps2027.js 함정 50선 카드 버튼", "traps2027CardPlay" in traps)
chk("study_qbank.js 카드로 풀기 버튼", "qbRunCard" in qb and "studyCardPlay(_lastItems" in qb)
chk("study.html 에 인라인됨", live.count("studyCardPlay") >= 3)
for f in (JS / "study_run.js", JS / "study_diagrams.js", JS / "study_traps2027.js", JS / "study_qbank.js"):
    r = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True, timeout=60)
    chk("node --check " + f.name, r.returncode == 0)
b = subprocess.run([sys.executable, str(D / "study_src/build.py"), "--check"], capture_output=True, text=True, timeout=60)
chk("build.py --check match=True", "match=True" in b.stdout)
print("VERDICT", "OK" if ok else "FAIL")
sys.exit(0 if ok else 1)
