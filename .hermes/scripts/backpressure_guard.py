#!/usr/bin/env python3
# 261221 muse_4: 역압 조절 - 대기 과다 시 신규 발행 경고/기록 (무토큰)
import json, pathlib, subprocess, time
Q = pathlib.Path.home() / ".hermes/local_queue/백로그_큐/대기"
STATE = pathlib.Path.home() / ".hermes/state/backpressure.json"
LIMIT = 50
def main():
    wait = len(list(Q.glob("*.md")))
    prev = json.loads(STATE.read_text()) if STATE.exists() else {}
    over = wait > LIMIT
    STATE.write_text(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
                                 "대기": wait, "상한": LIMIT, "역압": over}, ensure_ascii=False))
    print(f"대기 {wait} 상한 {LIMIT} 역압 {over}")
    if over and not prev.get("역압"):
        subprocess.run(["python3", str(pathlib.Path.home()/".hermes/scripts/team_bus.py"),
                        "send", "#총괄",
                        f"[muse_4 역압] 대기 티켓 {wait}개로 상한 {LIMIT} 초과. 신규 발행은 구조개선·긴급만 허용하고, 일반 제안은 제안함에 머물게 하라. 완료 속도가 유입을 따라잡을 때까지 유지.",
                        "--from", "muse_4"], timeout=60)
if __name__ == "__main__":
    main()
