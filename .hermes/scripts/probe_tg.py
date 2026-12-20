#!/usr/bin/env python3
# probe_tg.py — 채널 export 실물 파악 (읽기 전용)
import sys, json, os
from pathlib import Path

sys.path.insert(0, "/home/fred9303/.hermes")
sys.path.insert(0, "/home/fred9303/.hermes/scripts/investment")

R = Path("/mnt/nas_10tb/hermes/02_투자_자산/투자자료/텔레그램 채널 자료")
CAND = {
    "자산제곱": R / "자산제곱 텔레그램",
    "지텐": Path("/mnt/nas_10tb/hermes/02_투자_자산/투자자료/지텐 퇴근후스쿨"),
    "차분남": R / "차분남(차트분석하는남자)",
    "차분남_개인매매": R / "차분남 개인매매",
    "코봉": R / "코봉",
    "코사": R / "코인은 사기다 [코사]",
}

out = {}
for name, d in CAND.items():
    info = {"dir": str(d), "exists": d.exists()}
    if d.exists():
        files = sorted([p.name for p in d.glob("messages*.html")])
        info["html_files"] = files
        info["n_html"] = len(files)
    out[name] = info
print(json.dumps(out, ensure_ascii=False, indent=1))

# 파서 시험
try:
    from chatexport_common_parser import parse_chatexport, extract_tickers
except Exception as e:
    print("IMPORT_FAIL", e)
    raise SystemExit(0)

for name in ("자산제곱", "차분남", "차분남_개인매매"):
    d = CAND[name]
    f = d / "messages.html"
    if not f.exists():
        print(name, "no messages.html")
        continue
    try:
        msgs = parse_chatexport(f)
    except Exception as e:
        print(name, "PARSE_FAIL", e)
        continue
    with_tick = 0
    tick_counter = {}
    sample_ts = []
    for m in msgs:
        t = extract_tickers(m.get("text", ""))
        if t:
            with_tick += 1
            for x in t:
                tick_counter[x] = tick_counter.get(x, 0) + 1
        if m.get("timestamp") and len(sample_ts) < 3:
            sample_ts.append(m["timestamp"])
    top = sorted(tick_counter.items(), key=lambda kv: -kv[1])[:12]
    print(json.dumps({"channel": name, "messages": len(msgs), "with_ticker": with_tick,
                      "top_tickers": top, "sample_ts": sample_ts}, ensure_ascii=False))
