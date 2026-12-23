# 크론 작업 정리 패턴 (2026-11-20)

## 수행 내역

### 1. 중복 제거
- `telegram inbound probe` 크론이 2개 존재 (`85e67e042112`, `92032ac11d9b`)
- 동일한 스케줄(`*/10 * * * *`)로 중복 실행
- **조치**: `92032ac11d9b` 비활성화 (Enabled: False)

### 2. 에러 없는 비활성 크론 재활성화
**429 rate limit 에러 없는 11개 크론 재활성화:**

| 크론명 | 스케줄 | 비고 |
|--------|--------|------|
| 스킬 메타 루프 주간 검증 | `0 3 * * 1` | |
| 스킬 복리 5년 생명주기 월간 검증 | `0 4 1 * *` | |
| 스킬 E2E 활용 검증 | `0 5 1 * *` | |
| 스킬 사용 기록 자동 집계 | `0 0 * * *` | 이미 활성화 |
| 스킬 의존성 맵 자동 갱신 | `0 0 * * 0` | 이미 활성화 |
| skill-keyword-enricher weekly | `0 4 * * 0` | |
| skill-security-gate weekly | `0 6 * * 0` | |
| 고립 스킬 분류·그룹화 | `0 4 * * 1` | 이미 활성화 |
| openrouter-trigger-scan | `0 3 * * *` | |
| telegram inbound probe | `*/10 * * * *` | 중복 제거 후 1개 유지 |
| knowledge-memory-hygiene-weekly | `0 3 * * 0` | |

### 3. 429 에러 크론 유지 (비활성)
**무료 모델 rate limit으로 비활성 유지 5개:**

| 크론명 | 스케줄 | 에러 |
|--------|--------|------|
| path drift verification | `0 9 * * *` | HTTP 429 |
| memory char limit monitor | `0 */1 * * *` | HTTP 429 |
| skill-verification-runner daily | `0 3 * * *` | HTTP 429 |
| skill-usage-analytics daily | `0 5 * * *` | HTTP 429 |
| Hermes Restore Drill Verification | `0 6 * * 1` | Script exit code 1 (권한 문제) |

## 결과
- **Enabled: 18/23** (이전 7/23)
- **Disabled: 5/23** (모두 429 rate limit 또는 권한 문제)

## 판단 기준
```python
# 재활성화 조건
if not job.get('enabled') and not job.get('last_error'):
    job['enabled'] = True  # 에러 없는 비활성 크론 재활성화

# 비활성 유지 조건
if 'HTTP 429' in job.get('last_error', ''):
    job['enabled'] = False  # 무료 모델 rate limit
```

## 검증 스크립트
```bash
cat /home/fred9303/.hermes/profiles/jiwoo_hermes_bot/cron/jobs.json | python3 -c "
import json, sys
data = json.load(sys.stdin)
enabled = [j for j in data['jobs'] if j.get('enabled')]
disabled = [j for j in data['jobs'] if not j.get('enabled')]
print(f'Enabled: {len(enabled)}/{len(data[\"jobs\"])}')
for j in disabled:
    print(f'  Disabled: {j[\"name\"]} - {j.get(\"last_error\", \"\")[:80]}')
"
```

## 관련 파일
- `/home/fred9303/.hermes/profiles/jiwoo_hermes_bot/cron/jobs.json`
- 스킬 관련 크론들은 `skills_list` / `skill_view`로 자동 관리됨