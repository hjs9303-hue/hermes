# cron jobs.json Audit Recipe

세션에서 발견한 jobs.json 감사/수정 패턴. 자동화 가능한 정리 작업에서 사용.

## 사용 시점
- 크론 잡이 오래되어 스크립트 경로, 프롬프트 템플릿, 스키마 일관성을 1회 점검할 때
- `cronjob action='list'` CLI 자체가 내부 오류를 반환해 메타데이터 신뢰가 불가능할 때
- 마이그레이션/구조 개편 직후 jobs.json을 일괄 정리할 때

## 점검 항목 체크리스트
- `script` 필드가 절대 경로로 시작하는지
- `prompt`/`description`에 `/home/fred9303/...` 절대 참조가 남아있는지
- `$(date ...)` 같은 미확장 리터럴이 프롬프트에 남아있는지
- 스크립트 이름만 있고 실제 `~/.hermes/scripts/<name>`에 파일이 존재하는지
- 스키마 외 키가 있는지: 현재 표준 키 외 추가 키는 드리프트 신호

## 1회성 검증 스크립트 패턴
```python
import json, re, os
from pathlib import Path
jobs = json.loads(Path('/home/fred9303/.hermes/cron/jobs.json').read_text())['jobs']
for j in jobs:
    text = ' '.join([j.get('script',''), j.get('prompt','')])
    if '$(date' in text:
        print(j['id'], 'UNEXPANDED $(date)')
    for p in sorted(set(re.findall(r'/home/fred9303/[^\s"\'`]+', text))):
        if not Path(p).exists():
            print(j['id'], 'MISSING', p)
```

## 수정 원칙
- 가능한 작은 단위로 변경
- 절대 경로/리터럴은 상대 참조 또는 정식 경로로 치환
- 변경 후 위 스크립트로 재검증하고 결과를 기록에 포함
