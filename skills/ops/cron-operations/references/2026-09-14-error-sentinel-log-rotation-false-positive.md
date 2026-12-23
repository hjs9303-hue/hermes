# Error Sentinel 로그 회전 허위 양성 패턴 (2026-09-14)

## 트리거
- 텔레그램으로 error_sentinel 경보가 연속 발송됨
- 실제로는 정상 운영 중인 서비스가 "실패"로 보고됨
- 백업 타이머가 active-waiting 상태인데 "복구 불가 실패 서비스"로 감지됨

## 현상
- `hermes-weekly-backup.timer`는 정상: `Active: active (waiting)`, `Trigger: Thu 2026-09-17 03:00 KST`
- 그러나 sentinel이 `error_sentinel_latest.json`에서 "복구 불가 실패 서비스"로 보고
- 텔레그램에 "백업 파이프라인 이상" 경고 발송

## 원인
1. `errors.log`가 로테이션되어 `errors.log.1`로 이동
2. 새 `errors.log`가 0바이트로 생성됨
3. sentinel 오프셋이 리셋되어 이전 오류를 재탐지
4. 과거 세션의 `stable prompt compacted`(234x), `Nous Portal not configured`(22x) 등이 "재발"로 분류

## 확인 명령
```bash
# 로그 상태 확인
wc -l /home/fred9303/.hermes/logs/errors.log*

# sentinel 상태에서 lines_scanned 확인
cat /home/fred9303/.hermes/runtime/state/error_sentinel_state.json

# latest report에서 실제 신규 스캔 라인 확인
python3 -c "
import json
r = json.loads(open('/home/fred9303/.hermes/runtime/reports/error_sentinel_latest.json').read())
print('lines_scanned:', r['lines_scanned'])
print('recurring count:', len(r['recurring_errors']))
"
```

## 판정 규칙
- `lines_scanned: 0`인데 `recurring_errors`에 항목이 있으면 **허위 양성**
- `lines_scanned: 0`인데 텔레그램 알림이 발송되었으면 반드시 소스 확인
- 타이머 상태가 `active (waiting)`이면 정상 대기 상태

## 수정 사항 (2026-09-14 적용)
- `scan_error_log()` 함수에 빈 파일 회피 로직 추가: `errors.log.1` 폴백
- 중복 `alert_lines` 추가 제거
- 향후 개선: sentinel이 `lines_scanned == 0`일 때 알림 발송을 건너뛰도록 변경 권장

## 연관 패턴
- [Timer-triggered oneshot 서비스 상태 판별](https://github.com/hermes-agent/hermes-agent.gihub/blob/main/skills/ops/cron-operations/references/2026-09-02-provider-429-cascade.md)
- [systemd-operational-verification: Timer NextTrigger 판별](../../system-maintenance/systemd-operational-verification/SKILL.md)
