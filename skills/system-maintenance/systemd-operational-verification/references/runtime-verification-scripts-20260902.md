# Runtime Verification Scripts (2026-09-02)

## 실행 경로 검증 스크립트
- **경로**: `/home/fred9303/.hermes/scripts/runtime_path_verify.py`
- **보고서**: `/home/fred9303/.hermes/resources/state/runtime/path_verification_report.json`
- **용도**: systemd 유닛별 실제 실행 경로, import 존재 여부, 24시간 오류 로그 검증
- **핵심 패턴**:
  - `.py` 스크립트만 import 검증
  - `.sh`/`docker`/`env` 실행은 건너뜀
  - `sys.stdlib_module_names`로 stdlib 오탐 제거
  - `importlib.util.find_spec()` fallback

## 핵심 루프 닫힘 게이트 스크립트
- **경로**: `/home/fred9303/.hermes/scripts/preflight_core_loop_gate.py`
- **보고서**: `/home/fred9303/.hermes/resources/state/runtime/preflight_gate_report.json`
- **용도**: 신규 파이프라인 추가 전 사전 검증 게이트
- **검증 항목**:
  1. `runtime_path_verify.py` PASS
  2. 핵심 모듈 import 테스트 PASS
  3. DB 연결 테스트 PASS
  4. 24시간 오류 로그 0건
- **PYTHONPATH**: `/home/fred9303/.hermes/libs:/home/fred9303/.hermes/scripts/knowledge_base:/home/fred9303/.hermes/services`

## 서비스 생명주기 템플릿
- **경로**: `/home/fred9303/.config/systemd/user/hermes-service-template.service`
- **기본값**: MemoryHigh=2147483648, StartLimitBurst=3, Restart=on-failure, RestartSec=5

## 상태 저장소 정본 구조
- **정본**: `/home/fred9303/.hermes/resources/state/<profile>/`
- **심링크**: `/home/fred9303/.hermes/profiles/<profile>/00_현재상태.md`, `SESSION_HISTORY.md`, `worklog/`
- **적용 대상**: 7개 프로필 전체
