import sys, os
from pathlib import Path

ok = True
doc = Path("/home/fred9303/.hermes/local_queue/백로그_큐/대표묶음_AUTO-BUNDLE1_소화순서_2026-12-28.md")
t = doc.read_text(encoding="utf-8") if doc.exists() else ""
if "소화 순서" not in t or "대표 합침" not in t:
    ok = False; print("DOC_MISS")
sg = Path("/home/fred9303/.hermes/shared/lib/slim_gates.py").read_text(encoding="utf-8")
if "def rate_limit_allow" not in sg or "RATE_CAPS" not in sg:
    ok = False; print("SLIM_MISS")
qb = Path("/home/fred9303/.hermes/scripts/qb_modules/qb_add.py").read_text(encoding="utf-8")
if "AUTO_RATE_CAP" not in qb:
    ok = False; print("QB_MISS")

Q = Path("/home/fred9303/.hermes/local_queue/백로그_큐/대기")
n = len(list(Q.glob("auto_*.md")))
print("auto_wait", n)
if n > 110:
    ok = False; print("AUTO_WAIT_HIGH")

# 속도 상한 실동작: 분당 4번째는 막혀야 한다
sys.path.insert(0, "/home/fred9303/.hermes/shared/lib")
try:
    import slim_gates as sgmod
    sp = Path("/tmp/_verify_bundle1_rate.json")
    if sp.exists():
        sp.unlink()
    res = [sgmod.rate_limit_allow("auto", f"v{i}", now=1798400000.0 + i, state_path=sp)[1] for i in range(4)]
    print("rate", res)
    if res[:3] != ["OK", "OK", "OK"] or res[3] != "RATE_MIN":
        ok = False; print("RATE_FAIL")
except Exception as e:
    ok = False; print("RATE_ERR", type(e).__name__, e)

print("OK" if ok else "FAIL")
sys.exit(0 if ok else 1)
