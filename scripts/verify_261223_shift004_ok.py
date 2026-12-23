#!/usr/bin/env python3
# 261223-SHIFT-004 검증: 03DIA 교정 + 전 DIA 유령대기 0 확인
import json, os, sys

D = os.path.expanduser("~/.hermes/services/runtime/dashboard/shift_dia.json")
d = json.load(open(D, encoding="utf-8"))

def tmin(t):
    p = str(t).split(":")
    return int(p[0]) * 60 + int(p[1]) + (int(p[2]) / 60 if len(p) > 2 else 0)

def norm(legs):
    out = []
    for l in legs:
        dep, arr = l["dep"], l["arr"]
        fr, to = l["fromStation"], l["toStation"]
        dur = (tmin(arr) - tmin(dep) + 1440) % 1440
        rdur = (tmin(dep) - tmin(arr) + 1440) % 1440
        if rdur < dur and rdur < 180:
            dep, arr = arr, dep
            fr, to = to, fr
        out.append(dict(train=l.get("train"), dep=dep, arr=arr, fr=fr, to=to, board=bool(l.get("board"))))
    return out

bad = []
for off in d:
    for day in d[off]:
        for n, e in d[off][day].items():
            legs = norm(e.get("legs", []))
            pieces = []
            cur = None
            for l in legs:
                if l["board"] or not cur:
                    cur = []
                    pieces.append(cur)
                cur.append(l)
            for i in range(len(pieces) - 1):
                last = pieces[i][-1]; nxt = pieces[i + 1][0]
                gap = tmin(nxt["dep"]) - tmin(last["arr"])
                if gap < 0:
                    gap += 1440
                if gap >= 720:
                    bad.append((off, day, n, round(gap / 60, 1)))

ok = True
if bad:
    print("FAIL 유령대기(>=12h):", bad)
    ok = False
else:
    print("OK 유령대기(>=12h) 0건")

# 03DIA 원본 대조: 중복 열차행 없음 + 2701→2001 구명 경유
for kind in ("weekday", "holiday"):
    legs = d["gwangan"][kind]["3"]["legs"]
    trs = [l.get("train") for l in legs]
    if "2701→2001" not in trs or trs.count("2001") or trs.count("2701"):
        print("FAIL 03DIA", kind, trs); ok = False
    else:
        print("OK 03DIA", kind, "2701→2001 구명 경유 행 있음")
# weekday summary 원본값
s = d["gwangan"]["weekday"]["3"]["summary"]
exp = {"영업": "97.4", "회송": "9.4", "계": "106.8", "운전": "04:02:55",
       "준비": "02:30:00", "대기": "03:00:00", "합계": "09:32:55"}
for k, v in exp.items():
    if str(s.get(k)) != v:
        print("FAIL weekday summary", k, s.get(k), "!=", v); ok = False
if ok:
    print("OK weekday 03DIA summary 원본값 일치")
print("VERDICT", "OK" if ok else "FAIL")
sys.exit(0 if ok else 1)
