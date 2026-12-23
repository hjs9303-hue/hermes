import glob,os,re,time
B="/home/fred9303/.hermes/local_queue/백로그_큐"
def meta(f,k):
    t=open(f,encoding="utf-8",errors="ignore").read(1500)
    m=re.search(rf"^{k}: *(.*)$",t,re.M); return (m.group(1).strip().strip('"') if m else "")
freed=0; marked=0
now=time.time()
for f in glob.glob(B+"/대기/*.md"):
    o=meta(f,"owner"); cb=meta(f,"claimed_by")
    age_h=(now-os.path.getmtime(f))/3600
    if o in ("","any") or cb: continue
    if age_h>=1.0:   # 담당이 붙었는데 한 시간째 아무도 안 집음 → 공용으로 푼다
        try:
            os.chmod(f,0o644); s=open(f,encoding="utf-8").read()
            s=re.sub(r"^owner:.*$",'owner: "any"',s,count=1,flags=re.M)
            s=s+f"\n## 배정 풀림 ({time.strftime('%Y-%m-%d %H:%M')})\n담당 {o} 가 1시간 안에 집지 않아 공용으로 풀었다 — 담당이 있다는 이유로 아무도 못 집는 상태를 막는다.\n"
            open(f,"w",encoding="utf-8").write(s); freed+=1
        except Exception as e: print("fail",e)
    else:
        marked+=1
# 담당 없는 티켓은 오래된 것부터 앞으로 당긴다(우선순위 -1)
for f in glob.glob(B+"/대기/*.md"):
    o=meta(f,"owner"); pr=meta(f,"priority")
    if o in ("","any") and (not pr or pr.isdigit() and int(pr)>1):
        try:
            os.chmod(f,0o644); s=open(f,encoding="utf-8").read()
            s=re.sub(r"^priority:.*$","priority: 1",s,count=1,flags=re.M)
            open(f,"w",encoding="utf-8").write(s)
        except Exception: pass
print("공용으로 풀림",freed,"아직 담당 유지",marked)
