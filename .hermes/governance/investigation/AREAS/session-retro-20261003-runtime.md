# 2026-10-03 세션 원점 회고 — 런타임 유지보수 경로 동적화와 거버넌스 안착

## 결론

- `hermes-investigation-maintenance.service` 실패는 `session-harvest.md` 인덱스 누락과 서브셸 환경의 `Path.home()` 바인딩 불일치 때문이었으며, `HERMES_HOME` 우선 참조와 인덱스 정상 등록으로 완전 해소했다.
- `runtime_verify.py` 실패는 교재 마크다운의 `rule_version: "3.0"` 따옴표 파싱 누락 때문이었으며, 검증 정규식 트리밍으로 완전 통과했다.
- 미추적 조사 영역 파일 25건을 Git 정식 추적 상태로 커밋하여 거버넌스 영구 보존 구조를 완성했다.

## 놓친 판단과 비효율

1. `Path.home() / '.hermes'` 정적 바인딩 의존: Antigravity 샌드박스(`HOME=/home/fred9303/.antigravity3_home`)와 시스템드 서비스(`HOME=/home/fred9303`) 간 경로 차이를 즉시 고려하지 못하고 단일 파일 수준에서 개별 접근하여 초반 1턴의 비효율 발생.
2. 교재 검증 스위트 따옴표 비일관성: frontmatter 파서가 YAML 스칼라의 따옴표 여부를 유연하게 수용하지 못했던 점을 사전 파악하지 못함.
3. Git 미추적 문서 방치: 기존 세션들에서 생성된 유효 조사 문서들이 git untracked로 방치되어 인덱스 검증과 git 상태 간 괴리를 유발함.

## 5WHY 분석 및 메타루프

1. 왜 유지보수 서비스가 실패했는가?
   - 스크립트 실행 중 `investigation_facts.db`와 `INDEX.yaml` 파일을 찾지 못함.
2. 왜 파일을 찾지 못했는가?
   - 스크립트가 실행 주체의 `$HOME`에 의존하여 `.hermes`를 찾았기 때문.
3. 왜 주체별 HOME이 달랐는가?
   - Antigravity 런타임은 격리된 전용 홈 디렉터리를 가짐.
4. 왜 지금까지 드러나지 않았는가?
   - 기존에는 시스템드 타이머(기본 사용자 홈)에서만 실행되었고, 대화 세션 내 수동 실행 시에만 격리 홈이 적용됨.
5. 장기 근본 원인은 무엇인가?
   - 헤르메스 코어가 `HERMES_HOME` 환경변수 또는 `/home/fred9303/.hermes` 정본을 최우선 기준으로 삼지 않고 관습적으로 `Path.home()`을 썼기 때문.

교정:
- 모든 유지보수 및 검증 스크립트의 기본 경로를 `HERMES_HOME` -> `/home/fred9303/.hermes` -> `Path.home() / .hermes` 순으로 동적 해석하도록 표준화.

## 5년 지속 가능 구조 검토

1. 경로 독립성: `HERMES_HOME` 환경변수를 통해 어떤 사용자 계정이나 컨테이너/샌드박스에서도 헤르메스 정본을 정확히 타깃팅할 수 있음.
2. 검증 무결성: `generate_prompt_sync_check.py`의 따옴표 허용 로직으로 향후 다양한 마크다운 에디터나 자동 생성기가 만든 YAML frontmatter도 깨짐 없이 검증됨.
3. 거버넌스 SSOT: 264개 전수 영역 파일이 `INDEX.yaml` 및 Git 저장소와 1:1로 일치하여 상태 드리프트가 원천 차단됨.
