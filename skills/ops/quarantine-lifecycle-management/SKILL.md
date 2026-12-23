---
name: quarantine-lifecycle-management
description: "격리구역 TTL 감시, pending/approval 상태 판단, 필드 드리프트 탐지 표준."
index_description: "격리 매니페스트 age 계산, pending/approval 상태 판단, 필드 드리프트 탐지 표준."
trigger:
  - quarantine
  - "quarantine watch"
  - quarantine_delete_watch
  - cleanup_ttl_enforce
  - TTL
  - 격리
  - 격리구역
  - "수명 주기"
category: ops
metadata_version: 2
status: "L2 (Production Ready)"
related_skills:
  - telegram-operational-verification
  - service-restart-loop-investigation
  - local-llm-script-integration
  - youtube-pipeline-runtime-verification
  - cron-operations
---

# 격리구역 수명 주기 관리

격리구역(`runtime/quarantine/`) 항목의 경과 시간을 계산해 `pending_observation` 또는 `approval_required` 상태를 판단하고, 매니페스트-스크립트 간 드리프트를 탐지하는 표준 절차.

## 매니페스트 스키마

정본 매니페스트는 `manifest.json` 하나다.

```json
{
  "quarantined_at": "2026-08-26T07:32:53.424719+00:00",
  "items": [
    {
      "type": "registry_backup",
      "source": "...",
      "quarantined_to": "...",
      "reason": "..."
    }
  ]
}
```

**필드 주의사항**:
- 타임스탬프 필드는 `quarantined_at`이다. `timestamp`가 아니다.
- **드리프트 지속 중(2026-08-06부터 확인)**: `quarantine_delete_watch.py`(라인 11, 15)는 `timestamp` 필드를 기대하지만 실제 매니페스트는 `quarantined_at`(ISO 8601)을 사용한다. 이로 인해 스크립트가 항상 `timestamp_missing`을 반환하며 age 계산과 상태 판정이 정상 동작하지 않는다.
- **매니페스트 커버리지 부족**: 매니페스트는 실제 quarantine 디렉터리의 **1% 미만만 추적** 중이다(매니페스트 12개 항목 vs 실제 파일시스템 1,234개 이상 30일 경과 항목). 스크립트 출력만으로 상태를 확정하지 말고, 실제 파일시스템과 교차검증해야 한다.

## 상태 판정 기준

| age | 상태 |
|-----|------|
| 30일 미만 | `pending_observation` |
| 30일 이상 | `approval_required` |

## 표준 감시 스크립트 패턴

```python
from pathlib import Path
from datetime import datetime
import json

root = Path('/home/fred9303/.hermes/runtime/quarantine')
manifest = root / 'manifest.json'

if not manifest.exists():
    print('quarantine_delete= manifest_missing')
    raise SystemExit(0)

data = json.loads(manifest.read_text())
ts = data.get('quarantined_at')
if not ts:
    print('quarantine_delete= timestamp_missing')
    raise SystemExit(0)

created = datetime.strptime(ts, '%Y-%m-%dT%H:%M:%S.%f%z')
age = (datetime.now(created.tzinfo) - created).total_seconds() / 86400
print(f'quarantine_age_days={age:.2f}')

if age < 30:
    print('quarantine_delete= pending_observation')
else:
    print('quarantine_delete= approval_required')
```

## 드리프트 탐지 체크리스트

감시 스크립트를 점검할 때 다음을 확인한다:

1. 매니페스트 파일이 존재하는가?
2. 스크립트가 참조하는 필드명(`timestamp`)이 실제 매니페스트 필드명(`quarantined_at`)과 일치하는가?
3. 타임존 파싱이 `%z`를 포함해 정상 동작하는가?
4. `age` 계산 후 상태 출력이 실제로 도출되는가?

`timestamp_missing`이 출력되면 필드명 불일치를 가장 먼저 의심한다.

## 보고 포맷

```
quarantine_delete= <pending_observation|approval_required>
quarantine_age_days= <N.NN>
items= <개수>
types= <타입별 개수 또는 요약>
drift= <없음 | 필드명 불일치 등>
```

항목별 목록은 실제 문제가 있거나 사용자가 요청할 때만 제공한다. 평상시에는 상태와 드리프트 유무만 보고한다.

## 실행 경로 검증

dry-run 실제 결과:

```bash
python3 /home/fred9303/.hermes/scripts/quarantine_delete_watch.py
cat /home/fred9303/.hermes/runtime/quarantine/manifest.json | python3 -m json.tool | head
python3 -c "from datetime import datetime; ..."
```

한 가지 명령만으로 상태를 확정하지 않는다. 스크립트 출력과 매니페스트 직접 확인을 교차검증한다.

## 참고
- 연관 스킬 로드: `skill_view(name='telegram-operational-verification')`