#!/usr/bin/env python3
import sys
USAGE = '사용법: python3 queue_integrity.py  (인자 없음: 큐 무결성 정리 실행)'
if sys.argv[1:]:
    if sys.argv[1:] in (['-h'], ['--help']):
        print(USAGE); sys.exit(0)
    print(USAGE, file=sys.stderr); sys.exit(2)
import pathlib,re,time,shutil,json
Q=pathlib.Path('/home/fred9303/.hermes/local_queue/백로그_큐')
WAIT,DOING,DONE,HOLD=Q/'대기',Q/'진행중',Q/'완료',Q/'보류'
DUP=Q/'보류_중복정리';DUP.mkdir(exist_ok=True)
def txt(p):
 try:return p.read_text(encoding='utf-8',errors='ignore')
 except:return ''
def tid(n):
 m=re.search(r'(2612\d{2}-\d+)',n);return m.group(1) if m else ''
def field(t,k):
 m=re.search(rf'(?m)^{k}:\s*"?([^"\n]+)"?\s*$',t);return m.group(1).strip() if m else ''
def setf(t,k,v):
 return re.sub(rf'(?m)^{k}:.*$',f'{k}: "{v}"',t,count=1) if re.search(rf'(?m)^{k}:',t) else t.replace('---\n',f'---\n{k}: "{v}"\n',1)
# 0) 헤르메스는 선작업 티켓만 든다. 일반 티켓을 들면 즉시 대기로 돌린다
for w in ('hermes','hermes_2'):
 for f in list((DOING/w).glob('*.md')):
  t=txt(f)
  if field(t,'prework') in ('1','true','yes') or field(t,'lane')=='prework' or '[선작업]' in field(t,'title'):continue
  t=setf(t,'owner','any');t=setf(t,'status','대기');t=setf(t,'no_reclaim',w);t=setf(t,'claimed_by','');t=setf(t,'claimed_at','')
  dst=WAIT/f.name
  if not dst.exists():f.write_text(t,encoding='utf-8');__import__('queue_transition').move_and_mirror(f,dst);print('hermes_nonprework_released',tid(f.name),w)
# 0-1) 헤르메스가 일반 티켓을 완료로 옮겨도 대기로 되돌린다
for f in list(DONE.rglob("*261215-*.md")):
 t=txt(f)
 if field(t,'claimed_by') not in ('hermes','hermes_2'):continue
 if field(t,'prework') in ('1','true','yes') or field(t,'lane')=='prework' or '[선작업]' in field(t,'title'):continue
 t=setf(t,'owner','any');t=setf(t,'status','대기');t=setf(t,'no_reclaim',field(t,'claimed_by'));t=setf(t,'claimed_by','')
 dst=WAIT/f.name
 if not dst.exists():f.write_text(t,encoding='utf-8');__import__('queue_transition').move_and_mirror(f,dst);print('hermes_fake_done_returned',tid(f.name))
# 1) 진행중/완료와 같은 번호의 대기 복사본 격리 (261217-SL06: 대표 티켓 기록 + 자식 재연결)
import sys as _sq0, os as _oq0
_sq0.path.insert(0, _oq0.path.dirname(_oq0.path.abspath(__file__)))
import queue_gate_helpers as _qgh0
# 261220-927: 번호만 같고 제목이 다르면 사본이 아니라 번호 충돌이다(구조909가 음악909 완료 때문에 숨은 실사례).
# 제목까지 같은 사본만 격리하고, 제목 다른 충돌은 대기에 남겨 눈에 보이게 알린다.
def _norm_title(_t):return re.sub(r'\s+','',field(_t,'title')).strip('\"')
_wait_files=list(WAIT.glob('*.md'));_wait_tids={tid(f.name) for f in _wait_files if tid(f.name)}
active_titles={}
for _p in list(DOING.glob('*/*.md'))+list(DONE.rglob('*.md')):
 _ptid=tid(_p.name)
 if _ptid and _ptid in _wait_tids:active_titles.setdefault(_ptid,set()).add(_norm_title(txt(_p)[:3000]))
for f in _wait_files:
 _ftid=tid(f.name)
 if _ftid and _ftid in active_titles:
  if _norm_title(txt(f)[:3000]) not in active_titles[_ftid]:
   print('number_collision_kept_waiting',_ftid,f.name);continue
  _res=_qgh0.isolate_duplicate_ticket(f,DUP,rep_id=_ftid,reason='진행중/완료와 같은 번호·같은 제목 대기 사본 격리',root=Q)
  if _res.get('moved'):print('duplicate_isolated',_ftid,'rep',_res.get('rep_id'))
# 2) 옛 이름과 바쁜/휴먼/총괄 담당 고정 해제
busy={p.parent.name for p in DOING.glob('*/*.md')}
for f in WAIT.glob('*.md'):
 t=txt(f);own=field(t,'owner');new=t
 if own=='cue':new=setf(new,'owner','queing');own='queing'
 if own in busy or own in ('pickle','pickle_2','muse','muse_2'):
  # 총괄 담당은 대기 10개 이상일 때만 보조이므로 평소 any로 연다
  if own in ('muse','muse_2') and len(list(WAIT.glob('*.md')))>=10:pass
  else:new=setf(new,'owner','any')
 if new!=t:f.write_text(new,encoding='utf-8');print('owner_opened',tid(f.name),own)
# 3) 한 사람 두 티켓 이상이면 오래된 것부터 대기로
by={}
for p in DOING.glob('*/*.md'):by.setdefault(p.parent.name,[]).append(p)
for w,files in by.items():
 if len(files)<=1:continue
 for f in sorted(files,key=lambda x:x.stat().st_mtime)[:-1]:
  t=setf(txt(f),'owner','any');t=setf(t,'status','대기');t=setf(t,'no_reclaim',w);t=setf(t,'claimed_by','');t=setf(t,'claimed_at','')
  dst=WAIT/f.name
  if not dst.exists():f.write_text(t,encoding='utf-8');__import__('queue_transition').move_and_mirror(f,dst);print('excess_released',tid(f.name),w)
# 4) 무기록 진행중 회수 (2026-12-16 keyring_3_2 수리: 10분 맹목 회수 → 활동 기준 30분)
#    예전엔 파일 mtime만 보고 10분 넘으면 회수했다. worker_status 가 working 이어도,
#    진행 기록 이벤트를 남겼어도, claimed_at 이 10분 전이라도 그대로 뺏어 갔다
#    (261216-196·261216-43: 완료 직전에 다른 일꾼에게 넘어감). 정본 규칙은
#    queue_gate_helpers.reap_stale(30분 + 활동 확인)이고 이 파일의 10분 규칙은 그와 어긋났다.
#    여기서는 ① claimed_at/assigned_at 30분 유예 ② 파일 mtime·담당자 진행 기록 이벤트·
#    worker_status 중 가장 활발한 시각 ③ long_running/blocked/wait_human 제외 를 지키고,
#    기준은 30분(REAP_TTL_SEC)으로 맞춘다.
now=time.time()
_Grace=30*60
_Stale=30*60
# 담당자가 직접 남긴 진행 기록(events.jsonl 끝 512KB)
_ev=[]
try:
 _ep='/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl'
 with open(_ep,'rb') as _fh:
  _fh.seek(0,2); _sz=_fh.tell(); _fh.seek(max(0,_sz-512*1024))
  import json as _json
  for _ln in _fh.read().decode('utf-8','replace').splitlines():
   try: _e=_json.loads(_ln)
   except Exception: continue
   if str(_e.get('status') or '').lower() not in ('doing','running','claim'): continue
   try:
    from datetime import datetime as _dt
    _ev.append((str(_e.get('source') or ''), str(_e.get('task') or ''), _dt.fromisoformat(str(_e.get('ts') or '').replace('Z','+00:00')).timestamp()))
   except Exception: continue
except Exception as _io_exc:
 print(f"[io_warn] {_io_exc}", file=sys.stderr)
for f in list(DOING.glob('*/*.md')):
 w=f.parent.name;t=txt(f)
 if field(t,'work_done_at'):continue
 if field(t,'wait_human')=='yes':continue
 if field(t,'blocked_reason'):continue
 if re.search(r'(?mi)^(long_running|long_task|no_reap):\s*"?true',t):continue
 _last=f.stat().st_mtime
 _tid=tid(f.name) or field(t,'id')
 for _k in ('claimed_at','assigned_at'):
  _v=field(t,_k)
  if not _v: continue
  try:
   from datetime import datetime as _dt
   _d=_dt.fromisoformat(_v.replace('Z','+00:00'))
   if _d.tzinfo is None: _d=_d.replace(tzinfo=_dt.now().astimezone().tzinfo)
   _last=max(_last,_d.timestamp())
  except Exception: pass
 for _src,_task,_ts in _ev:
  if _src==w and _tid and _tid in _task: _last=max(_last,_ts)
 # worker_status 가 working/busy 면 회수하지 않는다
 try:
  import json as _j2
  _ws=_j2.load(open('/home/fred9303/.hermes/worker_status/%s.json'%w,encoding='utf-8'))
  if str(_ws.get('status') or '').lower() in ('working','busy'): continue
 except Exception as _io_exc:
  if not isinstance(_io_exc, FileNotFoundError):
   print(f"[io_warn] {_io_exc}", file=sys.stderr)
 # 261217-65: 판정은 queue_gate_helpers.reclaim_decision 한 곳(임대 lease_until 우선).
 import sys as _sq, os as _oq
 _sq.path.insert(0, _oq.path.dirname(_oq.path.abspath(__file__)))
 import queue_gate_helpers as _qgh
 _state,_exp,_qats=_qgh.reclaim_decision(t,_last,_Stale,now)
 if _state=='alive': continue
 if _state=='wait': continue
 if _state=='ask':
  if not _qgh._reclaim_ask_dedupe_allow(str(_tid or f.stem), now, _qgh._ASK_GRACE): continue
  from datetime import datetime as _dtq
  _ask_mt=f.stat().st_mtime   # 제안 132: 쓰면서 바뀐 mtime 되돌리기
  t=setf(t,'reclaim_asked_at', _dtq.now().astimezone().replace(microsecond=0).isoformat())
  f.write_text(t,encoding='utf-8')
  try:
   import os as _os; _os.utime(f,(time.time(),_ask_mt))
  except Exception: pass
  print('reclaim_asked',tid(f.name),w)
  continue
 _rf=_qgh.reclaim_working_files()
 t=setf(t,'owner','any');t=setf(t,'status','대기');t=setf(t,'no_reclaim',w);t=setf(t,'reclaim_asked_at','');t=setf(t,'lease_until','');t=setf(t,'claimed_by','');t=setf(t,'claimed_at','')
 dst=WAIT/f.name
 if not dst.exists():
  with open(f,'a',encoding='utf-8') as _ap:
   _ap.write('\n- 261217-65 회수: 진행중이던 흔적(.bak 최근): %s\n' % (', '.join(_rf) if _rf else '없음'))
  f.write_text(t,encoding='utf-8');__import__('queue_transition').move_and_mirror(f,dst);print('stale_released',tid(f.name),w)

# 5) 개선3 시작 확인: 확정 배정·선점 뒤 첫 기록이 없으면 재배정 후보.
#    - 휴먼 판정인데 티켓을 들고 있으면 기다리지 않고 대기로 돌린다.
#    - 그 외에는 선점 20분 뒤에도 본인 첫 기록(진행 알림·티켓 기록 줄)이 없고
#      담당자 자체도 최근 활동이 없으면 대기로 돌려 다른 빈손이 가져가게 한다.
#    - 최근 활동 중인 담당자는 기록이 늦어도 뺏지 않는다(후보로만 찍는다).
try:
 import sys as _s5, os as _o5
 _s5.path.insert(0,'/home/fred9303/.hermes/scripts')
 import worker_verdict as _wv5
 _ev5=[]
 _missing_ev5=[]
 _notify_ev5=[]
 try:
  with open('/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl','rb') as _fh:
   _fh.seek(0,2); _sz=_fh.tell(); _fh.seek(max(0,_sz-512*1024))
   for _ln in _fh.read().decode('utf-8','replace').splitlines():
    try: _e=json.loads(_ln)
    except Exception: continue
    _txt=str(_e.get('task') or '')+' '+str(_e.get('summary') or '')
    try:
     from datetime import datetime as _dt5
     _ets=_dt5.fromisoformat(str(_e.get('ts') or '').replace('Z','+00:00')).timestamp()
    except Exception: continue
    if any(k in _txt for k in ('배정 불확실','파일 이동 누락','해당 파일 없음','파일이 없','handoff_missing')):
     _missing_ev5.append((str(_e.get('to') or ''),str(_e.get('source') or ''),_txt,_ets))
    if '직접 넘겼습니다' in _txt or '확정 배정' in _txt:
     _notify_ev5.append((str(_e.get('to') or ''),_txt,_ets))
    if any(k in _txt for k in ('선점:','스스로 가져감','이동 완료')): continue
    if str(_e.get('status') or '').lower() not in ('doing','running','done','complete','completed','info'): continue
    _ev5.append((str(_e.get('source') or ''),_txt,_ets))
 except Exception as _io_exc:
  print(f"[io_warn] {_io_exc}", file=sys.stderr)
 for f in list(DOING.glob('*/*.md')):
  w=f.parent.name; t=txt(f)
  if field(t,'work_done_at') or field(t,'wait_human')=='yes' or field(t,'blocked_reason'): continue
  if re.search(r'(?mi)^(long_running|long_task|no_reap):\s*"?true',t): continue
  _claim=0
  for _k in ('claimed_at','assigned_at'):
   _v=field(t,_k)
   if not _v: continue
   try:
    from datetime import datetime as _dt5
    _d=_dt5.fromisoformat(_v.replace('Z','+00:00'))
    if _d.tzinfo is None: _d=_d.replace(tzinfo=_dt5.now().astimezone().tzinfo)
    _claim=max(_claim,_d.timestamp())
   except Exception: pass
  if not _claim: continue
  _tid=tid(f.name) or field(t,'id')
  # 제안 859: 배정 시각이 아니라 '통보 시각'부터 무기록을 센다(통보가 늦으면 그만큼 유예).
  _ref=_claim
  try:
   _nts=[_ts for _to,_ntxt,_ts in _notify_ev5 if _to==w and _tid and _tid in _ntxt]
   if _nts: _ref=max(_claim,max(_nts))
  except Exception: pass
  _first=any(_src==w and _tid and _tid in _task and _ts>_ref for _src,_task,_ts in _ev5)
  if not _first:
   for _line in t.splitlines():
    if w in _line and any(k in _line for k in ('진행','완료','확인','기록')) and not any(k in _line for k in ('가져감','선점','비서','사전 조사')):
     _m=re.search(r'(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2})',_line)
     if _m:
      try:
       from datetime import datetime as _dt5
       if _dt5.fromisoformat(_m.group(1).replace(' ','T')+'+09:00').timestamp()>_ref+120: _first=True; break
      except Exception: pass
  if _first: continue
  # 제안 802 C: 확정 배정 시각에 담당 폴더에 파일이 없었던 기록이 있거나 파일 도착이 2분 넘게 늦었으면 무기록 회수에서 제외
  _missing_rec = any(
   (w in (_to, _src)) and ((_tid and _tid in _mtxt) or (f.name in _mtxt)) and _mts >= _claim - 60
   for _to, _src, _mtxt, _mts in _missing_ev5
  )
  _late_land = False
  try:
   _late_land = f.stat().st_ctime > _claim + 120
  except OSError:
   pass
  if _missing_rec or _late_land or any(k in t for k in ('배정 불확실','파일 이동 누락')):
   print('start_check_skip_missing_file', _tid, w)
   continue
  try: _verdict=_wv5.judge(w).get('state')
  except Exception: _verdict=''
  _age_min=(time.time()-_ref)/60
  if _verdict=='working':
   if _age_min>=10: print('start_candidate_active',_tid,w,int(_age_min))
   continue
  # 제안 859: 감독관 확정 배정은 통보가 늦게 닿으므로 유예를 30분으로 늘린다.
  _grace_min = 30 if (str(field(t,'assigned_by') or '').strip()=='supervisor' or str(field(t,'assigned_at') or '').strip()) else 20
  if _verdict!='human' and _age_min<_grace_min: continue
  _why='휴먼 판정인데 티켓 보유' if _verdict=='human' else '확정 뒤 %d분 첫 기록 없음'%int(_age_min)
  t2=setf(t,'owner','any');t2=setf(t2,'status','대기')
  if _ref-_claim<=120: t2=setf(t2,'no_reclaim',w)  # 제안 859: 통보가 늦었으면 재선점 잠금을 붙이지 않는다
  t2=setf(t2,'lease_until','');t2=setf(t2,'claimed_by','');t2=setf(t2,'claimed_at','')
  from datetime import datetime as _dt5
  t2=setf(t2,'start_no_record_at',_dt5.now().astimezone().replace(microsecond=0).isoformat())
  t2+='\n- 개선3 시작 확인: %s → 재배정 후보로 대기로 돌림 (담당 %s)\n'%(_why,w)
  dst=WAIT/f.name
  if not dst.exists():
   f.write_text(t2,encoding='utf-8');__import__('queue_transition').move_and_mirror(f,dst);print('start_no_record_released',_tid,w,_why)
except Exception as _e5:
 print('start_check_err',str(_e5)[:80])
# 5) 261217-SL06 재발 방지: 보류_중복정리를 가리키는 죽은 depends_on 대표 티켓 자동 교체
try:
 _dl=_qgh0.relink_children_from_duplicate(Q)
 if _dl.get('relinked'):print('dup_relinked',len(_dl['relinked']),','.join(_dl['relinked'][:5]))
 if _dl.get('no_rep'):print('dead_dep_no_rep',len(_dl['no_rep']),','.join(_dl['no_rep'][:5]))
except Exception as _e5:
 print('dup_relink_err',_e5)
# 6) 261217-SL06: 공유/앱별_프로젝트/*/00_분류.md 및 00_입구.md 숫자 자동 갱신
try:
 _ac=_qgh0.refresh_app_project_counts(Q)
 if _ac.get('updated'):print('app_counts_updated',','.join(_ac['updated']))
except Exception as _e6:
 print('app_counts_err',_e6)
print('integrity_done waiting',len(list(WAIT.glob('*.md'))),'doing',len(list(DOING.glob('*/*.md'))))

