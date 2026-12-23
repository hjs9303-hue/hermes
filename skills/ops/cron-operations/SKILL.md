---
name: cron-operations
description: 크론 정책, 빈도, 수정 실패 대체 경로, 알림 통일 규칙
index_description: '크론 운영 표준: 알림 정책, LLM 호출 빈도, 수동/자동 크론 구분, 도구 실패 시 JSON 직접 편집'
trigger:
- 크론
- rate limit
category: ops
metadata_version: 2
status: L2 (Production Ready)
related_skills:
- gateway-restart-with-verification
- local-llm-script-integration
- db-canonical-role-separation
- systemd-operational-verification
- youtube-pipeline-runtime-verification
- news-knowledge-pipeline-operations
- service-restart-loop-investigation
- telegram-operational-verification
---
# cron-operations

> 상세는 `references/` 7개 파일(2026-12-21 분리, 삭제 0건).

- [cron-operations-part01.md](references/cron-operations-part01.md) — 크론 운영 표준 · notify_on 정책 · LLM 의존 크론 빈도 · 수동 실행 전용 크론 · 크론 수정 도구 실패 시 대체 경로 · cronjob update 모델/공급자 핀 — jobs.json 직접 편집 (2026-09-21) 외
- [cron-operations-part02.md](references/cron-operations-part02.md) — 5. 해결책은 임시방편보다 구조적 해결을 우선한다 · 6. 크론 실행 결과는 상세하게 기록한다 · 7. "완료"의 기준을 엄격하게 적용한다 · 8. 최종 보고 형식도 한글 중심으로 통일한다 · 크론 스크립트 심링크/경로 검증 · 중복 실행 경로 검증 (Dual-Path Trap) 외
- [cron-operations-part03.md](references/cron-operations-part03.md) — cronjob 도구 repeat/script 경로 우회 규칙 · 크론 스크립트 심링크/경로 검증 · 크론 레거시 리포트 포맷 교체 패턴 · 레거시 자동 발송 정지 패턴 · 크론 리포트 포맷 마이그레이션 패턴 · 크론 이름 변경 요청 패턴 외
- [cron-operations-part04.md](references/cron-operations-part04.md) — 메타루프-런타임-검증 특화 규칙 · 크론 상태 보고 검증 게이트 (완료 선언 기준) · Decision → Execution 연결성 검증 체크리스트 · 환경별 크론 정본 경로 · 실제 크론 실행 주체 패턴 (2026-09-05) · Telegram dispatcher unit 부재 패턴 (2026-09-05) 외
- [cron-operations-part05.md](references/cron-operations-part05.md) — 크론 표준 래퍼 패턴 (cron_wrapper.sh) · cron_wrapper.sh 검증 및 버그 패치 · cron_wrapper.sh 실행 권한 패턴 · investment_watchdog 크론 경로 교정 패턴 (2026-09-03) · jobs.json stale error 정리 패턴 · 누락 모듈 구조적 갭 패턴 외
- [cron-operations-part06.md](references/cron-operations-part06.md) — 참고 · 역할 기반 크론 실행 분리 패턴 (2026-09-06) · 원칙 · 분리 불가 시 임시 조치 · 탐지 명령 · 프로세스 시작 시간 확인 (재시작 감지) 외
- [cron-operations-part07.md](references/cron-operations-part07.md) — TTS 속도·폴백

## 금지
- 상세 파일 삭제·축소 금지. 변경은 references/ 안에서.
