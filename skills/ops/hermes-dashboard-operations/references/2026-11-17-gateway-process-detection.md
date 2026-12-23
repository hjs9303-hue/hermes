# 게이트웨이 프로세스 기반 상태 감지 패턴 (2026-11-17)

## 문제 상황
- `systemctl --user is-active hermes-gateway.service`가 `inactive`를 반환하지만, 실제 게이트웨이 프로세스는 실행 중
- `pgrep -f gateway.main`로 프로세스가 존재하는 것을 확인
- 대시보드의 봇 상태가 "공유 게이트웨이 중지됨"으로 잘못 표시됨

## 원인
- 게이트웨이가 systemd `--user` 서비스가 아닌 시스템 서비스(`hermes-gateway.service`)로 실행 중
- `--user` 플래그는 사용자 레벨 서비스를 조회하지만, 게이트웨이는 시스템 레벨에서 실행
- 대시보드 봇 상태 체크 로직이 `systemctl --user is-active`로만 확인하여 false negative 발생

## 해결 방법
```python
# 기존 (잘못된 방식)
r = subprocess.run(["systemctl", "--user", "is-active", "hermes-gateway.service"], ...)

# 수정 (프로세스 존재 여부로 확인)
r = subprocess.run(["pgrep", "-f", "gateway.main"], capture_output=True, text=True, timeout=3)
gateway_active = (r.returncode == 0 and r.stdout.strip() != "")
```

## 적용 위치
- `serve_bots_status()` 함수에서 게이트웨이 상태 체크
- `serve_bot_restart()` 함수에서 게이트웨이 재시작 체크
- 두 곳 모두 `systemctl --user` → `pgrep -f gateway.main`로 변경

## 핵심 교훈
- systemd 유저 서비스와 시스템 서비스는 별도 namespace
- 프로세스 존재 여부(`pgrep`)가 service 등록 여부(`systemctl`)보다 더 신뢰할 수 있는 생존 확인 방법
- 특히 외부에서 등록된 시스템 서비스를 사용자 레벨에서 조회할 때 필수