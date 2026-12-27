#!/usr/bin/env python3
"""병목 가드: 헛수고 선작업 자동 정리 + 같은 앱 동시작업·주인없는 CPU·부하 보고.
감독관에 합치기 전 시험용. 삭제 없음, 선작업은 보류로 이동만 한다."""
import glob, os, re, subprocess, sys, time
if len(sys.argv)>1:
    _u="사용법: bottleneck_guard.py  (인자 없음: 병목 가드 실행 / -h|--help: 이 안내만)"
    if sys.argv[1:] in (["-h"],["--help"]):
        print(_u); raise SystemExit(0)
    print(_u, file=sys.stderr); raise SystemExit(2)
try:
    from dynamic_load_limit import get_load_limit as _dyn_load_limit
except Exception:
    _dyn_load_limit = lambda b=15.0: b

Q="/home/fred9303/.hermes/local_queue/백로그_큐"
def find_ticket(tid):
    for folder in ["대기","진행중","보류","완료","취소","보류_중복정리","제안함"]:
        for root,dirs,files in os.walk(os.path.join(Q,folder)):
            for f in files:
                if f.startswith(tid+"_") or f==tid+".md":
                    return folder, os.path.join(root,f)
    return None,None
moved=[]; warnings=[]
# 0) 과도한 차단 완화: 대기에 있는데 ready가 없거나 특정인에게 잠긴 티켓은 바로 잡을 수 있게 푼다
def _ready_false_legit(head):
    # 261225: ready:false라도 사유(not_ready_reason·depends_on·status:split 및 다른 차단 필드)가 있어야 의도 멈춤
    if re.search(r'^not_ready_reason:\s*"?\S', head, re.M): return True
    md = re.search(r'^depends_on:\s*(.+)$', head, re.M)
    if md and md.group(1).strip().strip('"') not in ('', '[]', 'none', 'null'): return True
    if re.search(r'^status:\s*"?split"?\s*$', head, re.M | re.I): return True
    for k in ("blocked_reason", "hold_reason", "gate_reason", "hq_hold", "blocked_by", "decision_owner", "resume_after", "fail_reason"):
        mk = re.search(r'^%s:\s*(.+)$' % k, head, re.M)
        if mk and mk.group(1).strip().strip('"') not in ('', 'none', 'null'): return True
    if re.search(r'^wait_human:\s*"?(yes|true|1|y)', head, re.M | re.I): return True
    mn = re.search(r'^no_reclaim:\s*"?(.+)$', head, re.M)
    if mn and mn.group(1).strip().strip('"') not in ('', '0', 'false', 'no', 'n'): return True
    return False

def _intentional_stop(t):
    # 261217-142: 의도한 멈춤은 자동화가 되돌리지 않는다.
    head=t[:3000]
    if re.search(r'^ready:\s*"?false"?',head,re.M):
        # 261225: 사유가 전혀 없는 고아 ready:false는 되돌릴 수 있는 가짜 잠금
        if _ready_false_legit(head): return True
    if re.search(r'^wait_human:\s*"?(yes|true|1)',head,re.M|re.I): return True
    if re.search(r'^status:\s*"?(보류|취소)"?',head,re.M): return True
    for k in ("decision_owner","gate_reason","blocked_reason","hold_reason","blocked_by"):
        m=re.search(r'^%s:\s*"?([^"\n]+)'%k,head,re.M)
        if m and m.group(1).strip() not in ("","없음"): return True
    m=re.search(r'(?m)^resume_after:\s*"?([^"\n]+?)"?\s*$',head)
    if m:
        import datetime as _dt
        from ticket_bug_scan import parse_resume as _pr, resume_due_now as _rd
        _raw=m.group(1).strip().strip('"').strip("'")
        if _pr(_raw) is not None and not _rd(_raw,_dt.datetime.now()): return True
    return False
for p in glob.glob(Q+"/대기/*.md"):
    if os.path.basename(p).startswith("261217-118"): continue
    t=open(p,encoding="utf-8",errors="replace").read(); orig=t
    if _intentional_stop(t): continue
    if not re.search(r'^ready:',t,re.M):
        t=re.sub(r'^(---\n)',r'\1ready: true\n',t,count=1)
    elif re.search(r'^ready:\s*"?false"?\s*$', t, re.M | re.I):
        t=re.sub(r'^ready:.*$','ready: true',t,count=1,flags=re.M)  # 261225: 고아 ready:false 해제
    m=re.search(r'^owner:\s*"?([\w-]+)"?',t,re.M)
    if m and m.group(1) not in ("any","미정",""):
        t=re.sub(r'^owner:.*$','owner: "any"',t,count=1,flags=re.M)
    if t!=orig: open(p,"w",encoding="utf-8").write(t)
# 0b) 순번: 3개 줄(1 보안·깨짐·멈춤 / 2 직접지시·본업 / 3 흡수·구조·디자인), 줄 안에서는 먼저 들어온 순.
#     우선순위 표시가 없으면 제목으로 정하고, 2시간 기다리면 한 줄 위로 올린다(2시간에 한 번만).
import time as _time
P1=["보안","개인정보","503","깨짐","멈춤","폭주","잠금","중복 선점","역링크","하드코딩"]
P3=["흡수","구조","디자인","카탈로그","통계","스타일"]
lane_counts={1:0,2:0,3:0}; promoted=0
for p in glob.glob(Q+"/대기/*.md"):
    name=os.path.basename(p)
    t=open(p,encoding="utf-8",errors="replace").read(); orig=t
    m=re.search(r'^prio:\s*"?(\d)"?',t,re.M)
    if m: prio=int(m.group(1))
    else:
        prio=1 if any(k in name for k in P1) else (3 if any(k in name for k in P3) else 2)
        t=re.sub(r'^(---\n)',rf'\1prio: {prio}\n',t,count=1)
    age_h=(_time.time()-os.path.getmtime(p))/3600
    mp=re.search(r'^lane_promoted:\s*"?(\d+)"?',t,re.M)
    last=int(mp.group(1)) if mp else 0
    if prio>1 and age_h>=2 and _time.time()-last>=7200:
        prio-=1; promoted+=1
        t=re.sub(r'^prio:.*$',f'prio: {prio}',t,count=1,flags=re.M)
        if mp: t=re.sub(r'^lane_promoted:.*$',f'lane_promoted: {int(_time.time())}',t,count=1,flags=re.M)
        else: t=re.sub(r'^(---\n)',rf'\1lane_promoted: {int(_time.time())}\n',t,count=1)
    lane_counts[prio]=lane_counts.get(prio,0)+1
    if t!=orig: open(p,"w",encoding="utf-8").write(t)
# 1) 부모가 보류/완료/취소인 선작업 정리 (대기+진행중)
for folder in ["대기","진행중"]:
    for p in glob.glob(Q+f"/{folder}/**/*선작업*.md",recursive=True):
        name=os.path.basename(p)
        m=re.search(r'선작업_(?:auto_)?(2612\d\d-[\w-]+?)_',name)
        if not m: continue
        parent=m.group(1)
        # auto_ 접두 부모도 시도
        pf,_=find_ticket(parent)
        if pf is None:
            pf,_=find_ticket("auto_"+parent)
        if pf in ("보류","완료","취소","보류_중복정리"):
            text=open(p,encoding="utf-8",errors="replace").read()
            text=re.sub(r'ready:\s*"?true"?','ready: false',text,count=1)
            text+=f"\n\n## 병목 가드 자동 정리\n- 부모 티켓 {parent}가 {pf} 상태라 선작업을 대기(막힘)로 돌렸다(2026-12-22 보류 폐지). 부모가 풀리면 다시 켠다.\n"
            dst=os.path.join(Q,"대기",name)
            text=re.sub(r'^status:.*$','status: "대기"',text,count=1,flags=re.M)
            if 'blocked_reason:' not in text[:2000]:
                text=text.replace('---\n','---\nblocked_reason: "선행 부모 %s %s — 병목 가드"\n' % (parent,pf),1)
            if os.path.abspath(dst)==os.path.abspath(p):
                open(p,"w",encoding="utf-8").write(text); moved.append((name,parent,pf))
            elif not os.path.exists(dst):
                open(dst,"w",encoding="utf-8").write(text); os.remove(p); moved.append((name,parent,pf))
# 2) 같은 앱 동시 진행 경고
apps={"뮤직":["뮤직","MuseWave","music"],"교번":["교번","shift"],"공부":["공부","study"],"투자":["투자","무한","VR"],"대시보드":["대시보드","협업관제","collab"]}
prog=glob.glob(Q+"/진행중/**/*.md",recursive=True)
for app,keys in apps.items():
    hits=[os.path.basename(p) for p in prog if any(k in os.path.basename(p) for k in keys)]
    if len(hits)>1: warnings.append(f"{app} 동시 진행 {len(hits)}건: {', '.join(hits)}")
# 3) 주인 없는 CPU 차단 + 부하
# 지우님 승인(2026-12-17): 이름 없는 stdin 작업(python3 -)이 30분 넘게 CPU 50% 이상이면 자동 종료.
# 이름 있는 작업(파일로 실행)은 끄지 않고 경고만 한다.
import signal, time
LOG=os.path.expanduser("~/.hermes/bottleneck_guard.log")
def etime_sec(s):
    d=0
    if "-" in s: d, s = s.split("-",1); d=int(d)*86400
    p=[int(x) for x in s.split(":")]
    return d + (p[0]*3600+p[1]*60+p[2] if len(p)==3 else p[0]*60+p[1])
import load_gate as _lg_bg
load=float(_lg_bg.check(persist=False).get("load1") or 0.0)  # 261227 load_gate 정본
if load>_dyn_load_limit(15.0): warnings.append(f"부하 {load:.1f} (10 초과)")
out=subprocess.run(["ps","-eo","pid,%cpu,etime,args","--sort=-%cpu"],capture_output=True,text=True, timeout=60).stdout.splitlines()[1:15]
for line in out:
    parts=line.split(None,3)
    if len(parts)<4: continue
    pid,cpu,etime,args=int(parts[0]),float(parts[1]),parts[2],parts[3].strip()
    if cpu<=50 or etime_sec(etime)<=1800: continue
    # 예외 등록: ~/.hermes/bottleneck_allow.txt 한 줄에 "pid 만료시각(epoch) 이유"
    allowed=False
    try:
        for line in open(os.path.expanduser("~/.hermes/bottleneck_allow.txt"),encoding="utf-8"):
            f=line.split()
            if len(f)>=2 and f[0]==str(pid) and float(f[1])>time.time(): allowed=True
    except FileNotFoundError:
        pass
    if allowed:
        warnings.append(f"예외 등록된 작업 pid {pid} cpu={cpu} etime={etime} (끄지 않음)"); continue
    if args in ("python3 -","python -"):
        try:
            os.kill(pid, signal.SIGTERM)
            msg=f"{time.strftime('%F %T')} KILLED unnamed pid={pid} cpu={cpu} etime={etime}"
            warnings.append(msg)
            with open(LOG,"a",encoding="utf-8") as f: f.write(msg+"\n")
        except Exception as e:
            warnings.append(f"kill failed pid={pid}: {e}")
    else:
        warnings.append(f"CPU {cpu}% 이름 있는 작업 pid {pid} 경과 {etime} {args[:60]}")
try:  # 261225 LEGACY-RELIC: 부하 임계값 정본(load5)
    import load_thresholds as _LT_RELIC
except Exception:
    class _LT_RELIC:
        LANE_FULL_MAX, LANE_HALF_MAX = 22.0, 28.0
cap=12 if load<_LT_RELIC.LANE_FULL_MAX else (8 if load<=_LT_RELIC.LANE_HALF_MAX else 0)
if cap and len(prog)>cap: warnings.append(f"동시 실행 {len(prog)}건이 부하 기준 상한 {cap}건 초과")
if not cap: warnings.append(f"부하 {load:.1f} 초과로 무거운 일 신규 시작 중단 구간 (진행중 {len(prog)}건)")
print("lanes",lane_counts,"promoted",promoted,"concurrency_cap",cap)
print("moved_prework",len(moved))
for m in moved: print("MOVED",m)
print("load",round(load,2),"waiting",len(glob.glob(Q+"/대기/*.md")),"inprogress",len(prog))
for w in warnings: print("WARN",w)
