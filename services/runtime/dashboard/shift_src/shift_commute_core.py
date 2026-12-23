"""261221-SHIFT-P1 출퇴근 단일 계산 엔진 (SSOT rules json 공유). SHIFT_SSOT_ENGINE=0 이면 비활성."""
import json,os,pathlib,heapq
RULES=json.loads((pathlib.Path(__file__).with_name("shift_commute_rules.v1.json")).read_text(encoding="utf-8"))
def enabled(): return os.environ.get("SHIFT_SSOT_ENGINE","1")!="0"
def metro_route(frm,to,transfer_min=None):
    if not enabled() or not frm or not to or frm==to: return None
    tm=RULES["transfer_min"] if transfer_min is None else transfer_min
    dist={};prev={};pq=[]
    for ln,v in RULES["metro_lines"].items():
        if frm in v["st"]: dist[(frm,ln)]=0;heapq.heappush(pq,(0,frm,ln))
    while pq:
        d,st,ln=heapq.heappop(pq)
        if d>dist.get((st,ln),1e18): continue
        arr=RULES["metro_lines"][ln]["st"];i=arr.index(st);step=RULES["metro_lines"][ln]["min"]
        for j in (i-1,i+1):
            if 0<=j<len(arr):
                nk=(arr[j],ln);nd=d+step
                if nd<dist.get(nk,1e18): dist[nk]=nd;prev[nk]=(st,ln);heapq.heappush(pq,(nd,arr[j],ln))
        for ln2,v2 in RULES["metro_lines"].items():
            if ln2!=ln and st in v2["st"]:
                nk=(st,ln2);nd=d+tm
                if nd<dist.get(nk,1e18): dist[nk]=nd;prev[nk]=(st,ln);heapq.heappush(pq,(nd,st,ln2))
    cand=[(d,k) for k,d in dist.items() if k[0]==to]
    if not cand: return None
    d,best=min(cand)
    return {"mins":round(d),"from":frm,"to":to}
if __name__=="__main__":
    for a,b in [("부전","광안"),("부전","호포"),("서면","광안"),("광안","광안"),("없는역","광안")]:
        print(a,b,metro_route(a,b))
