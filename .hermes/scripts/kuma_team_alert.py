#!/usr/bin/env python3
"""Kuma 다운/복구 -> 팀버스 #긴급비상 (2026-12-21 muse_4 폐루프 수리).
Kuma 알림 0/6이라 24h down이 무알림이던 것을, heartbeat 상태 전이를
1분마다 읽어 전이 시에만 팀버스로 보낸다. 상태 파일로 중복 방지."""
import json, os, sqlite3, subprocess, sys, time
HOME=os.path.expanduser("~")
DB=os.path.join(HOME,"uptime-kuma-data/kuma.db")
STATE=os.path.join(HOME,".hermes/state/kuma_team_alert.json")
def send(msg,kind):
    subprocess.run([sys.executable,os.path.join(HOME,".hermes/scripts/team_bus.py"),
        "send","#긴급비상",msg,"--from","muse_4","--kind",kind],capture_output=True,timeout=30)
def rows():
    c=sqlite3.connect(f"file:{DB}?mode=ro",uri=True,timeout=10)
    return c.execute("""select m.id,m.name,h.status,h.msg from monitor m
      left join heartbeat h on h.id=(select max(id) from heartbeat where monitor_id=m.id)
      where m.active=1 order by m.id""").fetchall()
def transitions(prev,cur):
    out=[]
    for mid,name,status,msg in cur:
        old=prev.get(str(mid),{}).get("status")
        if status==0 and old!=0: out.append(("down",mid,name,msg))
        elif status==1 and old==0: out.append(("up",mid,name,msg))
    return out
def main():
    if "--selftest" in sys.argv:
        prev={"1":{"status":1},"2":{"status":0}}
        cur=[(1,"대시보드",0,"timeout"),(2,"공부앱",1,"200")]
        tr=transitions(prev,cur)
        assert tr==[("down",1,"대시보드","timeout"),("up",2,"공부앱","200")],tr
        print("selftest ok",tr); return 0
    try: prev=json.load(open(STATE))
    except Exception: prev={}
    cur=rows(); first=not prev
    for kind,mid,name,msg in transitions(prev,cur):
        if first and kind=="up": continue
        if kind=="down":
            send(f"[Kuma 다운] {name} 응답 없음 ({msg or 'no msg'}) — 감시 알림 연결 확인 필요","wake")
            print("ALERT down",name)
        else:
            send(f"[Kuma 복구] {name} 다시 응답함","info"); print("ALERT up",name)
    os.makedirs(os.path.dirname(STATE),exist_ok=True)
    json.dump({str(mid):{"name":name,"status":status,"ts":time.strftime("%F %T")}
               for mid,name,status,msg in cur},open(STATE,"w"),ensure_ascii=False)
    print("checked",len(cur),[(n,s) for _,n,s,_ in cur]); return 0
if __name__=="__main__":
    sys.exit(main())
