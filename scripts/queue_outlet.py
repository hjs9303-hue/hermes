#!/usr/bin/env python3
import sys
USAGE = '사용법: python3 queue_outlet.py  (인자 없음: 큐 지표·상태 파일 기록 실행)'
if sys.argv[1:]:
    if sys.argv[1:] in (['-h'], ['--help']):
        print(USAGE); sys.exit(0)
    print(USAGE, file=sys.stderr); sys.exit(2)
"""보류 출구 + 제안함 자동 판정 후보 + 지표 기록. 삭제 없음, 후보 목록만 만든다."""
import glob, json, os, re, time
Q="/home/fred9303/.hermes/local_queue/백로그_큐"
OUT="/mnt/nas_10tb/hermes/04_에이전트_협업/공유"
# 261220-1294: 큐를 못 읽으면 빈 지표·상태피드로 기존 기록을 덮지 않는다
if not os.path.isdir(OUT) or any(not os.path.isdir(Q+"/"+_f) for _f in ("대기","진행중","보류","제안함","완료")):  # 261220-1358·1366 읽는 폴더와 지표 폴더 전부 검사
    print(json.dumps({"ok":False,"why":"백로그 큐 폴더 없음 — 기존 지표 유지"},ensure_ascii=False)); sys.exit(1)
def prio(p):
    try:
        m=re.search(r'^prio:\s*"?(\d+)"?',open(p,encoding="utf-8",errors="replace").read(1500),re.M)  # 261220-1452 다자리 prio
    except OSError:
        return 9
    return int(m.group(1)) if m else 9
now=time.time()
# 1) 보류 폐기 후보: 3순위 이하이면서 2일 넘게 승격 안 된 것 (결정·시험·선행 제외)
cand=[]
for p in glob.glob(Q+"/보류/**/*.md", recursive=True):
    if prio(p)<3: continue
    if now-os.path.getmtime(p)<2*86400: continue
    t=open(p,encoding="utf-8",errors="replace").read(2000)
    if re.search(r'^wait_human:\s*"?(?:true|yes|1|y)"?\s*$',t,re.M|re.I): continue  # 261220-1452 false는 결정대기 아님
    cand.append(os.path.basename(p))
# 2) 제안함 판정 후보: 제목이 완료/대기 티켓과 겹치면 이미 반영·중복 후보
done_titles={re.sub(r'^(auto_)?2612\d\d-[\w-]+_','',os.path.basename(p)) for p in glob.glob(Q+"/완료/**/*.md",recursive=True)}  # 261220-1452 하위폴더 완료 포함
wait_titles={re.sub(r'^(auto_)?2612\d\d-[\w-]+_','',os.path.basename(p)) for p in glob.glob(Q+"/대기/*.md")}
prop=[]
for p in glob.glob(Q+"/제안함/*.md"):
    name=os.path.basename(p)
    core=re.sub(r'^(auto_)?2612\d\d-[\w-]+_','',name)
    reason="이미 완료됨" if core in done_titles else ("대기 티켓과 중복" if core in wait_titles else None)
    if reason: prop.append({"file":name,"reason":reason})
# 3) 지표 기록
plan={}
try: plan=json.load(open(OUT+"/lane_plan.json",encoding="utf-8"))
except Exception: pass
if not isinstance(plan,dict): plan={}
metrics={"ts":time.strftime("%F %T"),"waiting":len(glob.glob(Q+"/대기/*.md")),
 "inprogress":len(glob.glob(Q+"/진행중/**/*.md",recursive=True)),
 "hold":len(glob.glob(Q+"/보류/**/*.md", recursive=True)),"proposal":len(glob.glob(Q+"/제안함/*.md")),
 "done":len(glob.glob(Q+"/완료/**/*.md",recursive=True)),"load":round(float(__import__("load_gate").check(persist=False).get("load1") or 0.0),2),
 "ack_rate":plan.get("ack_rate_prev"),"hold_discard_candidates":len(cand),
 "prework_waiting":len(glob.glob(Q+"/대기/*선작업*")),"prework_done":len(glob.glob(Q+"/완료/**/*선작업*",recursive=True)),
 "proposal_candidates":len(prop)}
# 261220-1358 지표 파일은 아래에서 지표 완성 뒤에 쓴다
# 모든 티켓 상태 배지 피드: 화면이 이 파일 하나만 읽으면 실시간 상태가 된다
BADGE={"대기":"대기","진행중":"진행중","보류":"보류","제안함":"제안","완료":"완료","취소":"취소"}
tickets=[]
for folder,badge in BADGE.items():
    for p in glob.glob(Q+f"/{folder}/**/*.md",recursive=True):
        name=os.path.basename(p)
        worker=os.path.basename(os.path.dirname(p)) if folder=="진행중" else None
        _pr=prio(p) if folder in ("대기","진행중") else 9
        tickets.append({"file":name,"badge":badge,"lane":_pr if _pr<=3 else None,
                        "worker":worker,"age_min":round((now-os.path.getmtime(p))/60)})
open(OUT+"/ticket_status.json","w",encoding="utf-8").write(json.dumps(
 {"ts":time.strftime("%F %T"),"count":len(tickets),"tickets":tickets},ensure_ascii=False))
metrics["status_feed_tickets"]=len(tickets)
_big=[]
for _p in glob.glob(os.path.expanduser("~/.hermes/scripts/*.py")):
    try:
        _s=os.path.getsize(_p)
    except OSError:
        continue
    if _s>50000:
        _big.append({"file":os.path.basename(_p),"bytes":_s})
metrics["big_files"]=sorted(_big,key=lambda x:-x["bytes"])[:10]
# 조사지도 활용 지표
try:
    import sqlite3
    _db=sqlite3.connect(os.path.expanduser("~/.hermes/data/research.db"), timeout=15)
    _cur=_db.cursor()
    _tables=[r[0] for r in _cur.execute("select name from sqlite_master where type='table'")]
    if "usage" in _tables:
        _rows=dict(_cur.execute("select outcome,count(*) from usage where ts>=datetime('now','-1 day') group by outcome").fetchall())
        _tot=sum(_rows.values()); _cited=_rows.get("cited",0)
        metrics["research_usage_1d"]=_rows
        metrics["research_cite_rate_1d"]=round(_cited/_tot,3) if _tot else None
    _db.close()
except Exception as e:
    metrics["research_usage_error"]=str(e)[:80]
open(OUT+"/queue_outlet.json","w",encoding="utf-8").write(json.dumps(
 {"metrics":metrics,"hold_discard_candidates":cand,"proposal_candidates":prop},ensure_ascii=False,indent=1))
with open(OUT+"/queue_metrics.jsonl","a",encoding="utf-8") as f:
    f.write(json.dumps(metrics,ensure_ascii=False)+"\n")
print(json.dumps(metrics,ensure_ascii=False))
