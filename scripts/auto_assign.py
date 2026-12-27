#!/usr/bin/env python3
# 무토큰 배정기: 빈 실행팀 폴더에 준비된 티켓 1건씩 배정 (LLM 없음)
# AA013 2026-12-18 pickle_2 수정:
#  - "1) 잠금 풀기" 삭제. AUTO 가 ready:false·decision_owner·status:보류·return_count 를 제멋대로 되돌리지 않는다.
#  - owner 지정 강제: owner 가 any/빈값이 아니면 그 담당자에게만 배정(팀 이름이면 teams.json 구성원에게만). agents 밖 owner(예: muse_1)는 아무에게도 배정하지 않는다.
#  - 반납 직후 재배정 금지: returned_at/released_at 이 COOLDOWN_MIN(30)분 안이면 skip.
#  - queue_board._claim_gate_block 과 같은 기준(decision_owner·blocked/hold/gate 이유·no_reclaim·wait_human·보류/취소·resume_after·부모 총괄)으로 거른다.
import sys as _sys
_AA_DRY = "--dry-run" in _sys.argv[1:]
_AA_REST = [a for a in _sys.argv[1:] if a != "--dry-run"]
if _AA_REST:
    print("사용법: auto_assign.py [--dry-run] (인자 없음 — 빈 실행팀 폴더에 준비된 티켓 1건씩 배정)")
    _sys.exit(0 if _AA_REST[0] in ("-h","--help") else 2)
import os,re,glob,shutil,datetime,json
Q=os.environ.get("BACKLOG_Q_ROOT") or "/home/fred9303/.hermes/local_queue/백로그_큐"
wait,prog=Q+"/대기",Q+"/진행중"
agents=["keyring","keyring_2","keyring_3","keyring_4","keyring_5","pickle_3","pickle_2","queuing_3","muse_3"]  # 2026-12-25 자동화 티켓처리모드 재개: muse_3 자동배정 복귀

# 261228-18 AUTO_ASSIGN_IDLE_ROSTER_V1: 유휴 일꾼 해방 — 하드코딩 9명 목록에 없던
# 레지스트리(teams.json)의 총괄·실행·지원팀 일꾼도 빈 폴더면 배정 후보에 넣는다.
#   제외: 휴면(pickle_3_app)·design_only/자문전용(gemini_agent·gemini_web)·선작업전용
#        (restrictions "본티켓 선점 금지")·총괄 본체 pickle(컨트롤 롤).
#   hermes* 는 무료 일꾼이라 tier: heavy 티켓은 받지 않는다(체급 매칭).
#   롤백: AUTO_ASSIGN_IDLE_ROSTER_V1=0 → 예전 9명 하드코딩 목록 그대로.
_TEAMS_FILE = os.environ.get("WORKER_REGISTRY_TEAMS_FILE") or os.path.expanduser("~/.hermes/registry/teams.json")
_ADVISORY_ONLY = frozenset({"gemini_agent", "gemini_web", "pickle"})
_HEAVY_BLOCK_PREFIXES = ("hermes",)

def _idle_roster_extra():
    if str(os.environ.get("AUTO_ASSIGN_IDLE_ROSTER_V1", "1")).strip() == "0":
        return []
    try:
        with open(_TEAMS_FILE, encoding="utf-8") as _f:
            _d = json.load(_f)
        _teams = _d.get("teams") or {}
        _dorm = {str(x).strip().lower() for x in (_teams.get("휴면") or [])}
    except Exception:
        return []
    _out = []
    for _tn in ("총괄팀", "실행팀", "지원팀"):
        for _m in (_teams.get(_tn) or []):
            _w = str(_m).strip().lower()
            if not _w or _w in _dorm or _w in _ADVISORY_ONLY or _w in agents or _w in _out:
                continue
            try:
                with open(os.path.expanduser("~/.hermes/worker_status/%s.json" % _w), encoding="utf-8") as _sf:
                    _st = json.load(_sf)
            except Exception:
                _st = {}
            if str(_st.get("role") or "").strip().lower() == "design_only":
                continue
            _restr = _st.get("restrictions") or []
            if isinstance(_restr, (list, tuple)) and any(("본티켓" in str(r)) and ("금지" in str(r)) for r in _restr):
                continue
            _out.append(_w)
    return _out

agents = agents + _idle_roster_extra()


def _canonical_auto_claim(ticket_id, worker, source, dest, root):
    """Use authoritative claim transition; never mint or reuse a lease here."""
    if os.environ.get("AUTO_ASSIGN_CANON_CLAIM_V1", "1").strip() == "0":
        return "stop", "canonical_claim_safe_stop"
    if not ticket_id or not worker:
        return "defer", "missing_exact_id_or_worker"
    import subprocess
    import pathlib
    board = os.path.join(os.path.expanduser("~/.hermes/scripts"), "queue_board.py")
    cmd = [_sys.executable, board, "--root", root, "claim", "--id", ticket_id, "--who", worker]
    source_path, dest_path, root_path = map(pathlib.Path, (source, dest, root))
    prog_path = root_path / "진행중"
    if (not worker or pathlib.Path(worker).name != worker or worker in (".", "..") or
            dest_path != prog_path / worker / source_path.name):
        return "stop", "canonical_claim_readback_unconfirmed"
    import stat
    paths = (prog_path / source_path.name, dest_path)
    def identity(s):
        return s.st_dev, s.st_ino, s.st_mtime_ns, s.st_size
    def probe(p):
        try:
            st = p.lstat()
        except FileNotFoundError:
            return ("absent",)
        if not stat.S_ISREG(st.st_mode):
            raise OSError("nonregular canonical path")
        fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as f:
            before = os.fstat(f.fileno())
            head = f.read(8192)
            after = os.fstat(f.fileno())
        if not (identity(st) == identity(before) == identity(after) == identity(p.lstat())):
            raise OSError("canonical path changed")
        return ("present", identity(after), head)
    def absent(p):
        try:
            p.lstat()
        except FileNotFoundError:
            return True
        return False
    try:
        before = probe(source_path)
        if before[0] != "present" or tuple(probe(p) for p in paths) != (("absent",), ("absent",)):
            return "stop", "canonical_claim_preflight_unconfirmed"
    except OSError:
        return "stop", "canonical_claim_preflight_unavailable"
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        return "stop", "claim_timeout_unknown"
    except OSError:
        return "stop", "claim_transport_unavailable"
    out = (result.stdout or "").splitlines()
    lines = out + (result.stderr or "").splitlines()
    tokens = [line[len("LEASE_TOKEN:"):] for line in out if line.startswith("LEASE_TOKEN:")]
    token_markers = [line for line in lines if line.startswith("LEASE_TOKEN:")]
    reject_markers = [line for line in lines if line.startswith(("ONE_TICKET_LIMIT:", "POOL_FULL:", "POOL_UNKNOWN:"))]
    good_rc = type(result.returncode) is int and result.returncode == 0
    if not token_markers:
        try:
            untouched = probe(source_path) == before and tuple(probe(p) for p in paths) == (("absent",), ("absent",))
        except OSError:
            untouched = False
        if untouched and len(reject_markers) == 1:
            marker = reject_markers[0]
            if (good_rc and marker in out and
                    marker == f"ONE_TICKET_LIMIT:{worker}: 이미 진행 중인 티켓이 있어 새 티켓을 잡을 수 없습니다."):
                return "defer", "canonical_one_ticket_limit"
            if re.fullmatch(r"POOL_FULL:[0-9]+/[0-9]+: 실시간 자원 여유 대기", marker):
                return "stop", "canonical_pool_full"
            if re.fullmatch(r"POOL_UNKNOWN:" + re.escape(ticket_id) + r": 자원 정본 확인 불가(?:[, ]+.*)?", marker):
                return "stop", "canonical_pool_unknown"
        return "stop", "canonical_claim_outcome_unknown"
    if (not good_rc or len(token_markers) != 1 or len(tokens) != 1 or reject_markers or
            not tokens[0] or tokens[0].strip() != tokens[0] or tokens[0].lower() in ("null", "none", "~")):
        return "stop", "canonical_claim_outcome_unknown"
    expected_token = tokens[0]  # never log the lease credential
    try:
        if not absent(source_path):
            return "stop", "canonical_claim_readback_unconfirmed"
        observed = tuple(probe(p) for p in paths)
        present = [x for x in observed if x[0] == "present"]
        if len(present) != 1:
            return "stop", "canonical_claim_readback_unconfirmed"
        lines = present[0][2].splitlines()
        if not lines or lines[0] != b"---" or b"---" not in lines[1:]:
            return "stop", "canonical_claim_readback_unconfirmed"
        head = b"\n".join(lines[1:lines.index(b"---", 1)]).decode("utf-8", "strict")
        fields = {}
        for name in ("id", "status", "claimed_by", "lease_token", "lease_epoch"):
            matches = re.findall(r"(?m)^" + re.escape(name) + r":[ \t]*([^\r\n]*)", head)
            if len(matches) != 1:
                return "stop", "canonical_claim_readback_unconfirmed"
            value = matches[0].strip()
            if value[:1] in ('"', "'"):
                if len(value) < 2 or value[-1] != value[0]:
                    return "stop", "canonical_claim_readback_unconfirmed"
                value = value[1:-1].strip()
            fields[name] = "" if value.lower() in ("", "null", "none", "~") else value
        if (fields["id"] != ticket_id or fields["status"] != "진행중" or
                fields["claimed_by"] != worker or fields["lease_token"] != expected_token or
                not fields["lease_epoch"] or not absent(source_path) or
                tuple(probe(p) for p in paths) != observed):
            return "stop", "canonical_claim_readback_unconfirmed"
    except (OSError, UnicodeError):
        return "stop", "canonical_claim_readback_unavailable"
    return "ok", "canonical_claim_confirmed"

def _age_ts_of(f, d, now):
    """기아(age-out) 판정용 나이 기준. 261228-18 AUTO_ASSIGN_AGE_CREATED_V1:
    파일 mtime 은 다른 0토큰 루틴이 기록칸을 채우며 수시로 갱신해 '30분 이상 대기' 판정이
    거의 안 걸렸다 → 티켓 created 시각(없으면 mtime)을 쓴다. =0 이면 예전 mtime 그대로."""
    if str(os.environ.get("AUTO_ASSIGN_AGE_CREATED_V1", "1")).strip() == "0":
        return os.path.getmtime(f)
    c = _parse_dt(d.get("created"))
    if c is None or c > now:
        return os.path.getmtime(f)
    return c.timestamp()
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
_lg_res={}
try:
 import load_gate as _lg_aa
 _lg_res=_lg_aa.check(persist=False) or {}
 _load1=float(_lg_res.get("load1") or 0.0)
except Exception:
 _load1=0
try:  # 261225 LEGACY-RELIC: 부하 임계값 정본(load5)
 _LT_RELIC_HIGH = __import__("load_thresholds").WAKE_HIGH
except Exception:
 _LT_RELIC_HIGH = 22.0
if _load1 > _LT_RELIC_HIGH:
 note(f'load_hold load={_load1:.2f}'); print(0,['load_hold',round(_load1,2)]); raise SystemExit(0)
# 2026-12-27 muse_4 상태기반 게이트 (사용자 승인: keyring_4_1 PSI AIMD 261227-222와 합침).
# 고정 상한 12를 제거하고, 신규 배정 수는 load_gate PSI AIMD new_starts(지속 압력·
# 히스테리시스·한 단계씩)가 정한다. 일꾼 생존·파일충돌·선행은 아래 기존 게이트가
# 그대로 본다. 기존 진행분은 강제종료하지 않고 자연히 빠진다.
# 롤백: STATE_GATE=off -> 옛 고정 상한(AUTO_ASSIGN_MAX_PROG, 기본 12)
_intake_limit=None
_soft_hold=False; _sg_reason=''
_gemini_gate=os.getenv('GEMINI_GATE_V1','1')!='0'  # 2026-12-27 제미나이 자문 반영, =0 롤백
if os.getenv('STATE_GATE','on').lower()=='off':
 _max_prog=int(os.getenv('AUTO_ASSIGN_MAX_PROG','12') or 0)
 if _max_prog>0:
  _prog_now=len(glob.glob(prog+'/*/*.md'))
  if _prog_now>=_max_prog:
   note(f'prog_cap_hold prog={_prog_now} cap={_max_prog}'); print(0,['prog_cap_hold',_prog_now,_max_prog]); raise SystemExit(0)
else:
 _aimd=(_lg_res.get('resource_aimd_v1') or {}) if isinstance(_lg_res,dict) else {}
 if _aimd.get('valid'):
  _intake_limit=int(_aimd.get('new_starts') or 0)
  _sg_reason=str(_aimd.get('reason') or '')
 else:
  _intake_limit=1  # 측정 불가: 0(전면차단)도 무제한도 아닌 trickle 1건/주기
  _sg_reason='aimd_invalid_trickle'
 if _intake_limit<=0:
  # 소프트 게이트(AIMD) 차단: 하드 게이트와 분리. 기아 방지 age-out 판정 뒤에 최종 결정.
  if _gemini_gate:
   _soft_hold=True
  else:
   note(f'state_gate_hold new_starts=0 reason={_sg_reason} band={_lg_res.get("band")}'); print(0,['state_gate_hold',_sg_reason]); raise SystemExit(0)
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
  items.append((pr,_pw,_age_ts_of(f,d,now),f,d))
 except Exception:
  continue
items.sort(key=lambda x:(x[0],x[1],x[2]))  # 같은 순위 안에서는 오래 기다린 순(aging)
if _soft_hold:
 # 기아 방지(제미나이 자문): 30분 이상 대기한 준비 티켓은 AIMD와 무관하게 최우선 1레인.
 # 단 하드 게이트(일꾼 생존·파일 겹침·선행)는 아래에서 그대로 적용, 과다 진입분은 강제종료 없이 자연 소모.
 _aged=[it for it in items if (now.timestamp()-it[2])>=1800]
 if _aged:
  _intake_limit=1; items.sort(key=lambda x:x[2])
  note(f'age_out_lane oldest_min={int((now.timestamp()-_aged[0][2])//60)} soft_reason={_sg_reason}')
 else:
  note(f'state_gate_hold new_starts=0 reason={_sg_reason} band={_lg_res.get("band")} aged=0'); print(0,['state_gate_hold',_sg_reason]); raise SystemExit(0)
moved=[]
for a in agents:
 if _intake_limit is not None and len(moved)>=_intake_limit: break
 try:
  # 2026-12-20 지우님 정정: 휴먼 지시가 있어도 명단에 박지 말고 실제 상태값 확인과 본인 소통을 먼저 한다.
  # agent_state state가 working/idle이면 배정하고 human일 때만 제외한다. 상태값 없을 때만 판정기 보조.
  try:
   _st=json.load(open(os.path.expanduser(chr(126)+"/.hermes/state/agent_state.json")))
   _actual=str((((_st.get("agents") or {}).get(a) or {}).get("state") or "")).lower()
  except Exception:
   _actual=""
  if _actual=="human": continue
  if _gemini_gate:
   # 하드 게이트(제미나이 자문): 일꾼 생존 불투명이면 예외 없이 진입 금지.
   # 생존 정본은 worker_verdict.assignable (agent_state last_seen은 심박이 아님을 실측 확인).
   try:
    import sys as _sys; _sys.path.insert(0,os.path.expanduser(chr(126)+"/.hermes/scripts"))
    import worker_verdict as _wv
    _vd=_wv.judge(a)
    if not _vd.get("assignable"):
     note(f'hard_gate_skip agent={a} verdict={_vd.get("state")}'); continue
   except Exception:
    note(f'hard_gate_skip agent={a} verdict=unavailable'); continue
  elif _actual not in ("working","idle"):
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
   if str(a).startswith(_HEAVY_BLOCK_PREFIXES) and str(it[4].get("tier") or "").strip().lower() == "heavy":
    continue  # 261228-18: 무료 일꾼(hermes*)은 tier: heavy 티켓을 받지 않는다
   if a in assist_only:
    _st=(it[4].get('stage') or '')+' '+(it[4].get('tier') or '')+' '+(it[4].get('title') or '')+' '+(it[4].get('tags') or '')
    if not any(k in _st for k in ('선작업','검수','정리','light')): continue
   pick=it; break
  if not pick: continue
  _pick_idx=items.index(pick); items.pop(_pick_idx); pr,_pw,mt,f,_=pick
  dest=os.path.join(dpath,os.path.basename(f))
  if _AA_DRY:
   moved.append('DRY:'+a+':'+os.path.basename(f)[:36]); continue
  _tid = str(pick[4].get("id") or "").strip()
  _claim_state,_claim_reason = _canonical_auto_claim(_tid,a,f,dest,Q)
  if _claim_state != "ok":
   note(f"canonical_claim agent={a} ticket={_tid} result={_claim_reason}")
   if _claim_state == "stop": break
   if _claim_reason == "canonical_one_ticket_limit": items.insert(_pick_idx,pick)
   continue
  moved.append(a+':'+os.path.basename(f)[:40])
 except Exception:
  continue
note(f"assigned={len(moved)} {moved} waiting={len(glob.glob(wait+'/*.md'))} roster={len(agents)}")
print(len(moved),moved)
