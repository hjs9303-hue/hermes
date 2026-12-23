# 헬스 모니터 데몬 정지/복구 패턴 (2026-11-20)

## 문제
`hermes-health-monitor.service`가 예기치 않게 정지하고 재시작되지 않음
- 5분마다 헬스체크 + 텔레그램 알림 수행하던 데몬 중단
- 알림 중단으로 장애 발생 시 인지 불가

## 현황
```bash
# 서비스 상태 확인
systemctl --user status hermes-health-monitor.service

# 저널 확인
journalctl --user -u hermes-health-monitor.service -n 50 --no-pager
```

## 로그 분석 결과
```
Nov 20 17:34:22 Started hermes-health-monitor.service
Nov 20 17:47:53 Stopping...
Nov 20 17:47:53 Deactivated successfully
Nov 20 17:47:53 Stopped
Nov 20 17:47:53 Started (재시작됨)
```
→ 17:47에 한 번 정지 후 재시작되었으나, 그 후 로그 없음 → 데몬이 조용히 죽음

## 원인 추정
1. Python 스크립트 내 예외 처리 누락으로 크래시 후 재시작 안 됨
2. systemd `Restart=always` 설정이 누락되었거나 작동 안 함
3. 텔레그램 전송 시 네트워크 타임아웃으로 블로킹

## 복구 조치
```bash
# 서비스 재시작
systemctl --user restart hermes-health-monitor.service

# 상태 확인
systemctl --user status hermes-health-monitor.service
```

## 재발 방지: systemd 유닛 하드닝
```ini
[Service]
Type=simple
Restart=always
RestartSec=10
StartLimitIntervalSec=60
StartLimitBurst=5
MemoryHigh=512M
MemoryMax=1G
TimeoutStopSec=30
```

## 헬스체크 스크립트 예외 처리 강화
```python
# /home/fred9303/.hermes/scripts/health_monitor.py
async def send_telegram(msg: str):
    try:
        # 타임아웃 설정
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
            await session.post(url, json=payload)
    except Exception as e:
        logger.error(f"텔레그램 전송 실패: {e}")
        # 실패해도 메인 루프는 계속
        return False

async def main_loop():
    while True:
        try:
            check_health()
            check_quota()
            await asyncio.sleep(300)  # 5분
        except Exception as e:
            logger.error(f"루프 에러: {e}")
            await asyncio.sleep(60)  # 에러 시 1분 후 재시도
```

## 검증 체크리스트
- [ ] `systemctl --user is-active hermes-health-monitor.service` → active
- [ ] `journalctl --user -u hermes-health-monitor -n 20` → 5분마다 체크 로그
- [ ] 텔레그램 테스트 알림 수신 확인
- [ ] 메모리/CPU 임계치 경고 트리거 테스트

## 관련 파일
- `/home/fred9303/.hermes/scripts/health_monitor.py`
- `/etc/systemd/system/hermes-health-monitor.service`