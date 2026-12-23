# Error Sentinel Log Rotation False Positive Pattern (2026-09-14)

## 문제 상황

error_sentinel.py가 주기적으로 실행될 때, `errors.log`가 회전(rotate)되어 빈 파일(0바이트)이 되면 이전 세션에서 누적된 오류를 반복 보고한다. 이로 인해:
- 텔레그램으로 과거 오류 알림이 연속 발송
- 백업 서비스 실패 경고 등 **허위 양성** 발생
- 실제 현재 상태와 무관한 오래된 오류가 "재발"로 감지

## 원인

1. `errors.log`가 로테이션되어 `errors.log.1`로 이동하고, 새 `errors.log`가 0바이트로 생성됨
2. error_sentinel.py의 오프셋 추적이 빈 파일을 스캔 → `lines_scanned: 0`
3. 그러나 이전에 이미 보고된 오류 패턴이 state에 남아 있어, 다음 실행 때도 동일한 "recurring errors"를 보고
4. 사용자는 이를 "새로운 장애"로 오해받거나 알림 폭격에 노출됨

## 감지 패턴

```bash
# 로그 파일 크기 확인
ls -la /home/fred9303/.hermes/logs/errors.log*

# 현재 errors.log가 0바이트이고 .1에 내용이 있으면 회전된 상태
wc -l /home/fred9303/.hermes/logs/errors.log
```

error_sentinel_latest.json에서:
- `lines_scanned: 0`인데 `recurring_errors`에 항목이 있으면 허위 양성 의심
- `lines_scanned: 0`인데 텔레그램 알림이 발송되면 반드시 소스 확인

## 수정 패턴

error_sentinel.py의 `scan_error_log()` 함수에 빈 파일 회피 로직 추가:

```python
if ERRORS_LOG.stat().st_size == 0 and (HERMES_HOME / "logs" / "errors.log.1").exists():
    # 현재 로그가 비었고 이전 로그가 있으면 이전 로그를 스캴
    log_path = HERMES_HOME / "logs" / "errors.log.1"
```

## 교훈

1. **단일 실행의 exit code에 현혹되지 않는다**: error_sentinel이 exit 1을 반환해도, 그것이 현재 장애인지 과거 이력인지 구분한다.
2. **로그 회전 상태를 먼저 확인한다**: `ls -la`와 `wc -l`로 파일 상태를 확인한 후 경고를 해석한다.
3. **"재발"은 실제 재발이 아닐 수 있다**: sentinel의 `lines_scanned` 필드가 0이면 새로 스캔된 라인이 없다는 뜻이며, 보고된 오류는 모두 "이미 보고된 과거"다.
4. **백업 타이머는 inactive여도 정상**: `ActiveState: active (waiting)` + `Trigger`가 있으면 정상 대기 상태. inactive라고 즉시 장애로 분류하지 않는다.

## 관련 패턴

- [systemd-operational-verification: Timer-triggered oneshot 서비스 상태 판별 패턴](../system-maintenance/systemd-operational-verification/SKILL.md)
- [2026-09-03 크론 패키지 이중화 드리프트](2026-09-03-cron-package-duplication-drift.md)
