import subprocess, sys, py_compile
P = "/home/fred9303/.hermes/scripts/investment/easy_investment_suite.py"
py_compile.compile(P, doraise=True)
src = open(P, encoding="utf-8").read()
assert "def pre_buy_crosscheck" in src
r = subprocess.run([sys.executable, P, "crosscheck", "비트코인"], capture_output=True, text=True, timeout=90)
assert r.returncode == 0, r.stderr[-300:]
o = r.stdout
for k in ("매수 전 1분 교차체크", "관련 리포트", "반대 의견", "교과서 1장 요약", "37채널 지식 브리핑", "매수 전 체크리스트"):
    assert k in o, "missing " + k
print("VERDICT OK", len(o))
