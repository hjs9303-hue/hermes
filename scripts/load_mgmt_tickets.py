import subprocess, sys, pathlib, time
QB = str(pathlib.Path.home()/".hermes/scripts/queue_board.py")
tickets = [
 ("부하관리: 작업자 동시 실행 상한과 부하 연동 축소",
  "레인별 동시 실행 상한을 정하고 load1 구간(<=6 전원, 6-10 절반, >10 총괄만)에 따라 자동 축소한다. 코어 3개 기준 적정 동시성 측정 포함. 선점 LOAD_GATE(261221 muse_4)와 연동."),
 ("부하관리: 타이머 RandomizedDelaySec 분산",
  "사용자 타이머 89개가 정각/5분 단위에 몰림. 안전한 타이머부터 RandomizedDelaySec 60-300s 적용해 봉우리 분산. 적용 전후 부하 봉우리 측정."),
 ("부하관리: 구조개선·긴급 전용 차선",
  "prio 0/1 전용 차선: 부하 게이트 통과(구현됨)에 더해 전용 작업자 슬롯 예약, 일반 작업은 부하 낮을 때만 선점. 차선별 대기/완료 지표 기록."),
 ("부하관리: 역압 — 대기 수 기준 티켓 발행 조절",
  "대기 수 임계(예 60) 초과 시 자동 발행(설계 적재 등) 속도 제한, 완료 속도에 맞춘 유입 조절. 현재 대기 약 44-82 변동. 발행 거부 대신 연기 큐 사용."),
]
for title, content in tickets:
    for attempt in range(6):
        r = subprocess.run([sys.executable, QB, "add", "--title", title, "--owner", "pickle_2",
                            "--assign-reason", "총괄 구조개선", "--priority", "1",
                            "--content", content, "--source", "load_mgmt", "--size", "M",
                            "--verify-cmd", "true", "--recipe", "custom"],
                           capture_output=True, text=True, timeout=180)
        out = (r.stdout or "") + (r.stderr or "")
        print(title, "rc", r.returncode, out[-300:].replace("\n", " | "), flush=True)
        if r.returncode == 0:
            break
        time.sleep(20)
print("done")
