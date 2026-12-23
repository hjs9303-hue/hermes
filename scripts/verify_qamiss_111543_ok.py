import sys, re
P = "/home/fred9303/.hermes/scripts/app_deep_qa.py"
s = open(P, encoding="utf-8").read()
ok = ("qa-miss-20261223111543" in s) and ("qa-miss-20261223111543-ABS" in s)
i = s.find("def _shift_tab_sweep(")
j = s.find("\ndef ", i + 10)
seg = s[i:j]
ok = ok and ("scroll_locked" in seg) and ("세로 스크롤 먹통" in seg)
print("VERDICT OK" if ok else "VERDICT FAIL")
sys.exit(0 if ok else 1)
