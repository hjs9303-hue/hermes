#!/usr/bin/env python3
# 261221 muse_4: 선행 완료/취소/소멸 시 ready=false 자동 해제 (무토큰)
import pathlib, re, json, shutil, datetime
ROOT = pathlib.Path.home()/".hermes/local_queue/백로그_큐"
BAK = ROOT/"_티켓백업"/"dep_unlock"
def meta(p):
    try: t=p.read_text(encoding="utf-8",errors="ignore")[:4000]
    except: return {}
    m={}
    for line in t.splitlines():
        mm=re.match(r'^([a-z_]+):\s*"?([^"\n]*)"?\s*$',line)
        if mm: m[mm.group(1)]=mm.group(2).strip()
        if line.strip()=="---" and m: break
    return m
index={}
for folder in ["대기","진행중","완료","보류","취소","제안함"]:
    d=ROOT/folder
    if not d.exists(): continue
    for p in d.rglob("*.md"):
        if ".bak" in p.name: continue
        tid=meta(p).get("id")
        if tid: index.setdefault(tid,set()).add(folder)
today=datetime.date.today().isoformat()
unlocked=[]
for p in sorted((ROOT/"대기").glob("*.md")):
    if ".bak" in p.name: continue
    m=meta(p)
    if str(m.get("ready","")).lower()!="false": continue
    if str(m.get("wait_human","")).lower() in ("yes","true","1"): continue
    ra=m.get("resume_after","")[:10]
    if ra and ra>today: continue
    deps=[x for x in re.split(r'[,; ]+',m.get("depends_on","")) if x]
    # 본문 차단 사유 속 티켓 번호도 선행으로 취급
    mentioned=re.findall(r'26\d{4}-[A-Z0-9]+', m.get("blocked_reason",""))
    blockers=[d for d in deps+mentioned
              if index.get(d) and not (index[d] & {"완료","취소"})]
    if blockers: continue
    reason=m.get("blocked_reason","")
    # 선행/격리 사유가 아니고 형식 의존도 없으면 총괄 판단 영역이라 건드리지 않음
    if not deps and not mentioned and "자동 격리" not in reason: continue
    BAK.mkdir(parents=True,exist_ok=True)
    shutil.copy2(p, BAK/(p.name+".bak_"+today.replace("-","")))
    t=p.read_text(encoding="utf-8",errors="ignore")
    t=re.sub(r'(?m)^ready:\s*"?false"?\s*$','ready: "true"',t,count=1)
    t=re.sub(r'(?m)^blocked_reason:.*$','blocked_reason: ""',t,count=1)
    t+=f"\n- {today} dep_unlock: 선행 완료/소멸 확인해 ready 해제 (deps={deps} mentioned={mentioned})\n"
    p.write_text(t,encoding="utf-8")
    unlocked.append(m.get("id") or p.name)
print(json.dumps({"unlocked":unlocked,"count":len(unlocked)},ensure_ascii=False))
