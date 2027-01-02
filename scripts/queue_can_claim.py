#!/usr/bin/env python3
"""can_claim 하나: list 표시와 claim 판정이 공유할 순수 판정(AA044).
queue_board 통합 전 독립 모듈. 이유코드를 반환해 오차단을 보이게 한다."""
import os
from datetime import datetime
BLOCKED_FOLDERS={"보류","제안함","취소","완료","아카이브"}
# 261229 canon355_s2 R-05: 신규 claim 시 수정 대상(target_file/files) 공란 차단 · 조사 전용 nonwrite는 명시 허용
# 롤백(1초): CLAIM_TARGET_REQUIRED_V1=0 → 예전 판정 그대로(이유코드 없음)
CLAIM_TARGET_REQUIRED_FLAG="CLAIM_TARGET_REQUIRED_V1"
_TARGET_PLACEHOLDERS={"auto","none","null","-","없음","미정","미확인","해당없음","n/a","na"}
def _claim_target_required_on():
 return os.environ.get(CLAIM_TARGET_REQUIRED_FLAG,"1").strip().lower() not in ("0","false","off","no")
def _nonwrite_allowed(meta):
 return any(_truth(meta.get(k,"")) for k in ("nonwrite","non_write","readonly"))
def _has_real_target(values):
 for x in values:
  if str(x).strip().strip('"').strip("'").lower() not in _TARGET_PLACEHOLDERS:
   return True
 return False
def _truth(v): return str(v).strip().lower() in {"true","1","yes","y"}
def _items(v):
 if v is None: return []
 if isinstance(v,(list,tuple,set)): return [str(x).strip() for x in v if str(x).strip()]
 return [x.strip() for x in str(v).replace(";",",").split(",") if x.strip()]
def _file_norm_on():
 return os.environ.get("CAN_CLAIM_FILE_NORM_V1","1").strip().lower() not in ("0","false","off","no")
def _files_conflict(files,busy):
 # 270102: 맨이름(auto_assign.py)과 전체경로(.../scripts/auto_assign.py)는 같은 파일이다.
 # 한쪽이 맨이름이면 basename 일치, 양쪽 경로면 접미 경로 일치까지만 충돌로 본다
 # (다른 폴더의 동명 파일은 충돌 아님). 롤백 CAN_CLAIM_FILE_NORM_V1=0
 fs=[str(x).strip().strip('"').strip("'") for x in files if str(x).strip()]
 bs=[str(x).strip().strip('"').strip("'") for x in busy if str(x).strip()]
 if not _file_norm_on():
  return bool(set(fs)&set(bs))
 for a in fs:
  for b in bs:
   if a==b: return True
   if "/" not in a and b.rsplit("/",1)[-1]==a: return True
   if "/" not in b and a.rsplit("/",1)[-1]==b: return True
   if "/" in a and "/" in b and (a.endswith("/"+b) or b.endswith("/"+a)): return True
 return False
def _prereq_deps(meta):
 # prereq: "depends_on:ID|pending:ID" 형식도 의존으로 읽는다 (depends_on 필드만 보던 구멍)
 if not _file_norm_on(): return []
 out=[]
 for part in str(meta.get("prereq","") or "").replace(";",",").split(","):
  for seg in part.split("|"):
   seg=seg.strip()
   for pre in ("depends_on:","pending:"):
    if seg.startswith(pre) and seg[len(pre):].strip() not in ("","none"):
     out.append(seg[len(pre):].strip())
 return out
def can_claim(meta,folder,who,now=None,done_ids=(),busy_files=(),active_ids=(),body=None):
 # 261220-1433: 깨진 메타·시간대·목록 입력을 죽지 않고 이유코드로 판정
 if not isinstance(meta,dict): return {"ok":False,"reasons":["meta_invalid"]}
 now=now or datetime.now()
 if getattr(now,"tzinfo",None) is not None: now=now.replace(tzinfo=None)
 who=str(who or ""); reasons=[]
 if folder in BLOCKED_FOLDERS: reasons.append("blocked_folder")
 if folder!="대기": reasons.append("not_waiting")
 if not _truth(meta.get("ready","true")):
  # 261225: 사유(not_ready_reason·depends_on·status:split 및 다른 차단 필드)가 전혀 없는 고아 ready:false는 차단 사유로 보지 않는다
  _rv=str(meta.get("ready","") or "").strip().lower()
  _legit=_rv not in ("false","0","no","n")
  if _rv in ("false","0","no","n"):
   _deps=_items(meta.get("depends_on",""))
   _other=any(str(meta.get(k,"") or "").strip().strip('"') not in ("","[]","none","null") for k in ("blocked_reason","hold_reason","gate_reason","hq_hold","blocked_by","decision_owner","resume_after","fail_reason"))
   _legit=(bool(str(meta.get("not_ready_reason","") or "").strip()) or bool(_deps)
    or str(meta.get("status","") or "").strip().lower()=="split" or _other
    or str(meta.get("wait_human","")).strip().lower() in ("1","true","yes","y")
    or str(meta.get("no_reclaim","")).strip().strip('"').lower() not in ("","0","false","no","n"))
  if _legit: reasons.append("not_ready")
 deps=_items(meta.get("depends_on",""))+_prereq_deps(meta)
 if any(d not in set(_items(done_ids)) for d in deps): reasons.append("dependency_unmet")
 if _truth(meta.get("is_parent","")) or str(meta.get("stage","")) in {"총괄","부모","대표"}: reasons.append("parent_ticket")
 resume=str(meta.get("resume_after") or meta.get("resume_date") or "").strip()
 if resume:
  try:
   _r=datetime.fromisoformat(resume.replace("Z","+00:00")).replace(tzinfo=None)
   if _r>now: reasons.append("resume_future")
  except ValueError: reasons.append("resume_invalid")
 owner=str(meta.get("owner") or "any")
 if owner not in {"any",who}: reasons.append("owner_mismatch")
 if str(meta.get("decision_owner") or "") and _truth(meta.get("decision_waiting","")): reasons.append("decision_waiting")
 lease=str(meta.get("lease_until") or "").strip().strip('"')
 _lease_owner=str(meta.get("leased_by") or meta.get("claimed_by") or meta.get("lease_token") or "").strip().strip('"')
 _released=bool(str(meta.get("released_at") or "").strip().strip('"'))
 if lease and _lease_owner and not _released:
  try:
   if datetime.fromisoformat(lease.replace("Z","+00:00")).replace(tzinfo=None)>now: reasons.append("lease_active")
  except ValueError: reasons.append("lease_invalid")
 files=set(_items(meta.get("files") or meta.get("target_file") or ""))
 if _claim_target_required_on() and not _nonwrite_allowed(meta):
  _tf=_items(meta.get("target_file") or "")+_items(meta.get("files") or "")
  if not _has_real_target(_tf): reasons.append("target_file_missing")
 if len(files)>=3: reasons.append("too_many_targets")
 if body is not None and len(str(body).strip())<20: reasons.append("spec_missing")
 if _files_conflict(files,_items(busy_files)): reasons.append("same_file_busy")
 if str(meta.get("id") or "") in set(_items(active_ids)): reasons.append("duplicate_active")
 return {"ok":not reasons,"reasons":reasons}
def _parse_ticket(path):
    import pathlib as _pl2
    text=_pl2.Path(path).read_text(encoding="utf-8",errors="ignore")
    meta,body={},text
    if text.startswith("---"):
        parts=text.split("---",2)
        if len(parts)>=3:
            for line in parts[1].splitlines():
                if ":" in line and not line.strip().startswith("#"):
                    k,v=line.split(":",1); meta[k.strip()]=v.strip().strip('"').strip("'")
            body=parts[2]
            # 270101 muse_4 (261231-786 check2): auto_r80 stub frontmatter 뒤에 실제 blocked_reason/2차 frontmatter가
            # 본문 머리에 붙은 티켓은 첫 블록만 읽으면 ready:false가 고아로 보여 거짓 ok가 된다.
            # 본문 앞부분의 blocked_reason만 보충해 not_ready 판정이 실제 차단 사유를 보게 한다.
            # 롤백(1초): CAN_CLAIM_DOUBLE_FM_V1=0
            if os.environ.get("CAN_CLAIM_DOUBLE_FM_V1","1").strip().lower() not in ("0","false","off","no") and not str(meta.get("blocked_reason","") or "").strip():
                for _line in body.splitlines()[:40]:
                    _s=_line.strip()
                    if _s.startswith("blocked_reason:"):
                        meta["blocked_reason"]=_s.split(":",1)[1].strip().strip(chr(34)).strip(chr(39))
                        break
                    if _s and not _s.startswith("---") and ":" not in _s:
                        break
    return meta,body

def check_file(path,who,root=None):
    """list 표시와 claim 판정이 함께 쓰는 단일 입구 (261220-1097).
    티켓 파일 하나로 폴더·본문·진행중 중복·같은 파일 점유를 읽어 이유코드를 돌려준다."""
    import pathlib as _pl
    path=_pl.Path(path); meta,body=_parse_ticket(path)
    folder=path.parent.parent.name if path.parent.parent.name=="진행중" else path.parent.name
    if path.parent.parent.name=="진행중": folder="진행중"
    active_ids,busy_files=set(),set()
    root=_pl.Path(root).resolve() if root else None  # 270103: 상대경로 root 도 절대경로로 맞춘다(스캔·관문 공통)
    if root and (root/"진행중").is_dir():
        for f in (root/"진행중").rglob("*.md"):
            if ".bak" in f.name or f.resolve()==path.resolve(): continue
            m,_=_parse_ticket(f)
            if m.get("id"): active_ids.add(m["id"])
            for x in str(m.get("files") or m.get("target_file") or "").replace(";",",").split(","):
                if x.strip(): busy_files.add(x.strip())
    done_ids=set()
    if root and (root/"완료").is_dir():
        for f in (root/"완료").rglob("*.md"):
            if ".bak" in f.name: continue
            m,_=_parse_ticket(f)
            if m.get("id"): done_ids.add(m["id"])
    result=can_claim(meta,folder,who,done_ids=done_ids,busy_files=busy_files,active_ids=active_ids,body=body)
    # 270101 (261231-790): check 와 claim 판정 단일화 —
    #   root 가 있으면 실제 선점 관문(queue_board._claim_gate_block)을 정본으로 같이 본다
    #   (목록 표시 claim_meta_display 와 claim 입구가 이미 이 관문을 공유).
    #   root 를 인자로 안 주면 티켓 경로에서 큐 루트를 찾는다(대기/<t>.md → <root>, 진행중/<w>/<t>.md → <root>).
    #   롤백(1초): CHECK_VIA_CLAIM_GATE_V1=0 → 예전 can_claim 단독 판정.
    try:
        _gate_root = _pl.Path(root).resolve() if root else None  # 270103: 상대경로 root 면 (root/"대기") in parents 가 거짓이라 관문이 통째로 건너뛰어졌다
        if _gate_root is None:
            _up1 = path.resolve().parent
            if _up1.name in ("대기", "보조"):
                _gate_root = _up1.parent
            elif _up1.parent.name in ("대기", "보조"):
                _gate_root = _up1.parent.parent
        _in_wait = bool(_gate_root is not None and (_gate_root / "대기") in path.resolve().parents)
        if (_in_wait and os.environ.get("CHECK_VIA_CLAIM_GATE_V1", "1").strip() != "0"):
            import sys as _sys_g
            _sd = os.path.dirname(os.path.abspath(__file__))
            if _sd not in _sys_g.path:
                _sys_g.path.insert(0, _sd)
            import queue_board as _qb_g
            _blk = _qb_g._claim_gate_block(meta, _gate_root, body=body, who=who)
            result["claim_block"] = str(_blk)[:200] if _blk else ""
            if _blk:
                result["ok"] = False
                if "claim_gate_blocked" not in result["reasons"]:
                    result["reasons"].append("claim_gate_blocked")
            else:
                # 270102: 관문이 비었다고 can_claim 구조 사유까지 지우지 않는다.
                # 관문은 같은 파일 점유·진행중 중복을 보지 않아, 지우면
                # 270101-373처럼 충돌 티켓이 선점 가능으로 표시된다.
                _keep = [r for r in result.get("reasons", [])
                         if r in ("same_file_busy", "duplicate_active", "dependency_unmet")]
                if _file_norm_on() and _keep:
                    result["ok"] = False
                    result["reasons"] = _keep
                else:
                    result["ok"] = True
                    result["reasons"] = []
    except Exception as _exc:
        result["claim_gate_error"] = "%s: %s" % (type(_exc).__name__, str(_exc)[:120])
    # 2027-01-01 22시 실측: can_claim ok 인데 실제 claim 이 LANE_HEAVY_HOLD 로 막힘(261230-240).
    #   차선 판정도 claim 입구(qb_claim._lane_gate_block)와 같은 lane_cap 정본으로 본다.
    #   롤백(1초): CAN_CLAIM_LANE_GATE_V1=0
    try:
        if (result.get("ok") and _in_wait
                and os.environ.get("CAN_CLAIM_LANE_GATE_V1", "1").strip() != "0"
                and os.environ.get("TWO_LANE_CLAIM_GATE_V1", "1") != "0"):
            import lane_cap as _lc
            if _lc.two_lane_enabled():
                _rh = _lc.heavy_running_count(qroot=str(_gate_root))
                _m = dict(meta); _m.setdefault("_body", str(body or "")[:800])
                _v = _lc.claim_lane_gate(_m, running_heavy=_rh)
                if _v.get("lane") == "heavy" and not _v.get("allow"):
                    result["ok"] = False
                    result["reasons"] = ["lane_heavy_hold"]
                    result["claim_block"] = ("LANE_HEAVY_HOLD: 중량 차선 여유 없음(heavy_cap %s · 진행 heavy %s · %s) — 급행 먼저, 압박 내려가면 다시 선점하세요" % (_v.get("heavy_cap"), _rh, _v.get("reason")))[:200]
    except Exception as _exc:
        result["lane_gate_error"] = "%s: %s" % (type(_exc).__name__, str(_exc)[:120])
    result.update({"id":meta.get("id",""),"folder":folder,"who":who})
    return result


def selftest():
 _old_env=os.environ.get(CLAIM_TARGET_REQUIRED_FLAG)
 os.environ[CLAIM_TARGET_REQUIRED_FLAG]="1"
 base={"id":"T1","ready":"true","owner":"any","target_file":"a.py"}
 cases=[(can_claim(base,"대기","muse_3")["ok"],True),(can_claim(base,"보류","muse_3")["ok"],False),
 (can_claim({**base,"depends_on":"X"},"대기","muse_3")["reasons"],["dependency_unmet"]),
 (can_claim({**base,"stage":"총괄"},"대기","muse_3")["ok"],False),
 (can_claim({**base,"files":"a.py"},"대기","muse_3",busy_files={"a.py"})["ok"],False),
 (can_claim({**base,"lease_until":"2999-01-01T00:00:00","leased_by":"other"},"대기","muse_3")["ok"],False),
 (can_claim({**base,"lease_until":"2999-01-01T00:00:00"},"대기","muse_3")["ok"],True),  # 261229 ghost lease: 주인 없는 lease_until은 차단 아님
 (can_claim({**base,"lease_until":"2999-01-01T00:00:00","leased_by":"other","released_at":"2026-12-29T00:00:00"},"대기","muse_3")["ok"],True),  # 반납(released_at)된 lease는 차단 아님
 (can_claim({**base,"target_file":"a.py,b.py,c.py"},"대기","muse_3")["reasons"],["too_many_targets"]),
 (can_claim(base,"대기","muse_3",body="")["reasons"],["spec_missing"]),
 (can_claim(base,"대기","muse_3",body="목적과 완료 기준이 적힌 본문 명세입니다")["ok"],True),
 (can_claim({**base,"resume_after":"2999-01-01 13:10"},"대기","muse_3")["reasons"],["resume_future"]),
 (can_claim({**base,"ready":"false"},"대기","muse_3")["ok"],True),
 (can_claim({**base,"ready":"false","not_ready_reason":"선행 필요"},"대기","muse_3")["reasons"],["not_ready"]),
 (can_claim({**base,"ready":"false","status":"split"},"대기","muse_3")["reasons"],["not_ready"]),
 # 261229 R-05: target_file 공란 차단(CLAIM_TARGET_REQUIRED_V1 기본 1 · =0 롤백) + 조사 전용 nonwrite/readonly 명시 허용
 (can_claim({"id":"T2","ready":"true","owner":"any"},"대기","muse_3")["reasons"],["target_file_missing"]),
 (can_claim({"id":"T2","ready":"true","owner":"any","files":"auto"},"대기","muse_3")["reasons"],["target_file_missing"]),
 (can_claim({"id":"T2","ready":"true","owner":"any","nonwrite":"true"},"대기","muse_3")["ok"],True),
 (can_claim({"id":"T2","ready":"true","owner":"any","readonly":"true"},"대기","muse_3")["ok"],True),
 (can_claim({"id":"T2","ready":"true","owner":"any","target_file":"a.py"},"대기","muse_3")["ok"],True)]
 cases.append((can_claim({**base,"files":"auto_assign.py"},"대기","muse_3",busy_files={"/x/scripts/auto_assign.py"})["reasons"],["same_file_busy"]))  # 맨이름 vs 전체경로
 cases.append((can_claim({**base,"files":"a/tool.py"},"대기","muse_3",busy_files={"b/tool.py"})["ok"],True))  # 다른 폴더 동명 파일은 충돌 아님
 cases.append((can_claim({**base,"prereq":"depends_on:X|pending:X"},"대기","muse_3")["reasons"],["dependency_unmet"]))  # prereq 의존
 cases.append((can_claim({**base,"prereq":"depends_on:X|pending:X"},"대기","muse_3",done_ids={"X"})["ok"],True))
 cases.append((can_claim({"id":"T2","ready":"true","owner":"any"},"대기","muse_3")["ok"],False))  # 기본 ON: 공란 차단
 os.environ[CLAIM_TARGET_REQUIRED_FLAG]="0"
 cases.append((can_claim({"id":"T2","ready":"true","owner":"any"},"대기","muse_3")["ok"],True))   # ENV=0 롤백
 cases.append((can_claim({"id":"T2","ready":"true","owner":"any","files":"auto"},"대기","muse_3")["ok"],True))
 os.environ.pop(CLAIM_TARGET_REQUIRED_FLAG,None)
 if _old_env is not None: os.environ[CLAIM_TARGET_REQUIRED_FLAG]=_old_env
 assert all(a==b for a,b in cases),cases; print("can_claim selftest %d/%d"%(len(cases),len(cases)))
if __name__=="__main__":
 import sys,json,argparse
 _args=sys.argv[1:]
 if _args in ([],["-h"],["--help"]):
  print("usage: queue_can_claim.py [--selftest] | check <티켓파일> --who <이름> [--root <큐루트>]")
 elif _args==["--selftest"]: selftest()
 elif _args and _args[0]=="check":
  ap=argparse.ArgumentParser(prog="queue_can_claim.py check")
  ap.add_argument("ticket"); ap.add_argument("--who",required=True); ap.add_argument("--root",default="")
  a=ap.parse_args(_args[1:])
  try:
   r=check_file(a.ticket,a.who,a.root or None)
  except Exception as exc:
   print(json.dumps({"ok":False,"reasons":["check_error"],"error":f"{type(exc).__name__}: {exc}"},ensure_ascii=False)); sys.exit(1)
  print(json.dumps(r,ensure_ascii=False)); sys.exit(0 if r["ok"] else 1)
 else:
  print("usage: queue_can_claim.py [--selftest] | check <티켓파일> --who <이름> [--root <큐루트>]"); sys.exit(2)
