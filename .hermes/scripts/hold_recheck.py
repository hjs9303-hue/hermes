import os,re,json,datetime,shutil,sys
if sys.argv[1:]:
    if sys.argv[1:] in (["-h"],["--help"]):
        print("사용법: hold_recheck.py (인자 없음)")
        raise SystemExit(0)
    print("사용법: hold_recheck.py (인자 없음)",file=sys.stderr)
    raise SystemExit(2)
ROOT="/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐"
HOLD=os.path.join(ROOT,"보류"); WAIT=os.path.join(ROOT,"대기")
ST="/home/fred9303/.hermes/state/hold_recheck.json"
today=datetime.date.today().isoformat()
st={}
if os.path.exists(ST):
    try: st=json.load(open(ST))
    except Exception: st={}
if st.get("last_date")==today:
    print("이미 오늘 실행함", st.get("moved",0),"건"); raise SystemExit
moved=[]; kept=0
files=[f for f in os.listdir(HOLD) if f.endswith(".md")][:400]
for f in files:
    p=os.path.join(HOLD,f)
    try: t=open(p,encoding="utf-8",errors="ignore").read()
    except Exception: continue
    head=t.split("\n---\n",1)[0]
    m=re.search(r'^return_count:\s*"?(\d+)"?',head,re.M)
    rc=int(m.group(1)) if m else 0
    reason=re.search(r'^hold_reason:\s*"?(.*?)"?\s*$',head,re.M)
    reason=reason.group(1) if reason else ""
    if "자동 격리" not in reason:
        kept+=1; continue
    if rc>1:
        kept+=1; continue
    if len(moved)>=20: break
    new=re.sub(r'^status:.*$','status: "대기"',t,count=1,flags=re.M)
    new=re.sub(r'^hold_reason:.*$','hold_reason: ""',new,count=1,flags=re.M)
    new=re.sub(r'^blocked_reason:.*$','blocked_reason: ""',new,count=1,flags=re.M)
    new=re.sub(r'^lease_until:.*$','lease_until: ""',new,count=1,flags=re.M)
    new=re.sub(r'^claimed_by:.*$','claimed_by: ""',new,count=1,flags=re.M)
    new=re.sub(r'^owner:.*$','owner: "any"',new,count=1,flags=re.M)
    new=re.sub(r'^return_count:.*$','return_count: "0"',new,count=1,flags=re.M)  # 261218-30 #37673-2: 복귀 시 반납 자물쇠 비움
    open(p,"w",encoding="utf-8").write(new)
    tgt=os.path.join(WAIT,f)
    if os.path.exists(tgt): continue
    shutil.move(p,tgt); moved.append(f)
st={"last_date":today,"moved":len(moved),"kept":kept,"at":datetime.datetime.now().isoformat(timespec="seconds")}
os.makedirs(os.path.dirname(ST),exist_ok=True)
json.dump(st,open(ST,"w"),ensure_ascii=False)
print("보류→대기",len(moved),"건, 남긴 것",kept,"건")
