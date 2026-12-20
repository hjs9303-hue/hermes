#!/usr/bin/env python3
# 261221 muse_4 갈래A: BOOT 수신확인 등록 절차 (무토큰)
# 사용: boot_ack.py list        # teams.json 대비 미확인 명단
#       boot_ack.py ack <이름>  # 본인 세션 시작 시 등록 (대리 등록 금지)
# 저장: state/boot_ack.json schema v2 {"acks": {이름: ts}} — 옛 list 형식도 읽는다.
import json, pathlib, sys, time
HOME = pathlib.Path.home()
ACK = HOME / ".hermes/state/boot_ack.json"
TEAMS = HOME / ".hermes/registry/teams.json"

def load():
    try: raw = json.loads(ACK.read_text())
    except Exception: raw = []
    if isinstance(raw, dict):
        return {"schema_version": 2, "acks": dict(raw.get("acks", {}))}
    return {"schema_version": 2, "acks": {n: None for n in raw}}  # legacy: 시각 미상

def members():
    try: d = json.loads(TEAMS.read_text())
    except Exception: return []
    out = []
    for team in ("총괄팀", "실행팀", "지원팀"):
        out += d.get("teams", {}).get(team, [])
    retired = set(d.get("retired", [])) | set(d.get("unavailable", []))
    return sorted({m for m in out if m not in retired})

def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "list"
    data = load()
    if cmd == "ack":
        if len(sys.argv) < 3:
            print("사용법: boot_ack.py ack <이름>"); return 2
        name = sys.argv[2]
        data["acks"][name] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        ACK.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"boot_ack 등록: {name} {data['acks'][name]}")
        return 0
    if cmd == "list":
        acked = set(data["acks"]); mem = members()
        missing = [m for m in mem if m not in acked]
        print(json.dumps({"확인": sorted(acked), "미확인": missing,
                          "절차": "세션 시작 시 본인이 boot_ack.py ack <이름> 실행"},
                         ensure_ascii=False))
        return 1 if missing else 0
    print("사용법: boot_ack.py [list|ack <이름>]"); return 2

if __name__ == "__main__":
    sys.exit(main())
