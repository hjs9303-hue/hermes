#!/usr/bin/env python3
# 261221 muse_4: boot_ack 미확인자 등록 유도·추적 (무토큰)
# 대리 등록 금지 — 본인이 boot_ack.py ack <이름> 을 실행해야 한다. 이 스크립트는
# 명단을 읽어 공지하고, 미확인 명단이 바뀌었거나 마지막 공지 후 24h가 지났을 때만
# 다시 공지한다(자주 돌려도 스팸이 안 되게). hq_check_all 5분 묶음 + 매일 09:35 cron.
# 261221 muse_4 후속: 미확인자는 실행·지원팀인데 공지가 #총괄에만 가던 것을 고쳐
#   #총괄·#실행·#지원에 함께 보낸다. 같은 명단으로 3회째 공지하면 #실행·#지원은
#   wake로 승격한다(주 1회 상한). 토픽 미구독자는 총괄 전달 필요로 명시한다.
# 사용: boot_ack_followup.py [--dry-run] [--wake] [--topics=#총괄,#실행]
import json, pathlib, subprocess, sys, time
HOME = pathlib.Path.home()
ACK = HOME / ".hermes/state/boot_ack.json"
TEAMS = HOME / ".hermes/registry/teams.json"
TOPICS = HOME / ".hermes/registry/team_topics.json"
STATE = HOME / ".hermes/state/boot_ack_followup_state.json"
LOG = HOME / ".hermes/logs/boot_ack_followup.log"

def missing():
    try: raw = json.loads(ACK.read_text())
    except Exception: raw = []
    acked = set(raw.get("acks", {})) if isinstance(raw, dict) else set(raw)
    try: d = json.loads(TEAMS.read_text())
    except Exception: d = {}
    out = []
    for team in ("총괄팀", "실행팀", "지원팀"):
        out += d.get("teams", {}).get(team, [])
    retired = set(d.get("retired", [])) | set(d.get("unavailable", []))
    mem = sorted({m for m in out if m not in retired})
    return [m for m in mem if m not in acked], sorted(acked & set(mem))

def unsubscribed(miss):
    try: d = json.loads(TOPICS.read_text())
    except Exception: return []
    subs = set()
    for names in d.get("topics", {}).values():
        subs.update(names)
    return [m for m in miss if m not in subs]

def main():
    dry = "--dry-run" in sys.argv
    wake = "--wake" in sys.argv
    unknown = [a for a in sys.argv[1:]
               if a not in ("--dry-run", "--wake")
               and not a.startswith("--topics=")]
    if unknown:
        print(f"모르는 인자: {unknown} (사용: --dry-run --wake --topics=...)")
        return 2
    miss, acked = missing()
    now = time.time()
    try: st = json.loads(STATE.read_text())
    except Exception: st = {}
    changed = st.get("missing") != miss
    stale = now - float(st.get("last_notice_ts", 0)) >= 24 * 3600
    should_send = bool(miss) and (wake or changed or stale)
    # 같은 명단 반복 공지 횟수: 명단이 바뀌면 1부터 다시 센다
    same_count = int(st.get("notice_count_same", 0)) + 1 if (should_send and not changed) else (1 if should_send else int(st.get("notice_count_same", 0)))
    escalate = (should_send and same_count >= 3
                and now - float(st.get("last_wake_ts", 0)) >= 7 * 86400)
    unsub = unsubscribed(miss)
    msg = (f"[boot_ack 등록 안내] 미확인 {len(miss)}명: {', '.join(miss)} · "
           f"현역 확인 {len(acked)}명. 본인 세션 시작 시 각자 실행: "
           f"python3 ~/.hermes/scripts/boot_ack.py ack <본인이름> (대리 등록 금지). "
           f"명단 확인: python3 ~/.hermes/scripts/boot_ack.py list"
           + (f" · 토픽 미구독({', '.join(unsub)})은 총괄팀이 따로 전달해 주세요."
              if unsub else ""))
    print(json.dumps({"미확인": miss, "확인수": len(acked), "공지필요": should_send,
                      "같은명단공지횟수": same_count, "wake승격": bool(escalate or wake),
                      "토픽미구독": unsub, "dry_run": dry}, ensure_ascii=False))
    if dry:
        print(msg); return 0
    if should_send or changed:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a") as f:
            f.write(f"{time.strftime('%F %T')} missing={len(miss)} send={should_send} "
                    f"same={same_count} wake={bool(escalate or wake)} {','.join(miss)}\n")
    if should_send:
        topics = ["#총괄", "#실행", "#지원"]
        for a in sys.argv:
            if a.startswith("--topics="):
                topics = [t for t in a.split("=", 1)[1].split(",") if t]
        for topic in topics:
            # 승격 wake는 미확인자가 있는 토픽에만, 총괄은 info로 둔다
            kind = "wake" if (wake or (escalate and topic != "#총괄")) else "info"
            r = subprocess.run([sys.executable, str(HOME / ".hermes/scripts/team_bus.py"),
                                "send", topic, msg, "--from", "muse_4", "--kind", kind],
                               capture_output=True, text=True, timeout=60)
            print(topic, kind, (r.stdout + r.stderr).strip()[-300:])
            if r.returncode != 0:
                print(f"team_bus FAIL rc={r.returncode}"); return 1
        st["last_notice_ts"] = now
        if escalate or wake:
            st["last_wake_ts"] = now
    st.update({"missing": miss, "acked_count": len(acked),
               "notice_count_same": same_count if miss else 0,
               "checked_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")})
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0

if __name__ == "__main__":
    sys.exit(main())
