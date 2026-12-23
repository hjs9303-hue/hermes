#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""수집 원본 조립: 이미 만든 0토큰 리서치 산출물(TG3 타임라인 카드·채널 적중률 요약)을
OPCT 체인이 읽는 {title,text,url,ts} 목록으로 변환한다. 읽기 전용."""
import json, os, datetime
from pathlib import Path
D = Path("/mnt/nas_10tb/hermes/02_투자_자산/투자자료/03_실전_지식팩")
OUT = Path.home()/".hermes/data/opct_src"
OUT.mkdir(parents=True, exist_ok=True)
rows = []
try:
    cards = json.load(open(D/"TG3_종목별_타임라인_카드.json", encoding="utf-8"))["cards"]
    for c in cards:
        if not c.get("mentions"):
            continue
        top = ", ".join("%s(%d)" % (x["channel"], x["n"]) for x in c.get("top_channels", [])[:3])
        txt = ("%s 종목은 Top10 채널에서 %d건 언급됐고 상승 %d·하락 %d 입니다. "
               "언급 후 30일 방향반영 평균 수익률은 %s%%, 승률 %s%% (표본 %d). "
               "많이 말한 채널은 %s 입니다. 최근 종가 %s %s."
               % (c["symbol"], c["mentions"], c["bull"], c["bear"],
                  c.get("signal_ret30_avg"), c.get("signal_win30"), c.get("signal_ret30_n"),
                  top, (c.get("price_last") or {}).get("date"), (c.get("price_last") or {}).get("close")))
        rows.append({"title": "%s 텔레그램 언급 타임라인" % c["symbol"], "text": txt,
                     "url": "", "ts": datetime.datetime.now().strftime("%Y-%m-%d")})
except Exception as e:
    print("TG3 read fail", e)
try:
    md = (D/"채널_적중률_요약.md").read_text(encoding="utf-8")
    lines = [l for l in md.splitlines() if l.startswith("| ") and "%" in l][:12]
    rows.append({"title": "텔레그램 채널 적중률 성적표",
                 "text": "핵심 채널 Top10 사후 적중률입니다. " + " / ".join(
                     " ".join(x.strip() for x in l.strip("|").split("|")[:1] + l.strip("|").split("|")[4:6])
                     for l in lines),
                 "url": "", "ts": datetime.datetime.now().strftime("%Y-%m-%d")})
except Exception as e:
    print("summary read fail", e)
p = OUT/"opct_source.json"
p.write_text(json.dumps({"generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
                         "items": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
print("wrote", p, len(rows), "items")
