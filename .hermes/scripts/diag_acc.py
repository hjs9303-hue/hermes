#!/usr/bin/env python3
# diag_acc.py
import json, sys
from collections import Counter
from pathlib import Path
sys.path.insert(0, "/home/fred9303/.hermes/scripts/investment")
import tg_accuracy_db as T

d = json.loads(Path("/home/fred9303/.hermes/data/investment/tg_accuracy_db.json").read_text(encoding="utf-8"))
c = Counter()
src = Counter()
for r in d["records"]:
    for w in ("7", "30"):
        cell = r["windows"][w]
        c[(r["ticker"], cell["status"])] += 1
        if cell.get("source"):
            src[cell["source"]] += 1
print("STATUS BY TICKER")
for k, v in c.most_common(20):
    print(" ", k, v)
print("SOURCES", dict(src))

print("=== yfinance 직접 시험 ===")
for sym in ["QQQ", "ARKQ", "SOXX", "UUP", "^IRX", "BTC-USD"]:
    cl, s = T.closes_for(sym)
    print(f"  {sym}: n={len(cl)} src={s}")
