# Observed issues — Change Control v1 첫 운영 테스트

## Issue: impact_analyzer.py가 change_executor.py 출력을 바로 읽을 수 없음

- `change_executor.py create`는 변경 요청을 `.yaml`로 저장한다.
- 초기 `impact_analyzer.py`는 `.json`만 지원했다.
- 결과: 첫 운영 테스트에서 `JSONDecodeError`가 발생했다.
- 수정: `impact_analyzer.py`가 확장자로 `.yaml`/`.yml`을 감지하면 `yaml.safe_load`를 사용하도록 변경.
- 교훈: "생성기 출력 포맷"과 "소비기 입력 포맷"을 처음부터 맞춰야 한다.

## Preferred operating mode: 관찰 모드 우선

- 세션 시작/종료 자동 연동은 보류.
- 실제 변경 몇 건을 수동으로 Change Control로 감시하고,
  - 경고 품질
  - 기록 가치
  - 실제 위험 탐지 여부
  를 관찰한 뒤에 자동화를 고려한다.
- 운영 원칙: "변경을 막는 시스템"이 아니라 "변경 위험을 알려주는 시스템".
