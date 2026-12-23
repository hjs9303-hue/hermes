# 2026-09-10 격리 라이프사이클 드리프트 조사 결과

## 세션 개요
- **작업**: `jiwoo_quarantine_lifecycle_20260806` 크론 잡 실행
- **발견**: `quarantine_delete= timestamp_missing` 출력
- **조사 범위**: 스크립트, 매니페스트, 실제 파일시스템 교차검증

## 핵심 발견 사항

### 1. 스크립트-매니페스트 필드 불일치 (지속적 드리프트)
| 구분 | 스크립트(`quarantine_delete_watch.py`) | 실제 매니페스트 |
|------|--------------------------------------|-----------------|
| 필드명 | `timestamp` | `quarantined_at` |
| 형식 | `%Y%m%d_%H%M%S` | ISO 8601 (`2026-08-26T07:32:53.424719+00:00`) |
| 결과 | 항상 `timestamp_missing` 반환 | age 계산 불가 |

**이력**: 2026-08-06부터 반복 확인됨 (크론 출력 로그 다수에서 동일 발견)

### 2. 매니페스트 커버리지 부족 (심각)
| 구분 | 개수 | 비고 |
|------|------|------|
| 매니페스트 추적 항목 | 12개 | `quarantined_at` 2026-08-26 기준 |
| 실제 30일↑ 경과 항목 | 1,234개+ | 2026-08-04 ~ 2026-09-05 mtime 기준 |
| 커버리지 | **< 1%** | 매니페스트가 실제 격리 저장소 극소만 관리 |

**영향**: 스크립트 출력만으로 상태 판정 시 **전체 격리 항목의 99%가 누락**됨

### 3. 상태 판정 괴리
| 기준 | 상태 | 개수 |
|------|------|------|
| 매니페스트 age (14.5일) | `pending_observation` | 12 |
| 실제 파일시스템 age (≥30일) | `approval_required` | 1,234+ |

### 4. cleanup_ttl_enforce.py 부재
- 시스템 전체에서 파일 없음
- TTL 자동 집행 도구 부재로 수동 정리 필요

## 권장 조치

1. **스크립트 수정**: `quarantine_delete_watch.py`의 `timestamp` → `quarantined_at` 파싱 변경 (ISO 8601, `%z` 포함)
2. **매니페스트 재생성**: 실제 quarantine 디렉터리 전체 스캔하여 manifest.json 갱신
3. **TTL 집행 자동화**: `cleanup_ttl_enforce.py` 대체 스크립트 마련 또는 기존 도구 활용
4. **승인 프로세스**: 1,234개 `approval_required` 항목에 대한 정리/보관/복구 결정

## 교차검증 명령어

```bash
# 매니페스트 직접 파싱
cat /home/fred9303/.hermes/runtime/quarantine/manifest.json | python3 -m json.tool

# 실제 파일시스템 30일↑ 항목 전수 조사
python3 -c "
import os
from datetime import datetime
root = '/home/fred9303/.hermes/runtime/quarantine'
now = datetime.now()
count = 0
for r, d, f in os.walk(root):
    for x in f + d:
        p = os.path.join(r, x)
        age = (now - datetime.fromtimestamp(os.stat(p).st_mtime)).days
        if age >= 30:
            count += 1
print(f'30일 이상: {count}개')
"
```

## 연관 크론 출력 로그
- `/home/fred9303/.hermes/cron/output/jiwoo_quarantine_lifecycle_20260806/2026-08-29_04-30-13.md` (라인 97, 142)
- `/home/fred9303/.hermes/cron/output/jiwoo_quarantine_lifecycle_20260806/2026-09-02_04-32-02.md` (라인 97, 142)
- `/home/fred9303/.hermes/cron/output/jiwoo_quarantine_lifecycle_20260806/2026-08-31_04-31-51.md` (라인 158)