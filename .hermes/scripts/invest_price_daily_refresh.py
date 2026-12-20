#!/usr/bin/env python3
"""투자 일간 가격 새로고침. 무인자 실행만 수집·저장한다 (261219-1256).
실패 방어: 성공 0건이면 옛 파일을 건드리지 않고 종료 1.
일부 실패면 실패 종목의 옛 가격을 보존해 병합하고 종료 1로 알린다."""
import argparse, json, urllib.parse, urllib.request, pathlib, datetime, sys
SYMS=["TQQQ","NVDA","TSLA","GOOGL","BTC-USD","005380.KS","005930.KS","^KS11","^KQ11"]

def fetch(s):
    u=f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(s)}?range=5d&interval=1d"
    req=urllib.request.Request(u,headers={"User-Agent":"Mozilla/5.0"})
    d=json.load(urllib.request.urlopen(req,timeout=15))
    r=d["chart"]["result"][0]
    pairs=[(t,c) for t,c in zip(r.get("timestamp") or [], r["indicators"]["quote"][0]["close"]) if c]
    if not pairs: raise ValueError("빈 종가")
    ts,close=pairs[-1]
    # 종가의 실제 거래일을 찍는다. 오늘 날짜로 찍으면 주말·휴장일 옛 종가가 신선한 가격으로 보인다.
    return {"price":close,"date":datetime.datetime.fromtimestamp(ts,datetime.timezone.utc).date().isoformat()}

def main(fetch_fn=fetch, path=None):
    ap = argparse.ArgumentParser(description="투자 일간 가격 새로고침 (무인자 실행 시 수집해 ~/invest/price_daily.json 저장)")
    ap.parse_args()
    p=path or pathlib.Path.home()/"invest/price_daily.json"
    old={}
    if p.exists():
        try:
            data=json.loads(p.read_text(encoding="utf-8"))
            if not isinstance(data,dict) or not isinstance(data.get("prices"),dict):
                raise ValueError("옛 가격 파일 모양 깨짐")
            old=data["prices"]
        except Exception as e:
            print(json.dumps({"ok":False,"error":"옛 가격 파일 깨짐, 원본 보존","detail":str(e)[:80]},ensure_ascii=False),file=sys.stderr)
            return 1
    out={}; errors={}
    for s in SYMS:
        try: out[s]=fetch_fn(s)
        except Exception as e:
            errors[s]=str(e)[:80]
            if isinstance(old.get(s),dict) and "price" in old[s]: out[s]=old[s]
    if len(errors)==len(SYMS):
        print(json.dumps({"ok":False,"error":"전부 실패, 옛 파일 보존","errors":errors},ensure_ascii=False),file=sys.stderr)
        return 1
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps({"updated":datetime.datetime.now().isoformat(),"prices":out,"errors":errors},ensure_ascii=False,indent=1),encoding="utf-8")
    print(json.dumps({"ok":not errors,"prices":out,"errors":errors},ensure_ascii=False))
    return 1 if errors else 0

if __name__ == "__main__":
    raise SystemExit(main())
