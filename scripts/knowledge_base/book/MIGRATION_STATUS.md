# Book 통합 상태

## 정본

- 공통 계산 owner: `scripts/knowledge_base/book/command_router.py`
- direct transport adapter: `scripts/knowledge_base/book/feature.py`
- gateway transport adapter: `hermes-agent/gateway/book_feature_adapter.py`
- 공통 계약: `runtime/registry/book_feature_contract.json`
- 공통 callback: `book:v1:*`
- 공통 상태: `runtime/book_sessions.json`의 `book:v2:<profile>:<platform>:<chat>` key

## 현재 상태

- direct legacy Book handler 제거 완료
- direct와 gateway가 공통 `BookCommandRouter`를 통해 report service 호출
- gateway는 검증된 core action만 노출
- profile-scoped state, process file lock, atomic save 적용
- 집중 테스트 61개와 strict integration audit 통과
- gateway의 profile 누락 이벤트는 feature state를 만들지 않고 거부
- 2026-10-01 기준 gateway 7과 독립 브리지 5(안티그래비티 4 + Codex 1)를 공통 Book 경계로 관리
- 기존 direct 2 기준의 `getMe` 인증 기록은 당시 시점의 역사 기록이며, 현재 전체 운영 구성은 12개 봇이다
- 12개 전체 Telegram `/book` E2E는 미실행
- 따라서 코드 이관과 운영 기동 반영은 완료됐지만 기능 E2E 전환은 미완료

## 운영 전환 순서

1. 변경 전 복구 snapshot 또는 추적 가능한 commit 확보
2. 사용자에게 서비스 재시작 범위 승인 확인
3. preflight·compile·집중 테스트 재실행
4. 12개 profile별 `/book` 시작·제목·취소 smoke
5. 대표 profile의 후보 선택·생성 결과와 오류 로그 확인
6. 이상 시 즉시 중단하고 snapshot으로 복구

운영 E2E 전에는 migration 완료로 표기하지 않는다. 새 추상화나 별도 Book owner를 추가하지 않는다.
