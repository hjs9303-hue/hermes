# VM Migration Baseline — 2026-08-07

VM 작업 시작 전 기준. 이 참조는 VM 환경에서 V2 이식 시작 시 사용한다.

## 현재 확인된 구조
- 운영: `/home/fred9303/.hermes`
- 실험실: `/home/fred9303/.hermes-v2`
- 설계 산출물: `/home/fred9303/.hermes/v2-design`

## 확인된 상태
- 설계 문서: SYSTEM, SERVICES, RESOURCES, BOT_MODEL, RULES, INVENTORY, MIGRATION_MAP, GAPS 작성 완료
- 설계 검증: verify_paradox_test.py, verify_feature_coverage.py 생성 완료
- 실제 프로필: 7개 config.yaml, 7개 auth.json, 6개 SOUL.md, telegram owner 확인

## Phase 0 작업
- 필요 없음. V2 실험실 디렉터리 이미 존재.

## Phase 1 기준
Telegram 단일 소유자 식별 후, 다음을 달성:
- 단일 telegram_dispatcher 확인
- 토큰/채팅/채널 단일화
- 메시지 수신/응답 확인

## VM 특이사항
- VM 접근이 제한된 경우, 상태 내보내기 요청 후 Inventory/Dependency Map을 작성한다.
- 직접 접근이 가능한 경우, 영향도 조사 패턴을 사용해 실측을 우선한다.
- 출력은 `INVENTORY_REAL.md`, `DEPENDENCY_MAP.md`, `MIGRATION_PLAN_VM.md`, `VM_BASELINE.md`로 기록한다.
