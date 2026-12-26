#!/usr/bin/env python3
# 무토큰 배정기: 빈 실행팀 폴더에 준비된 티켓 1건씩 배정 (LLM 없음)
# AA013 2026-12-18 pickle_2 수정:
#  - "1) 잠금 풀기" 삭제. AUTO 가 ready:false·decision_owner·status:보류·return_count 를 제멋대로 되돌리지 않는다.
#  - owner 지정 강제: owner 가 any/빈값이 아니면 그 담당자에게만 배정(팀 이름이면 teams.json 구성원에게만). agents 밖 owner(예: muse_1)는 아무에게도 배정하지 않는다.
#  - 반납 직후 재배정 금지: returned_at/released_at 이 COOLDOWN_MIN(30)분 안이면 skip.
#  - queue_board._claim_gate_block 과 같은 기준(decision_owner·blocked/hold/gate 이유·no_reclaim·wait_human·보류/취소·resume_after·부모 총괄)으로 거른다.
import sys as _sys
if len(_sys.argv)>1:
    print("사용법: auto_assign.py (인자 없음 — 빈 실행팀 폴더에 준비된 티켓 1건씩 배정)")
    _sys.exit(0 if _sys.argv[1] in ("-h","--help") else 2)
import os,re,glob,shutil,datetime,json
Q="/home/fred9303/.hermes/local_queue/백로그_큐"
wait,prog=Q+"/대기",Q+"/진행중"
agents=["keyring","keyring_2","keyring_3","keyring_4","keyring_5","pickle_3","pickle_2","queuing_3","muse_3"]  # 2026-12-25 자동화 티켓처리모드 재개: muse_3 자동배정 복귀
# 큐잉3 실행팀: 본티켓도 배정받아 완료까지 닫는다 (2026-12-19 지우님 지시)
assist_only=set()
COOLDOWN_MIN=30  # 반납 직후 재선점 차단 시간: 10분 크론 3회 동안 그대로 두어 반납한 사람·감독관이 다시 볼 여유를 준다
# 2026-12-20 자정 복귀: keyring·keyring_3 휴먼 해제(판정기 assignable), 아래 휴먼 판정으로만 제외
def _ledger_sync(path, folder, owner=None):
 # 2026-12-22 A담당: queue_ledger.db 은퇴. queue.db 정본 거울만 맞춘다.
 try:
  import queue_transition
  queue_transition.mirror_path(path)
 except Exception:
  pass

bad=["비밀번호","삭제","구매","결제","키 발급","키발급"]
log=os.path.expanduser("~/.hermes/auto_assign.log")
def note(m):
 with open(log,"a",encoding="utf-8") as f: f.write(datetime.datetime.now().isoformat()+" "+m+"\n")

def _clean(v):
 v=(v or "").strip().strip('"').strip()
 if v.endswith("---"): v=v[:-3].strip().strip('"').strip()   # 닫는 --- 가 값 뒤에 붙은 티켓
 return v

def meta_of(s):
 d={}
 for k in ("id","owner","fallback_owner","files","target_file","depends_on","waiting_for","claimed_by","ready","priority","prio","status","title","tags","kind","decision_owner",
           "blocked_reason","hold_reason","gate_reason","hq_hold","blocked_by","no_reclaim","wait_human",
           "resume_after","returned_at","released_at","stage","tier","not_ready_reason"):
  m=re.search(r"^"+k+r":[ \t]*(.*)$", s[:2500], re.M)
  if m: d[k]=_clean(m.group(1))
 return d

def _team_members(owner):
 try:
  d=json.load(open(os.path.expanduser("~/.hermes/registry/teams.json"),encoding="utf-8"))
  teams={str(t).strip().lower():{str(m).strip().lower() for m in (mem or [])} for t,mem in (d.get("teams") or {}).items()}
  for alias,canon in (d.get("legacy_aliases") or {}).items():
   c=teams.get(str(canon).strip().lower())
   if c: teams.setdefault(str(alias).strip().lower(),set()).update(c)
  return teams.get((owner or "").strip().lower(),set())
 except Exception:
  return set()

def owner_ok(owner,a):
 o=(owner or "").strip().lower()
 if not o or o in ("any","미정","none","null"): return True
 tm=_team_members(o)
 if tm: return a.lower() in tm or a.split("_")[0].lower() in tm
 # queue_board.usable 과 같게: 정확 일치 또는 계열 접두어 일치(keyring → keyring_2 등)
 return o==a.lower() or o==a.split("_")[0].lower()

def _parse_dt(raw):
 s=(raw or "").strip().strip('"').strip()
 if not s: return None
 s2=re.sub(r"([+-]\d{2})(\d{2})$",r"\1:\2",s)               # +0900 → +09:00
 if re.match(r"^\d{4}-\d{2}-\d{2} \d",s2): s2=s2.replace(" ","T",1)   # "2026-12-19 00:03" → ISO
 try:
  dt=datetime.datetime.fromisoformat(s2)
 except ValueError:
  return None
 if dt.tzinfo is not None:
  dt=dt.astimezone().replace(tzinfo=None)                   # 서버 현지시각(KST) 기준 naive 로
 return dt

def _no_reclaim_block(d,who=None):
 # AA058: queue_board와 같은 정본 해석기를 사용한다. C2_LEGACY_NORECLAIM_V1=0 롤백.
 nr=(d.get("no_reclaim","") or "").strip().strip('"')
 if os.getenv("C2_LEGACY_NORECLAIM_V1", "1") == "0":
  names=[x.strip() for x in re.split(r"[,\s]+",nr.lower()) if x.strip()]
  if any(x in ("1","true","yes","y") for x in names): return "재선점 잠금(no_reclaim)"
  if who and who.strip().lower() in names: return "재선점 잠금(no_reclaim="+who+")"
  return ""
 from zr_modules.noreclaim_hybrid import parse_no_reclaim, block_decision
 mode=parse_no_reclaim(nr)["mode"]
 if mode=="none": return ""
 if mode=="actors" and who is None: return ""
 if mode=="actors" and os.getenv("NO_RECLAIM_NAME_ONLY_V1", "1") != "0" and os.getenv("NO_RECLAIM_SCOPE_V1", "1") != "0":
  blocked,why=block_decision(nr,who)
  return why if blocked else ""
 return "재선점 잠금(no_reclaim)" if mode=="global" else "재선점 잠금(no_reclaim: 해석불가)"
def gate_block(s,d,now,who=None):
 head=s[:2500]
 if any(x in (d.get("title","")+d.get("tags","")) for x in bad): return "금지어"  # AA064 본문 금지문구 제외, 제목·태그만 판정
 _rv=d.get("ready","").strip().lower()
 if _rv not in ("true","1","yes","y"):
  # 261225: 사유(not_ready_reason·depends_on·status:split 및 다른 차단 필드)가 전혀 없는 고아 ready:false는 차단 사유로 보지 않는다
  _legit=True
  if _rv in ("false","0","no","n"):
   _deps=d.get("depends_on","").strip().strip('"')
   _legit=(bool(d.get("not_ready_reason","").strip()) or _deps not in ("","[]","none","null")
    or d.get("status","").strip().lower()=="split"
    or any(d.get(k,"").strip().strip('"') not in ("","[]","none","null") for k in ("blocked_reason","hold_reason","gate_reason","hq_hold","blocked_by","decision_owner","resume_after","fail_reason"))
    or d.get("wait_human","").strip().strip('"').lower() in ("1","true","yes","y")
    or d.get("no_reclaim","").strip().strip('"').lower() not in ("","0","false","no","n"))
  if _legit: return "준비 미달(ready)"
 tid=d.get("id","").strip().upper()
 if (d.get("kind","").strip().lower() in ("parent","coordinator","총괄","부모")
   or ("-PJ" in tid and ("총괄" in d.get("title","") or "총괄" in d.get("tags","")))
   or ("총괄 티켓은 선점하지 않" in s)):
  return "부모 총괄 티켓(선점 금지)"
 _nr=_no_reclaim_block(d,who)
 if _nr: return _nr
 for k in ("gate_reason","blocked_reason","hold_reason","hq_hold"):
  v=d.get(k,"").strip()
  if not v: continue
  if k=="gate_reason" and v.startswith("부하 비정상"): continue   # 만들 때 적힌 옛 스냅샷 — queue_board 와 같은 규칙
  return k
 if d.get("decision_owner","").strip(): return "결정 대기(decision_owner)"
 if d.get("blocked_by","").strip(): return "차단됨(blocked_by)"
 if d.get("wait_human","").strip().lower() in ("1","true","yes","y"): return "사람 답 대기(wait_human)"
 if d.get("status","").strip() in ("보류","취소"): return "보류/취소 표시"
 ra=_parse_dt(d.get("resume_after"))
 if ra is not None and ra>now: return "재개일 전(resume_after)"
 for k in ("returned_at","released_at"):
  rt=_parse_dt(d.get(k))
  if rt is not None and (now-rt) < datetime.timedelta(minutes=COOLDOWN_MIN):
   return "반납 직후("+k+")"
 return ""

# SINGLE_LANE 2026-12-22 사용자 승인으로 해제(enabled=false). 담당당 진행중 1건(빈 폴더만)·전체 상한 병렬.
try:
 _load1=os.getloadavg()[1]
except Exception:
 _load1=0
try:  # 261225 LEGACY-RELIC: 부하 임계값 정본(load5)
 _LT_RELIC_HIGH = __import__("load_thresholds").WAKE_HIGH
except Exception:
 _LT_RELIC_HIGH = 22.0
if _load1 > _LT_RELIC_HIGH:
 note(f'load_hold load={_load1:.2f}'); print(0,['load_hold',round(_load1,2)]); raise SystemExit(0)
try:
 _sl=json.load(open(os.path.expanduser("~/.hermes/state/single_lane.json")))
except Exception:
 _sl={}
if _sl.get("enabled"):
 _prog_n=len(glob.glob(prog+"/*/*.md"))
 if _prog_n>=int(_sl.get("max_main",1)):
  note(f"single_lane_hold prog={_prog_n}"); print(0,["single_lane_hold",_prog_n]); raise SystemExit(0)
 agents=agents[:1]
now=datetime.datetime.now()
items=[]
for f in glob.glob(wait+"/*.md"):
 try:
  s=open(f,encoding="utf-8",errors="ignore").read()
  d=meta_of(s)
  if gate_block(s,d,now): continue
  pr=d.get("priority") or d.get("prio") or "9"
  m=re.search(r"\d+",pr); pr=int(m.group(0)) if m else 9
  _pw=0 if ("free_prework_" in s or "선작업 결과" in s) else 1  # 261219-503 본착수 우선가산: 같은 순위면 선작업 붙은 티켓 먼저
  items.append((pr,_pw,os.path.getmtime(f),f,d))
 except Exception:
  continue
items.sort(key=lambda x:(x[0],x[1],x[2]))
moved=[]
for a in agents:
 try:
  # 2026-12-20 지우님 정정: 휴먼 지시가 있어도 명단에 박지 말고 실제 상태값 확인과 본인 소통을 먼저 한다.
  # agent_state state가 working/idle이면 배정하고 human일 때만 제외한다. 상태값 없을 때만 판정기 보조.
  try:
   _st=json.load(open(os.path.expanduser(chr(126)+"/.hermes/state/agent_state.json")))
   _actual=str((((_st.get("agents") or {}).get(a) or {}).get("state") or "")).lower()
  except Exception:
   _actual=""
  if _actual=="human": continue
  if _actual not in ("working","idle"):
   try:
    import sys as _sys; _sys.path.insert(0,os.path.expanduser(chr(126)+"/.hermes/scripts"))
    import worker_verdict as _wv
    if _wv.judge(a).get("state")=="human": continue
   except Exception: continue
  dpath=os.path.join(prog,a); os.makedirs(dpath,exist_ok=True)
  if glob.glob(dpath+"/*.md"): continue
  pick=None
  # 2026-12-21 갈래B: 자동 배정도 queue_board claim 게이트(파일 잠금·선행·
  # 지정 담당·files 메타)를 그대로 통과해야 한다. 게이트를 못 읽으면 배정하지 않는다.
  try:
   import sys as _sys2; _sys2.path.insert(0,os.path.expanduser("~/.hermes/scripts"))
   import queue_board as _qb
   _gate=_qb._claim_gate_block
  except Exception:
   note("assign_gate_unavailable"); continue
  for it in items:
   _desig=(it[4].get("owner") or "").strip()
   if not _desig or _desig.lower() in ("any","미정","none","null"):
    _desig=(it[4].get("fallback_owner") or "").strip()
   if not owner_ok(_desig,a): continue
   try:
    import pathlib as _pl
    _m,_b=_qb.parse(_pl.Path(it[3]))
    if _gate(_m,_pl.Path(Q),_b,who=a): continue
   except Exception:
    continue
   if _no_reclaim_block(it[4],a): continue  # AA058 반납한 사람에게 다시 배정 금지
   if a in assist_only:
    _st=(it[4].get('stage') or '')+' '+(it[4].get('tier') or '')+' '+(it[4].get('title') or '')+' '+(it[4].get('tags') or '')
    if not any(k in _st for k in ('선작업','검수','정리','light')): continue
   pick=it; break
  if not pick: continue
  items.remove(pick); pr,_pw,mt,f,_=pick
  dest=os.path.join(dpath,os.path.basename(f)); __import__('queue_transition').move_and_mirror(f,dest)
  t=open(dest,encoding='utf-8',errors='ignore').read()
  t=re.sub(r'^status:.*$', 'status: "진행중"', t, count=1, flags=re.M)
  t=re.sub(r'^claimed_by:.*$', 'claimed_by: '+a, t, count=1, flags=re.M) if 'claimed_by:' in t else t.replace('---\n','---\nclaimed_by: '+a+'\n',1)
  open(dest,'w',encoding='utf-8').write(t); _ledger_sync(dest, '진행중', owner=a); moved.append(a+':'+os.path.basename(f)[:40])  # 261222-ASSIGN-ROLE1 병렬: 빈 담당마다 1건씩
 except Exception:
  continue
note(f"assigned={len(moved)} {moved} waiting={len(glob.glob(wait+'/*.md'))}")
print(len(moved),moved)
