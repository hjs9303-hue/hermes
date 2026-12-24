#!/usr/bin/env python3
"""261224 EVIDENCE_CHECK_V1 라우트 토큰 오인 수정 검증 (합성 3건+).

qb_close._check_cited_evidence_paths 의 '/' 한 단어 라우트 토큰(/invest 등)이
파일 경로로 오인되지 않고, 진짜 없는 파일은 그대로 반려되는지 확인.
"""
import importlib.util, importlib.machinery, os, sys, tempfile

QB = "/home/fred9303/.hermes/scripts/qb_modules/qb_close.py"
loader = importlib.machinery.SourceFileLoader("qb_close_kr4", QB)
spec = importlib.util.spec_from_loader("qb_close_kr4", loader)
m = importlib.util.module_from_spec(spec); loader.exec_module(m)

qb = object()
td = tempfile.mkdtemp()
real = os.path.join(td, "real_evidence.py")
open(real, "w").write("x = 1\n")

cases = [
    # (문장, 기대 ok)
    (f"- 증거 자리: {real} /invest /study-app\n", True),
    ("- 증거 자리: /invest\n", True),
    ("- 증거 자리: /nope/missing_xyz_261224.py\n", False),
    ("- 증거 자리: /index.html\n", False),
    ("- 증거 자리: /a/b\n", False),
]
fails = []
for i, (txt, want) in enumerate(cases, 1):
    ok, bad = m._check_cited_evidence_paths(qb, {}, txt)
    if ok != want:
        fails.append(f"case{i}: want={want} got={ok} bad={bad}")

assert m._is_route_token("/invest") and m._is_route_token("/invest/")
assert not m._is_route_token("/index.html") and not m._is_route_token("/a/b")
assert not m._is_route_token("~/.hermes/x.py")

if fails:
    print("VERIFY_FAIL", fails); sys.exit(1)
print("VERIFY_OK evidence_route 5 cases + _is_route_token 6 checks")
