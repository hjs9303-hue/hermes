# 크론 상태 전수조사 및 정리 패턴 (2026-11-20)

## 문제
전수조사 결과 23개 크론 중 **16개 비활성화**, **중복 등록 2개**, **모델 429 에러 다수** 발견

## 상세 현황

| 구분 | 개수 | 비고 |
|------|------|------|
| 활성 | 7개 | 스킬 메타 루프, nvidia 모델 동기화, telegram-knowledge-bridge, investment-replay 등 |
| 비활성 | 16개 | hermes goal loop, path drift, db role, telegram inbound probe (중복 2개), 메모리 모니터, 스킬 메타 루프 주간/월간, openrouter-trigger-scan, Hermes Restore Drill 등 |
| 중복 | 1쌍 | `telegram inbound probe` 2개 (동일 스케줄 `*/10 * * * *`) |

## 주요 비활성화 원인

1. **모델 429 에러 (Rate Limit)**: 무료 모델(`stepfun/step-3.7-flash:free`, `nvidia`) 사용 크론에서 반복 발생
   - `path drift verification`, `memory char limit monitor`, `skill-verification-runner daily`, `skill-usage-analytics daily` 등
   - 해결: 유료 모델 전환 또는 크론 비활성화 후 수동 실행 전환

2. **Hermes Restore Drill 검증 실패**: 스크립트 exit code 1
3. **완료된 작업**: `hermes goal loop` (repeat 20회 완료)

## 크론 중복 정리 절차

```bash
# 1. 중복 확인
cronjob list | grep "telegram inbound probe"

# 2. 중복 제거 (둘 중 하나 삭제)
cronjob remove job_id=<duplicate_id>

# 3. 나머지 하나 재활성화 (필요시)
cronjob update job_id=<remaining_id> enabled=true
```

## 모델 429 에러 크론 일괄 처리

**전환 권장 크론** (무료 모델 → 유료 모델 또는 수동 실행):
- `path drift verification` (0 9 * * *)
- `memory char limit monitor` (0 */1 * * *)
- `skill-verification-runner daily` (0 3 * * *)
- `skill-usage-analytics daily` (0 5 * * *)

**수동 실행 전환 크론** (자동화 불필요):
- `skill-keyword-enricher weekly` (0 4 * * 0)
- `skill-security-gate weekly` (0 6 * * 0)
- `openrouter-trigger-scan` (0 3 * * *)
- `knowledge-memory-hygiene-weekly` (0 3 * * 0)

## 검증 체크리스트
- [ ] 중복 크론 제거 완료
- [ ] 429 에러 크론 상태 변경 (비활성화/수동/모델 전환)
- [ ] 남은 활성 크론 7개 모두 `last_status=ok` 확인
- [ ] `telegram inbound probe` 단일화 완료
- [ ] `notify_on: failure` 통일 확인

---

## 크론 비활성화 정리 표준 (2026-11-20)

### 비활성화 사유 기록 필수
```yaml
# jobs.json 해당 job에 추가
lifecycle:
  status: disabled
  disable_reason: '무료 모델 429 에러 반복 → 수동 실행 전환'
  disable_date: '2026-11-20'
```

### 비활성화 시점 systemd timer 연계 확인
- 크론 비활성화 시 연관된 systemd timer도 함께 disable
- `systemctl --user list-timers --all`로 크론과 타이머 중복 여부 확인

### 재활성화 기준
- 모델 공급자 변경(유료 전환) 후 429 에러 해소 확인
- 또는 수동 실행으로 충분함이 확인된 경우 영구 비활성화

---

## 크론 표준 래퍼 패턴 (cron_wrapper.sh) - 버그 재발 방지

### cron_wrapper.sh 필수 검증 규칙 (2026-11-20 재확인)

**수정 후 반드시 실행할 3단계 검증:**
```bash
# 1. 문법 검사
bash -n /home/fred9303/.hermes/scripts/cron_wrapper.sh

# 2. 실제 실행 테스트 (간단한 스크립트로)
/home/fred9303/.hermes/scripts/cron_wrapper.sh telegram_health_check.sh

# 3. cronjob으로 실제 등록 후 실행 테스트
cronjob action=run job_id=<test_job_id>
```

### 확인된 치명적 버그 패턴 (재발 금지)
1. `if [ -f "$d/$SCRIPT_NAME"; then` → `]` 누락 → **`if [ -f "$d/$SCRIPT_NAME" ]; then`**
2. 함수 내부 `$1`을 `local name="$1"`로 받았는데 루프에서 `"$d/$name"` 대신 `"$d/$SCRIPT_NAME"` 사용 필요
3. 반환값 `echo "$d/$name"` → **`echo "$d/$SCRIPT_NAME"`**

### 배포 전 체크리스트
- [ ] `bash -n` 통과
- [ ] 직접 실행 테스트 통과 (exit 0)
- [ ] `no_agent: true` 크론 1개 등록 → 실행 → `last_status=ok` 확인
- [ ] 증거 파일 `governance/evidence/cron/` 생성 확인