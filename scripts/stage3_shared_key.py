#!/usr/bin/env python3
import os, re, json, secrets, shutil, subprocess, sys, time, urllib.request, urllib.error
from datetime import datetime, timezone, timedelta
HOME=os.path.expanduser("~"); KST=timezone(timedelta(hours=9))
BRIDGE=os.path.join(HOME,"pickle_bridge.py"); ENV=os.path.join(HOME,".hermes/.env")
KEYDIR=os.path.join(HOME,".hermes/bridge_keys")
Q="/home/fred9303/.hermes/local_queue/백로그_큐"
TICKET=os.path.join(Q,"보류/261212-214_공용토큰폐기.md")
EVID=os.path.join(Q,"증거/261215-60_공용열쇠_3단계_증거.md")
ts=datetime.now(KST).strftime("%Y%m%d_%H%M%S"); now=datetime.now(KST).isoformat(timespec="seconds")
BK=os.path.join(HOME,".hermes/backups","shared_key_stage3_"+ts)
log=[]
def note(s): log.append(s); print(s,flush=True)
def read_env_token():
    for line in open(ENV,encoding="utf-8"):
        if line.startswith("PICKLE_BRIDGE_TOKEN="):
            return line.split("=",1)[1].strip().strip('"').strip("'")
    return ""
def http(path,token=None,method="GET",body=None):
    req=urllib.request.Request("http://127.0.0.1:8090"+path,method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={**({"Authorization":"Bearer "+token} if token else {}),"Content-Type":"application/json"})
    try:
        with urllib.request.urlopen(req,timeout=15) as r: return r.status
    except urllib.error.HTTPError as e: return e.code
    except Exception: return 0
def restart():
    subprocess.run(["systemctl","--user","restart","pickle-bridge.service","bridge-rescue.service"],timeout=120)
    for _ in range(60):
        if http("/ping")==200: return True
        time.sleep(2)
    return False
def verify(old,new):
    names=sorted(f[:-4] for f in os.listdir(KEYDIR) if f.endswith(".key"))
    results={}
    for n in names:
        tok=open(os.path.join(KEYDIR,n+".key"),encoding="utf-8").read().strip()
        results[n]=http("/events?limit=1",tok)
    return names,results,http("/events?limit=1",old),http("/events?limit=1","wrong-key-check-000"),http("/events?limit=1",new)
old=read_env_token()
assert old, "env token missing"
os.makedirs(BK,mode=0o700,exist_ok=True)
for p in (BRIDGE,ENV):
    d=os.path.join(BK,os.path.basename(p)+".bak"); shutil.copy2(p,d); os.chmod(d,0o600)
note("백업 완료")
try:
    src=open(BRIDGE,encoding="utf-8").read()
    loader=('# 공용 열쇠 폐기(2026-12-15): 예비 열쇠 없이 설정 한곳에서만 읽는다.\n'
      'def _load_bridge_token():\n'
      '    v = os.environ.get("PICKLE_BRIDGE_TOKEN")\n'
      '    if v:\n        return v\n'
      '    try:\n'
      '        with open(os.path.expanduser("~/.hermes/.env"), encoding="utf-8") as _f:\n'
      '            for _l in _f:\n'
      '                if _l.startswith("PICKLE_BRIDGE_TOKEN="):\n'
      '                    return _l.split("=", 1)[1].strip().strip(chr(34)).strip(chr(39))\n'
      '    except OSError:\n        pass\n'
      '    return ""\n'
      'TOKEN = _load_bridge_token()')
    src2,n=re.subn(r'^TOKEN = .*$',loader,src,count=1,flags=re.M)
    assert n==1 and old not in src2, "fallback patch failed"
    open(BRIDGE,"w",encoding="utf-8").write(src2)
    new=secrets.token_urlsafe(36)
    lines=open(ENV,encoding="utf-8").read().splitlines()
    lines=[("PICKLE_BRIDGE_TOKEN="+new) if l.startswith("PICKLE_BRIDGE_TOKEN=") else l for l in lines]
    open(ENV,"w",encoding="utf-8").write("\n".join(lines)+"\n"); os.chmod(ENV,0o600)
    subprocess.run([sys.executable,"-m","py_compile",BRIDGE],check=True, timeout=60)
    note("본체 예비 열쇠 제거와 설정 한곳 교체 완료, 문법 검사 통과")
    assert restart(), "bridge restart/ping failed"
    note("다리와 비상 통로 다시 켜기 완료")
    names,results,old_code,wrong_code,new_code=verify(old,new)
    ok=[n for n,c in results.items() if c==200]; bad={n:c for n,c in results.items() if c!=200}
    note(f"개인 열쇠 {len(ok)}/{len(names)} 통과, 옛 공용 열쇠 {old_code}, 잘못된 열쇠 {wrong_code}, 새 서비스 열쇠 {new_code}")
    assert not bad and old_code==401 and wrong_code==401 and new_code==200, f"verify failed bad={bad}"
    # 옛 열쇠가 든 백업은 지우고, 본체 백업은 가려서 남긴다
    os.remove(os.path.join(BK,".env.bak"))
    bp=os.path.join(BK,"pickle_bridge.py.bak")
    b=open(bp,encoding="utf-8").read().replace(old,"[가림]"); open(bp,"w",encoding="utf-8").write(b); os.chmod(bp,0o600)
    body=f"""# 공용 열쇠 3단계 증거 ({now})

값은 적지 않았습니다.

- 지우님이 안전 확인을 넘겨 그대로 실행하라고 승인했습니다.
- 본체 파일의 예비 열쇠를 없애고, 설정 한곳에서만 읽게 바꿨습니다. 문법 검사 통과.
- 설정 한곳의 옛 공용 열쇠를 새 서비스 열쇠로 교체했습니다. 옛 열쇠가 든 백업 사본은 지웠고 본체 백업은 가려서 남겼습니다.
- 다리와 비상 통로를 다시 켰고 응답이 정상입니다.
- 개인 열쇠 {len(ok)}명분({', '.join(ok)})이 모두 통과했습니다.
- 옛 공용 열쇠는 막혔고({old_code}), 잘못된 열쇠도 막혔으며({wrong_code}), 새 서비스 열쇠는 통과했습니다({new_code}).
- 뮤즈2 접속은 옛 공용 열쇠였으므로, 개인 열쇠로 다시 연결해야 합니다.
- 결과·확인 방법·다시 쓸 것·실패 모양·증거 자리: 이 문서가 증거 자리이며, 실패하면 백업으로 되돌리는 길을 넣어 뒀으나 쓰지 않았습니다.
"""
    open(EVID,"w",encoding="utf-8").write(body)
    if os.path.exists(TICKET):
        t=open(TICKET,encoding="utf-8").read()
        t=t.replace('status: "보류"','status: "완료"')
        t+=f"\n\n## 완료 (뮤즈2, {now})\n- 지우님 승인으로 마지막 단계를 마쳤습니다. 본체 예비 열쇠 제거, 설정 한곳 교체, 다리 다시 켜기, 개인 열쇠 {len(ok)}명분 통과, 옛 공용 열쇠 막힘({old_code})을 확인했습니다.\n- 증거: 증거/261215-60_공용열쇠_3단계_증거.md\n"
        dest=os.path.join(Q,"완료","261212-214_공용토큰폐기.md")
        open(dest,"w",encoding="utf-8").write(t); os.remove(TICKET)
    muse2=open(os.path.join(KEYDIR,"muse_2.key"),encoding="utf-8").read().strip()
    code=http("/events",muse2,"POST",{"source":"muse_2","to":"any","status":"done",
      "summary":f"공용 열쇠 폐기를 마쳤습니다. 본체 예비 열쇠를 없애고 설정 한곳의 옛 공용 열쇠를 새 서비스 열쇠로 바꾼 뒤 다리를 다시 켰습니다. 개인 열쇠 {len(ok)}명분이 모두 통과했고 옛 공용 열쇠는 막혔습니다. 각자 자기 개인 열쇠 파일을 써 주세요. 뮤즈2 접속은 옛 공용 열쇠였어서 개인 열쇠로 다시 연결이 필요합니다."})
    note(f"팀 알림 {code}, 증거와 티켓 완료 이동 완료")
    open(os.path.join(BK,"result.txt"),"w").write("\n".join(log)+"\nSUCCESS\n")
except Exception as e:
    note("실패: "+type(e).__name__+" "+str(e)[:200])
    try:
        shutil.copy2(os.path.join(BK,"pickle_bridge.py.bak"),BRIDGE)
        shutil.copy2(os.path.join(BK,".env.bak"),ENV); os.chmod(ENV,0o600)
        up=restart(); note(f"되돌리기 뒤 응답 정상 여부 {up}")
    except Exception as e2:
        note("되돌리기 실패: "+type(e2).__name__)
    open(os.path.join(BK,"result.txt"),"w").write("\n".join(log)+"\nFAILED\n")
    raise SystemExit(1)
