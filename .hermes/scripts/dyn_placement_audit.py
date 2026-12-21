#!/usr/bin/env python3
"""동적 배치 점검 (0토큰, 읽기 전용) - 261219-DYN
휴먼/휴식 담당 보유, 빈 담당, 기록 끊긴 진행중, 배정 가능 대기를 센다. 이동·삭제 없음."""
import os, glob, json, time
Q="/home/fred9303/.hermes/local_queue/백로그_큐"
WS=os.path.expanduser("~/.hermes/worker_status")
def main():
    human=[]; human_age={}
    for f in glob.glob(WS+"/*.json"):
        try: d=json.load(open(f,encoding="utf-8"))
        except Exception: continue
        st=str(d.get("status","")).lower()
        if st in ("human","resting"):
            name=os.path.splitext(os.path.basename(f))[0]; human.append(name); human_age[name]=int((time.time()-os.path.getmtime(f))//60)
    holders={}
    stale=[]
    now=time.time()
    for sub in sorted(os.listdir(Q+"/진행중")):
        fs=glob.glob(os.path.join(Q,"진행중",sub,"*.md"))
        if fs:
            holders[sub]=[os.path.basename(x) for x in fs]
            for x in fs:
                age=int((now-os.path.getmtime(x))//60)
                if age>=30: stale.append({"who":sub,"file":os.path.basename(x),"age_min":age})
    human_holders={k:v for k,v in holders.items() if k in human}
    known=set(holders)|set(human)
    empty=sorted(a for a in known if a not in holders and a not in human)
    wait=glob.glob(Q+"/대기/*.md")
    ready_any=0
    for f in wait:
        t=open(f,encoding="utf-8",errors="ignore").read(2000)
        if "ready: true" in t or 'ready: "true"' in t: ready_any+=1
    out={"human":sorted(human),"human_status_age_min":human_age,"holders":holders,"human_holder_count":sum(len(v) for v in human_holders.values()),
         "human_holders":human_holders,"empty_known":empty,"stale_30m":stale,
         "wait_total":len(wait),"wait_ready":ready_any}
    print(json.dumps(out,ensure_ascii=False,indent=1))
    return out
if __name__=="__main__": main()
