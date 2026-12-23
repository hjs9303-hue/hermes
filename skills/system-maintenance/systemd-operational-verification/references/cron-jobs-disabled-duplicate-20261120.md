# 크론 잡 비활성화/중복 문제 패턴 (2026-11-20)

## 현황
`jiwoo_hermes_bot` 프로필의 크론 잡 23개 중 **16개 비활성화**, **7개만 활성화**

### 비활성화된 잡 (주요 원인)
| 잡 이름 | 스케줄 | 상태 | 마지막 에러 |
|---------|--------|------|-------------|
| path drift verification | 0 9 * * * | scheduled | HTTP 429 rate limit |
| memory char limit monitor | 0 */1 * * * | scheduled | HTTP 429 rate limit |
| skill-verification-runner daily | 0 3 * * * | scheduled | HTTP 429 rate limit |
| skill-usage-analytics daily | 0 5 * * * | scheduled | HTTP 429 rate limit (Hold up...) |
| Hermes Restore Drill | 0 6 * * 1 | completed | Script exited code 1 |

### 중복 등록
- `telegram inbound probe`: `*/10 * * * *` 2개 등록됨

## 근본 원인
1. **무료 모델(429 rate limit) 사용**: `stepfun/step-3.7-flash:free` 모델이 빈번하게 429 에러 반환
2. **에러 시 자동 비활성화**: Hermes 크론 시스템이 연속 실패 시 잡 비활성화
3. **중복 등록 방지 없음**: 같은 잡이 두 번 등록됨

## 해결 방안

### 1. 유료 모델로 전환 또는 로컬 모델 사용
```json
// jobs.json에서 model/provider 변경
"model": "nvidia/nemotron-3-ultra",
"provider": "nvidia"
```

### 2. 중복 잡 제거
```bash
# jobs.json에서 중복 탐지 및 제거
python3 -c "
import json
with open('/home/fred9303/.hermes/profiles/jiwoo_hermes_bot/cron/jobs.json') as f:
    data = json.load(f)
seen = set()
unique = []
for j in data['jobs']:
    key = (j['name'], j.get('schedule_display'))
    if key not in seen:
        seen.add(key)
        unique.append(j)
data['jobs'] = unique
with open('/home/fred9303/.hermes/profiles/jiwoo_hermes_bot/cron/jobs.json', 'w') as f:
    json.dump(data, f, indent=2)
"
```

### 3. 에러 복구력 강화
- 크론 잡 설정에 `retry` 정책 추가
- 429 에러 시 백오프 후 재시도 로직 추가
- 연속 실패 임계값 조정

### 4. 비활성화된 잡 검토 및 정리
| 잡 | 권장 조치 |
|----|----------|
| path drift verification | 경로 드리프트 거의 발생 안 함 → 월 1회로 축소 또는 삭제 |
| memory char limit monitor | 대시보드 헬스체크에서 메모리 감시 중 → 중복 제거 |
| skill-usage-analytics | 주 1회로 축소, 유료 모델 사용 |
| Hermes Restore Drill | 스크립트 수정 후 재활성화 |

## 검증 체크리스트
- [ ] 중복 잡 제거 완료
- [ ] 429 에러 잡 유료 모델 전환 또는 로컬 모델로 변경
- [ ] 비활성화된 잡 중 필요한 것 재활성화
- [ ] 크론 실행 로그에서 에러 없는지 확인

## 관련 파일
- `/home/fred9303/.hermes/profiles/jiwoo_hermes_bot/cron/jobs.json`
- `/home/fred9303/.hermes/scripts/cron-operations.py` (있을 경우)