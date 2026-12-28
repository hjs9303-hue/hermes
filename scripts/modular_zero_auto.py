#!/usr/bin/env python3
"""모듈 무토큰 자동조립·검수 (파일마다 감지).
- 각 앱 *_src/ 아래 파일 하나하나의 지문(sha256)을 상태파일에 기록한다.
- 조각만 바뀌고 라이브는 그대로면 build --write 로 자동 조립하고 재검수한다.
- 라이브만 바뀌면(직접수정) 덮지 않고 어긋남으로 실패 보고한다.
- 둘 다 바뀌면 충돌로 멈춘다. 기준선이 없으면 덮지 않는다.
실행: cron 5분(단순화B 매분에서 완화, 무토큰 러너 10분과 병행). 수동: modular_zero_auto.py [--app collab] [--check-only] [--init]
"""
import argparse, fcntl, hashlib, json, os, pathlib, random, subprocess, sys, time
HOME=pathlib.Path.home(); D=HOME/".hermes/services/runtime/dashboard"
STATE=HOME/".hermes/modular_zero_state.json"; STATUS=HOME/".hermes/modular_zero_status.json"
LOG=HOME/".hermes/logs/modular_zero_auto.log"; LOCK=HOME/".hermes/modular_zero.lock"
CLAIMS=HOME/".hermes/modular_fragment_claims.json"
ROLLBACK=HOME/".hermes/modular_rollback"
DEDUP_STATE=HOME/".hermes/state/modular_zero_auto_alert_dedup.json"
APPS={
 "music":("music.html","build.py"),
 "collab":("collab.html","build.py"),"index":("index.html","build.py"),
 "shift":("shift.html","build.py"),"invest":("invest.html","build.py"),
 "invest_library":("invest_library.html","build.py"),"health":("health.html","build.py"),
 "news":("news-feed.js","build.py"),"work":("work-app/index.html","build.py"),
 "aptech":("aptech.html","build.py"),"life":("life.html","build_life.py"),
 "deck":("deck.html","build.py"),
}
# 261228: 공부앱은 /study-v2/ 로 이전돼 study.html 이 548B 리다이렉트가 됐다.
#   옛 study_src 조립본(1.75MB)과 영원히 어긋나 "라이브직접수정어긋남" rc=1 이 반복됐다 → 감시 대상에서 제외.
#   되돌리기: MODULAR_ZERO_RETIRE_STUDY_V1=0 이면 옛 study 감시를 되살린다.
RETIRED_APPS={"study":"study-v2 전환(study.html→/study-v2/ 리다이렉트)"}
if os.environ.get("MODULAR_ZERO_RETIRE_STUDY_V1","1").strip()=="0":
 RETIRED_APPS={}
 APPS["study"]=("study.html","build.py")
SKIP_DIRS={"dist","backups","__pycache__",".release_locks","_legacy_parts_20261218"}
BACKOFF_ENABLED=os.environ.get("MODULAR_ZERO_BACKOFF","1")!="0"
BACKOFF_SEC=(60,600,3600)
def backoff_delay(count):
    return BACKOFF_SEC[min(max(count,1),len(BACKOFF_SEC))-1]
def fail_record(prev,key,action):
    old=(prev or {}).get("_fail",{})
    count=old.get("count",0)+1 if old.get("key")==key else 1
    now=time.time(); delay=backoff_delay(count)
    return {"key":key,"count":count,"at_ts":now,"next_ts":now+delay,"delay_sec":delay,"action":action}
def fail_waiting(prev,key):
    if not BACKOFF_ENABLED: return False
    f=(prev or {}).get("_fail",{})
    return f.get("key")==key and time.time()<f.get("next_ts",0)
def sha(b): return hashlib.sha256(b).hexdigest()
def fingerprints(src):
    out={}
    for p in sorted(src.rglob("*")):
        if not p.is_file(): continue
        rel=p.relative_to(src)
        if any(part in SKIP_DIRS for part in rel.parts): continue
        if p.name=="zero_auto.py" or ".bak" in p.name or p.name.endswith((".pyc",".prev")): continue
        try: out[str(rel)]=sha(p.read_bytes())
        except OSError: pass
    return out
def custom_assembled(app):
    src=D/f"{app}_src"
    if app=="life":
        order=["00-core.js","10-home.js","20-schedule.js","30-nav.js","40-home-manage.js","50-money.js","60-yuju.js"]
        body="\n\n".join((src/"modules"/n).read_text(encoding="utf-8") for n in order)
        return (src/"template.html").read_text(encoding="utf-8").replace("/* @@LIFE-BODY@@ */",body,1).encode()
    if app=="deck":
        head=(src/"01_head_open.html").read_text(encoding="utf-8"); css=(src/"02_styles.css").read_text(encoding="utf-8")
        mid=(src/"03_head_close.html").read_text(encoding="utf-8"); body=(src/"04_body.html").read_text(encoding="utf-8")
        js=(src/"05_app.js").read_text(encoding="utf-8"); tail=(src/"06_tail.html").read_text(encoding="utf-8")
        return (head+"<style>\n"+css+mid+body+"\n<script>\n"+js+"\n"+tail).encode()
    return None
def check(app):
    live_rel,build_name=APPS[app]; src=D/f"{app}_src"; live=D/live_rel
    if app in ("life","deck"):
        try: data=custom_assembled(app)
        except Exception as e: return False,f"조립계산실패 {type(e).__name__}:{e}"
        ok=live.exists() and data==live.read_bytes()
        return ok,f"match={ok} build={len(data)} live={live.stat().st_size if live.exists() else -1}"
    args=[sys.executable,str(src/build_name)]+([] if app=="invest" else ["--check"])
    r=subprocess.run(args,capture_output=True,text=True,timeout=180,cwd=str(src))
    out=(r.stdout+r.stderr).strip().splitlines(); tail=out[-1] if out else ""
    ok=r.returncode==0 and "match=False" not in tail and "DIFF" not in tail
    return ok,tail[:220]
def assemble(app):
    live_rel,build_name=APPS[app]; src=D/f"{app}_src"
    args=[sys.executable,str(src/build_name)]+([] if app=="deck" else ["--write"])
    r=subprocess.run(args,capture_output=True,text=True,timeout=300,cwd=str(src))
    out=(r.stdout+r.stderr).strip().splitlines()
    return r.returncode==0,(out[-1][:220] if out else "")
def load_claims():
    try: data=json.loads(CLAIMS.read_text(encoding="utf-8"))
    except Exception: return {}
    now=time.time()
    return {k:v for k,v in data.items() if v.get("expires",0)>now}
def owners_for(app,claims):
    pre=app+":"
    return {k[len(pre):]:v.get("owner","") for k,v in claims.items() if k.startswith(pre)}
def try_assemble(app,live):
    """조립 전 옛 라이브를 보관하고, 조립/재검수 실패 시 옛 화면으로 되돌린다."""
    prev=live.read_bytes() if live.exists() else None
    prev_sha=sha(prev) if prev is not None else ""
    ROLLBACK.mkdir(parents=True,exist_ok=True)
    if prev is not None:
        (ROLLBACK/f"{app}.prev").write_bytes(prev)
        (ROLLBACK/f"{app}.json").write_text(json.dumps(
            {"app":app,"sha":prev_sha,"bytes":len(prev),"at":time.strftime("%F %T")},
            ensure_ascii=False),encoding="utf-8")
    built,bdetail=assemble(app)
    if built:
        ok2,detail2=check(app)
        if ok2: return True,"자동조립완료",detail2
        reason,detail="자동조립후어긋남",detail2
    else:
        reason,detail="자동조립실패",bdetail
    restored=False
    if prev is not None:
        tmp=live.with_name(live.name+".rollback_tmp")
        tmp.write_bytes(prev); os.replace(tmp,live)
        restored=live.exists() and sha(live.read_bytes())==prev_sha
    return False,f"{reason}→옛화면되돌림{'성공' if restored else '실패'}",detail
def main():
    ap=argparse.ArgumentParser(description="모듈 무토큰 자동조립·검수: 조각 변경은 자동 조립, 라이브 직접수정은 어긋남 실패")
    ap.add_argument("--app",choices=sorted(APPS),help="한 앱만")
    ap.add_argument("--check-only",action="store_true",help="조립하지 않고 검수·감지만")
    ap.add_argument("--init",action="store_true",help="검수 통과 앱의 파일별 기준선 기록")
    ap.add_argument("--jitter-max",type=float,default=15.0,help="전 앱 실행 시작 지터 상한 초(수동 한 앱은 0)")
    a=ap.parse_args()
    LOG.parent.mkdir(parents=True,exist_ok=True)
    lock=open(LOCK,"w")
    try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError: print("이미 실행 중이라 건너뜀"); return 0
    if not a.app and a.jitter_max>0: time.sleep(random.uniform(0,a.jitter_max))
    state={}
    if STATE.exists():
        try: state=json.loads(STATE.read_text())
        except Exception: state={}
    for _ret in RETIRED_APPS:
        state.pop(_ret,None)
    apps=[a.app] if a.app else list(APPS)
    claims=load_claims()
    results={}; bad=[]
    _out=[]
    for app in apps:
        src=D/f"{app}_src"; live=D/APPS[app][0]
        fp=fingerprints(src); live_sha=sha(live.read_bytes()) if live.exists() else ""
        prev=state.get(app)
        changed=[]
        if prev:
            old=prev.get("files",{})
            changed=sorted([k for k in set(old)|set(fp) if old.get(k)!=fp.get(k)])
        src_changed=bool(prev and changed)
        live_changed=bool(prev and prev.get("live_sha")!=live_sha)
        fail_key=sha(json.dumps([fp,live_sha],ensure_ascii=False,sort_keys=True).encode())[:16]
        if prev and not changed and not live_changed and prev.get("ok"):
            ok,detail,action=True,"변경없음","검수통과(변경없음·건너뜀)"
        elif prev and fail_waiting(prev,fail_key) and not a.check_only:
            f=prev.get("_fail",{}); ok=False; detail=f"백오프 {f.get('delay_sec',0)}초 count={f.get('count',0)}"; action="실패백오프대기(헛도음방지)"; bad.append(app)
        else:
            ok,detail=check(app); action="검수통과"
        if ok:
            state[app]={"files":fp,"live_sha":live_sha,"at":time.strftime("%F %T"),"ok":True}
        elif a.check_only:
            action="어긋남(검수만)"; bad.append(app)
        elif prev and src_changed and not live_changed:
            fail_key=sha(json.dumps(changed,ensure_ascii=False).encode())[:16]
            last_fail=prev.get("_fail",{})
            if fail_waiting(prev,fail_key):
                action="조립실패백오프대기(옛화면유지)"; bad.append(app)
            else:
                built,action,detail=try_assemble(app,live)
                if built:
                    fp2=fingerprints(src); live2=sha(live.read_bytes()) if live.exists() else ""
                    state[app]={"files":fp2,"live_sha":live2,"at":time.strftime("%F %T"),"ok":True}
                    action=f"자동조립완료({len(changed)}파일)"; ok=True
                else:
                    keep=dict(prev); keep["ok"]=False; keep["_fail"]=fail_record(prev,fail_key,action)
                    state[app]=keep; bad.append(app)
        elif prev and live_changed and not src_changed:
            action="라이브직접수정어긋남(덮지않음)"; bad.append(app)
        elif prev and src_changed and live_changed:
            prev_c=(prev.get("_fail",{}) if prev.get("_fail",{}).get("key")==fail_key else {}).get("count",0)
            action="조각·라이브둘다변경충돌(덮지않음)"; bad.append(app)
            if prev_c>=1: detail=(detail+" [반복충돌·알림생략]")
        else:
            action="기준선없음어긋남(덮지않음)"; bad.append(app)
        if not ok and prev and action not in ("실패백오프대기(헛도음방지)","조립실패백오프대기(옛화면유지)") and not a.check_only:
            keep=dict(state.get(app,prev)); keep["ok"]=False
            if keep.get("_fail",{}).get("key")!=fail_key or action!="자동조립실패":
                # 조립 실패는 위에서 이미 기록; 그 외 실패만 여기서 백오프 기록
                if "자동조립" not in action:
                    keep["_fail"]=fail_record(prev,fail_key,action)
            state[app]=keep
        owners=owners_for(app,claims)
        unclaimed=[c for c in changed if c not in owners]
        results[app]={"ok":bool(ok),"action":action,"files":len(fp),"changed":changed[:20],"changed_count":len(changed),"detail":detail,"owners":owners,"unclaimed_changed":unclaimed[:20]}
        _out.append(f"{app}: {'OK' if ok else 'FAIL'} {action} 파일{len(fp)} 변경{len(changed)} {detail}")
    if not a.check_only:
        STATE.write_text(json.dumps(state,ensure_ascii=False,indent=1))
    merged={}
    if STATUS.exists():
        try: merged=json.loads(STATUS.read_text()).get("apps",{})
        except Exception: merged={}
    merged={k:v for k,v in merged.items() if k in APPS}
    merged.update(results)
    allbad=sorted([k for k,v in merged.items() if k in APPS and not v.get("ok")])
    STATUS.write_text(json.dumps({"at":time.strftime("%F %T"),"ok":not allbad,"bad":allbad,"apps":merged,"claims":claims},ensure_ascii=False,indent=1))
    line=f"{time.strftime('%F %T')} {'통과' if not bad else '실패:'+','.join(bad)} "+" ".join(f"{k}:{v['action']}" for k,v in results.items())
    _fp=sha(json.dumps([[k,v.get('ok'),v.get('action'),v.get('changed_count')] for k,v in sorted(results.items())],ensure_ascii=False).encode())[:16]
    _now=time.time()
    try: _dst=json.loads(DEDUP_STATE.read_text(encoding='utf-8'))
    except Exception: _dst={}
    if _dst.get('fp')==_fp and (_now-float(_dst.get('ts') or 0))<24*3600 and not a.check_only:
        _dst['suppressed']=int(_dst.get('suppressed') or 0)+1
        _dst['note']='24h fingerprint dedupe state (261224-QDB-ID-BACKFILL 2, keyring_4 2026-12-25)'; _dst['gap_hours']=24
        try: DEDUP_STATE.write_text(json.dumps(_dst,ensure_ascii=False),encoding='utf-8')
        except Exception: pass
    else:
        if not a.check_only:
            try: DEDUP_STATE.write_text(json.dumps({'fp':_fp,'ts':_now,'suppressed':0,'note':'24h fingerprint dedupe state (261224-QDB-ID-BACKFILL 2, keyring_4 2026-12-25)','gap_hours':24},ensure_ascii=False),encoding='utf-8')
            except Exception: pass
        for _l in _out: print(_l)
        with LOG.open("a") as f: f.write(line+"\n")
    return 1 if bad else 0
if __name__=="__main__":
    raise SystemExit(main())
