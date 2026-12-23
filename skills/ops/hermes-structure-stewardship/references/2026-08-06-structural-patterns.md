# 2026-08-06 후속 세션 구조 패턴

## 단일 엔진 통합 패턴

- 여러 파일이 같은 역할로 분산되어 있으면 **1개 파일로 통합**한다.
- `market_regime.py`, `market_regime_engine.py`, `market_regime_briefing.py` → `market_regime.py` 1개로 병합.
- 핵심: 기존 import 패턴 호환 유지, runner/호출 스크립트도 함께 업데이트.

## Runner 스크립트 드리프트 방지

- 모듈 통합 후 러너 스크립트가 구 파일을 가리키면 **운영 코드는 실패**한다.
- 통합과 함께 runner `.sh` 파일도 같은 변경 범위에 포함한다.

## Feature catalog 강제 사용

- 피처 카탈로그 정의만 있고 실제 출력에서 미사용이면 표준이 아니다.
- 분기 결과에 `features_used` 필드를 추가해 실제 사용한 표준 피처 이름을 기록한다.

## Experiment tracking 쌍 완성

- `start()`만 있고 `finish()` 없으면 추적이 끊긴다.
- 브리핑/분석 메인 함수는 try/finally 또는 try/except로 start/finish 쌍을 완성한다.

## 차단 대응 분류

- 차단/레이트리밋/타임아웃 감지시 무조건 실패로 떨구지 말고 `RETRY_LATER`로 분류한다.
- 실제 구현: `telegram_sender.py` `_call_router`에서 stderr 키워드 매치.

## 영향도 분석 전 실행

- 스킬/크론 변경 전 `impact_graph.py`로 영향 범위를 미리 확인한다.
- 심링크된 디렉터리는 `rglob`이 실 파일을 찾지 못할 수 있으니 참조 로직 보완 필요.

## Symlink 경로 패치 주의

- profile-local `skills/.../SKILL.md`가 canonical 심링크일 때,
  profile-local 경로로 `patch`를 반복 호출하면 심링크 타겟 내용이 바뀐다.
- canonical 파일과 symlink target이 같은 경로여도, **실제 쓰기 전 readlink 확인**이 필요하다.
