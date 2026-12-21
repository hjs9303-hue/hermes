#!/usr/bin/env python3
"""완료 티켓 표본 검수 — 쌓이기만 하는 완료를 되돌아본다.

실측(2026-12-14): 완료 554건 중 표본 40건에서 29건이 진행 기록이 아예 없었다.
일곱 줄(원인·과정·결과·확인 방법·다시 쓸 것·실패 모양·증거 자리)을 다 채운 건 2건뿐.

하는 일
  · 최근 완료 N건을 뽑아 일곱 줄 충족률을 센다.
  · 기록이 빠진 티켓에서 **자주 빠지는 칸**과 **누가 냈는지(agent/source)** 를 모아
    규칙을 고칠 근거를 만든다.
  · 결과를 `~/.hermes/hq/done_audit.json` 에 남기고, 나빠지면 알린다.

    python3 done_audit.py            # 최근 60건
    python3 done_audit.py --n 200
"""
import argparse
import glob
import json
import os
import random
import re
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone

QUEUE = "/home/fred9303/.hermes/local_queue/백로그_큐"
OUT = os.path.expanduser("~/.hermes/hq/done_audit.json")
KST = timezone(timedelta(hours=9))
SEVEN = ("원인", "과정", "결과", "확인 방법", "다시 쓸 것", "실패 모양", "증거 자리")
FIVE = ("결과", "확인 방법", "다시 쓸 것", "실패 모양", "증거 자리")


def frontmatter(path):
    t = open(path, encoding="utf-8", errors="replace").read()
    d = {}
    if t.startswith("---"):
        end = t.find("\n---", 3)
        for line in t[3:end].splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                d[k.strip()] = v.strip().strip('"')
    return d, t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=60)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    fs = sorted(glob.glob(QUEUE + "/완료/*.md"), key=os.path.getmtime, reverse=True)[: a.n]
    if not fs:
        print(json.dumps({"ok": True, "total": 0}, ensure_ascii=False))
        return 0

    missing_field = Counter()
    no_record = 0
    by_owner = Counter()
    bad_owner = Counter()
    five_ok = seven_ok = 0
    bad_ids = []

    for p in fs:
        d, t = frontmatter(p)
        owner = d.get("claimed_by") or d.get("owner") or "?"
        by_owner[owner] += 1
        i = t.rfind("## 진행 기록")
        seg = t[i:] if i >= 0 else ""
        if not seg.strip() or not any(re.search(l + r"\s*[:：]", seg) for l in SEVEN):
            no_record += 1
            bad_owner[owner] += 1
            bad_ids.append(d.get("id", os.path.basename(p)[:20]))
            for l in SEVEN:
                if not re.search(l + r"\s*[:：]", seg):
                    missing_field[l] += 1
            continue
        if all(re.search(l + r"\s*[:：]", seg) for l in FIVE):
            five_ok += 1
        if all(re.search(l + r"\s*[:：]", seg) for l in SEVEN):
            seven_ok += 1
        for l in SEVEN:
            if not re.search(l + r"\s*[:：]", seg):
                missing_field[l] += 1

    report = {
        "at": datetime.now(KST).strftime("%Y-%m-%d %H:%M"),
        "checked": len(fs),
        "no_record": no_record,
        "no_record_pct": round(no_record * 100.0 / len(fs), 1),
        "five_ok": five_ok,
        "seven_ok": seven_ok,
        "missing_by_field": dict(missing_field.most_common()),
        "worst_owners": [{"who": k, "bad": v, "total": by_owner[k]}
                         for k, v in bad_owner.most_common(5)],
        "bad_sample": bad_ids[:8],
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump(report, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print("검수 %d건 · 기록 없음 %d건(%.0f%%) · 다섯 줄 %d · 일곱 줄 %d"
              % (len(fs), no_record, report["no_record_pct"], five_ok, seven_ok))
        print("자주 빠지는 칸:", ", ".join("%s %d" % (k, v) for k, v in missing_field.most_common(4)))
        if bad_owner:
            print("기록 없이 낸 사람:", ", ".join("%s %d건" % (k, v) for k, v in bad_owner.most_common(3)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
