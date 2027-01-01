#!/usr/bin/env python3
"""Kuma 다운/복구 -> 팀버스 #긴급비상 (2026-12-21 갈래C 수리).
수리: 전송 rc 확인+재시도, 실패 시 pending 보관해 다음 회차 재전송(유실 방지),
Kuma 자체 사망(heartbeat 정체) 감지, --test-alert 실전 발화 시험."""
import datetime, json, os, sqlite3, subprocess, sys, time
HOME = os.path.expanduser("~")
DB = os.path.join(HOME, "uptime-kuma-data/kuma.db")
STATE = os.path.join(HOME, ".hermes/state/kuma_team_alert.json")
PENDING = os.path.join(HOME, ".hermes/state/kuma_pending_alerts.json")
LOG = os.path.join(HOME, ".hermes/logs/kuma_team_alert.log")
STALE_SEC = 300
def log(m):
    with open(LOG, "a") as f: f.write(f"{time.strftime('%F %T')} {m}\n")
    print(m)
def send_once(msg, kind):
    r = subprocess.run([sys.executable, os.path.join(HOME, ".hermes/scripts/team_bus.py"),
        "send", "#긴급비상", msg, "--from", "muse_4", "--kind", kind],
        capture_output=True, text=True, timeout=30)
    return r.returncode == 0
def send(msg, kind):
    for i in range(3):
        try:
            if send_once(msg, kind):
                log(f"sent kind={kind} msg={msg[:60]}")
                return True
        except Exception as e:
            log(f"send error try={i} {e}")
        time.sleep(2 * (i + 1))
    # 유실 방지: pending에 보관, 다음 회차(1분 뒤) 재전송
    try: pend = json.load(open(PENDING))
    except Exception: pend = []
    pend.append({"msg": msg, "kind": kind, "ts": time.strftime("%F %T")})
    json.dump(pend[-50:], open(PENDING, "w"), ensure_ascii=False)
    log(f"PENDING saved (전송 실패 보관) msg={msg[:60]}")
    return False
def flush_pending():
    try: pend = json.load(open(PENDING))
    except Exception: return
    if not pend: return
    left = []
    for p in pend:
        try:
            if send_once(p["msg"], p["kind"]):
                log(f"pending flushed msg={p['msg'][:60]}")
                continue
        except Exception:
            pass
        left.append(p)
    json.dump(left, open(PENDING, "w"), ensure_ascii=False)
_QRY = """select m.id,m.name,h.status,h.msg,h.time from monitor m
      left join heartbeat h on h.id=(select max(id) from heartbeat where monitor_id=m.id)
      where m.active=1 order by m.id"""

def _q_ro():
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=10)
    try:
        return c.execute(_QRY).fetchall()
    finally:
        c.close()

def rows():
    try:
        return _q_ro()
    except sqlite3.OperationalError:
        # 270101: Kuma 정지 중에는 WAL -shm 이 없어 mode=ro 열기가 'attempt to write a readonly database' 로 실패한다.
        # 원본은 건드리지 않고 DB 사본을 떠서 읽는다.
        import shutil, tempfile
        d = tempfile.mkdtemp(prefix="kuma_ro_")
        try:
            dst = os.path.join(d, "kuma.db")
            shutil.copy2(DB, dst)
            for suf in ("-wal", "-shm"):
                if os.path.exists(DB + suf):
                    shutil.copy2(DB + suf, dst + suf)
            c = sqlite3.connect(dst, timeout=10)
            try:
                return c.execute(_QRY).fetchall()
            finally:
                c.close()
        finally:
            shutil.rmtree(d, ignore_errors=True)
def transitions(prev, cur):
    out = []
    for mid, name, status, msg, _t in cur:
        old = prev.get(str(mid), {}).get("status")
        if status == 0 and old != 0: out.append(("down", mid, name, msg))
        elif status == 1 and old == 0: out.append(("up", mid, name, msg))
    return out
def kuma_stale(cur):
    # heartbeat.time은 UTC. 가장 최근 기록이 STALE_SEC보다 오래됐으면 Kuma 사망 의심
    times = []
    for _mid, _n, _s, _m, t in cur:
        if t:
            try: times.append(datetime.datetime.fromisoformat(t))
            except ValueError: pass
    if not times: return True, None
    newest = max(times)
    age = (datetime.datetime.utcnow() - newest).total_seconds()
    return age > STALE_SEC, age
def main():
    if "--selftest" in sys.argv:
        prev = {"1": {"status": 1}, "2": {"status": 0}}
        cur = [(1, "대시보드", 0, "timeout", None), (2, "공부앱", 1, "200", None)]
        tr = transitions(prev, cur)
        assert tr == [("down", 1, "대시보드", "timeout"), ("up", 2, "공부앱", "200")], tr
        print("selftest ok", tr); return 0
    if "--test-alert" in sys.argv:
        ok = send("[Kuma 알림 시험] 갈래C 발화 시험입니다. 실제 다운 아님 — #긴급비상 연결 확인용", "wake")
        log(f"test-alert result={ok}")
        return 0 if ok else 1
    flush_pending()
    try: prev = json.load(open(STATE))
    except Exception: prev = {}
    cur = rows(); first = not prev
    stale, age = kuma_stale(cur)
    was_stale = prev.get("_kuma_stale", False)
    if stale and not was_stale:
        send(f"[Kuma 사망 의심] heartbeat {int(age) if age else '?'}초 정체 — 감시 자체가 멈췄을 수 있음", "wake")
        log(f"ALERT kuma stale age={age}")
    elif not stale and was_stale:
        send("[Kuma 복구] heartbeat 재개됨", "info")
        log("ALERT kuma recovered")
    for kind, mid, name, msg in transitions(prev, cur):
        if first and kind == "up": continue
        if kind == "down":
            send(f"[Kuma 다운] {name} 응답 없음 ({msg or 'no msg'}) — 감시 알림 연결 확인 필요", "wake")
            log(f"ALERT down {name}")
        else:
            send(f"[Kuma 복구] {name} 다시 응답함", "info"); log(f"ALERT up {name}")
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    state = {str(mid): {"name": name, "status": status, "ts": time.strftime("%F %T")}
             for mid, name, status, msg, _t in cur}
    state["_kuma_stale"] = stale
    json.dump(state, open(STATE, "w"), ensure_ascii=False)
    print("checked", len(cur), [(n, s) for _, n, s, _, _ in cur], "stale", stale, age)
    return 0
if __name__ == "__main__":
    sys.exit(main())
