#!/usr/bin/env python3
# 무토큰 보류 풀기 (2026-12-21 큐 폐루프 수리)
# 옛 동작: 대기<45면 45까지 최대30건 복귀, decision_owner를 지우고 ready=true 강제,
# resume_after/blocked_reason 무시 -> 상한가드(대기>45 보류 이동)와 핑퐁(6h 197/45).
# 새 동작: 대기<=40일 때만 42까지 최대5건, 결정·차단·쿨다운(resume_after 미래)·
# 의도적 hold_reason 건은 자동 복귀 금지(총괄 결정 대상).
import os,re,glob,shutil,datetime,argparse
argparse.ArgumentParser(description="대기 40건 이하일 때 차단 없는 보류를 42건까지 최대5건 푸는 무토큰 스크립트 (무인자 실행)").parse_args()
Q="/home/fred9303/.hermes/local_queue/백로그_큐"
src,dst=Q+"/보류",Q+"/대기"
log=os.path.expanduser("~/.hermes/hold_release_30.log")
def note(m):
 with open(log,"a",encoding="utf-8") as f: f.write(datetime.datetime.now().isoformat()+" "+m+"\n")
waiting=len(glob.glob(dst+"/*.md"))
if waiting>40:
 note(f"skip waiting={waiting} (히스테리시스: 40 이하에서만 복귀)"); print(0); raise SystemExit
bad=["비밀번호","삭제","구매","결제","키 발급","키발급","지우님 결정"]
now=datetime.datetime.now()
def field(head,k):
 m=re.search(rf'^{k}:\s*"?([^"\n]*)"?\s*$',head,re.M); return m.group(1).strip() if m else ""
def resume_future(v):
 if not v: return False
 try:
  dt=datetime.datetime.fromisoformat(v)
  return dt>now
 except Exception:
  return v>now.date().isoformat()
items=[]
for f in glob.glob(src+"/*.md"):
 s=open(f,encoding="utf-8",errors="ignore").read(); head=s[:3000]
 if any(x in head for x in bad): continue
 if field(head,"decision_owner"): continue          # 결정 건 자동 복귀 금지(지우지 않음)
 if field(head,"blocked_reason"): continue
 if resume_future(field(head,"resume_after")): continue  # 쿨다운/예약 존중
 hr=field(head,"hold_reason")
 if hr and "대기상한" not in hr: continue             # 의도적 보류 존중
 if field(head,"wait_human").lower() in ("true","1","yes"): continue
 _bn=os.path.basename(f)
 if _bn.startswith(("AA066_","261217-PJ03","auto_261218-54","261217-DWS04","auto_261219-920")): continue
 if _bn.startswith("auto_chain_"):
  _cw=len(glob.glob(dst+"/auto_chain_*.md"))+sum(1 for _,_,_f in items if os.path.basename(_f).startswith("auto_chain_"))
  if _cw>=5: continue
 m=re.search(r"^priority:\s*(\d+)",head,re.M); pr=int(m.group(1)) if m else 9
 items.append((pr,os.path.getmtime(f),f))
items.sort(); moved=0
for pr,mt,f in items[:max(0,min(5,42-waiting))]:
 s=open(f,encoding="utf-8",errors="ignore").read()
 s=re.sub(r"^status:.*$",'status: "대기"',s,count=1,flags=re.M)
 if re.search(r"^ready:",s,re.M): s=re.sub(r"^ready:.*$",'ready: "true"',s,count=1,flags=re.M)
 s=re.sub(r"^hold_reason:.*$",'hold_reason: ""',s,count=1,flags=re.M)
 s=re.sub(r"^cap_held_at:.*$",'cap_held_at: ""',s,count=1,flags=re.M)
 s=re.sub(r"^claimed_by:.*$",'claimed_by: ""',s,count=1,flags=re.M)
 s=re.sub(r"^claimed_at:.*$",'claimed_at: ""',s,count=1,flags=re.M)
 s=re.sub(r"^lease_until:.*$",'lease_until: ""',s,count=1,flags=re.M)
 open(f,"w",encoding="utf-8").write(s)
 __import__('queue_transition').move_and_mirror(f,os.path.join(dst,os.path.basename(f))); moved+=1
note(f"moved={moved} waiting={len(glob.glob(dst+'/*.md'))} hold={len(glob.glob(src+'/*.md'))} eligible={len(items)}")
print(moved)
