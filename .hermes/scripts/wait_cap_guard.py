#!/usr/bin/env python3
# 대기 상한 가드 (2026-12-20 muse_3 총괄): 대기 45건 이상이면 어떤 경로로 들어왔든 초과분을 보류로 되돌린다.
# 결정 건은 결정장부에 1줄, 우산·반복유형(후속·도움말·영향도)부터 빼고, 그다음 최신 자동발행부터 뺀다.
import os,glob,re,shutil,datetime,argparse
argparse.ArgumentParser(description="대기 45건 상한 가드: 초과분을 보류로 되돌리는 무토큰 스크립트 (무인자 실행)").parse_args()
Q="/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐"; WAIT=Q+"/대기"; HOLD=Q+"/보류"; CAP=45
SHARE="/mnt/nas_10tb/hermes/04_에이전트_협업/공유"
log=os.path.expanduser("~/.hermes/wait_cap_guard.log")
def note(m):
 with open(log,"a",encoding="utf-8") as f: f.write(datetime.datetime.now().isoformat()+" "+m+"\n")
files=glob.glob(WAIT+"/*.md")
if len(files)<=CAP:
 note(f"ok waiting={len(files)}"); print(0,len(files)); raise SystemExit
def cls(f):
 bn=os.path.basename(f); head=open(f,encoding="utf-8",errors="ignore").read()[:2000]
 if re.search(r"decision_owner:\s*\S|wait_human:\s*(true|1|yes)",head) or "결정 대기" in head: return 0,"결정"
 if any(x in bn for x in ["총괄","우산","10선","7가지","5종","8종","프로젝트_총괄"]): return 1,"우산"
 if any(x in bn for x in ["후속","영향도","도움말","인자"]) or bn.startswith("auto_chain_"): return 2,"반복"
 if bn.startswith("auto_"): return 3,"자동발행"
 return 4,"일반"
ranked=sorted(files,key=lambda f:(cls(f)[0],-os.path.getmtime(f)))
excess=len(files)-CAP; moved=[]
ledger=None
for p in glob.glob(SHARE+"/*결정장부*"):
 if os.path.isfile(p): ledger=p; break
for f in ranked[:excess]:
 kind=cls(f)[1]; bn=os.path.basename(f)
 try:
  s=open(f,encoding="utf-8",errors="ignore").read()
  s=re.sub(r"^status:.*$",'status: "보류"',s,count=1,flags=re.M)
  # 2026-12-21 큐 폐루프: 상한 이동은 잠금+쿨다운을 같이 건다. 안 걸면 보류풀기가
  # 곧바로 되돌리고 상한가드가 다시 빼는 핑퐁(6h 197건 이동/45건 복귀)이 된다.
  def _set(s,k,v):
   if re.search(rf"^{k}:",s,re.M): return re.sub(rf"^{k}:.*$",f'{k}: "{v}"',s,count=1,flags=re.M)
   return re.sub(r"^---\n",f'---\n{k}: "{v}"\n',s,count=1) if s.startswith("---") else s
  _m=re.search(r'^cap_hold_count:\s*"?(\d+)',s,re.M); _cnt=(int(_m.group(1)) if _m else 0)+1
  _cool=datetime.datetime.now()+datetime.timedelta(hours=24 if _cnt>=3 else 2)
  _old_resume=re.search(r'^resume_after:\s*"?([^"\n]*)',s,re.M)
  s=_set(s,"ready","false"); s=_set(s,"hold_reason","대기상한_자동")
  s=_set(s,"cap_held_at",datetime.datetime.now().isoformat(timespec="seconds"))
  s=_set(s,"cap_hold_count",str(_cnt))
  if not (_old_resume and _old_resume.group(1).strip() > _cool.date().isoformat()):
   s=_set(s,"resume_after",_cool.isoformat(timespec="seconds"))
  s+=f"\n> 대기 상한 가드({datetime.date.today()} muse_3): 대기 {CAP}건 상한 초과로 보류 이동({kind}). 대기가 줄면 자동 복귀 후보.\n"
  dest=os.path.join(HOLD,bn)
  if os.path.exists(dest): continue
  open(f,"w",encoding="utf-8").write(s); shutil.move(f,dest); moved.append((kind,bn))
  if kind=="결정" and ledger:
   with open(ledger,"a",encoding="utf-8") as lf: lf.write(f"- {datetime.date.today()} 대기상한 이동·결정 대기: {bn}\n")
 except Exception as e: note(f"err {bn} {e}")
note(f"moved={len(moved)} waiting={len(glob.glob(WAIT+'/*.md'))} kinds={[k for k,_ in moved]}")
print(len(moved),len(glob.glob(WAIT+"/*.md")),moved)
