---
name: systemd-operational-verification
description: "Hermes 또는 운영 서비스가 systemd 유닛으로 등록된 상태에서 다음을 할 때 사용:"
index_description: "Hermes 또는 운영 서비스가 systemd 유닛으로 등록된 상태에서 다음을 할 때 사용:"
trigger:
  - 또는
  - 운영
category: ops
metadata_version: 2
status: "L2 (Production Ready)"
related_skills:
  - local-llm-script-integration
  - db-canonical-role-separation
  - gateway-restart-with-verification
  - youtube-pipeline-runtime-verification
  - news-knowledge-pipeline-operations
  - service-restart-loop-investigation
  - telegram-operational-verification
  - cron-operations
---
# systemd-operational-verification

> 상세 본문은 `references/` 6개 파일로 분리했다(2026-12-21, 본문 3000B 이하 규격). 삭제 0건.

- [systemd-operational-verification-part01.md](references/systemd-operational-verification-part01.md) — 사용 시점 · 핵심 원칙 · 1. 상태 판별 우선순위 · 2. oneshot 서비스 판별 · 3. simple 서비스 판별 · 4. disabled vs enabled 외
- [systemd-operational-verification-part02.md](references/systemd-operational-verification-part02.md) — 운영 아카이브 감사(타이머·스크립트·봇) · 보고 기준 · Timer-triggered oneshot 서비스 상태 판별 패턴 (2026-09-02) · 자동화 완료 판단 주의사항 · 백업·자동화 상태 교차 검증 패턴 (2026-09-03) · Offsite 동일 서버 오탐 패턴 (2026-09-03) 외
- [systemd-operational-verification-part03.md](references/systemd-operational-verification-part03.md) — 수정 · 효과 · Telegram 409 Conflict - stop → wait → start 패턴 재확인 (2026-11-20) · 재발 상황 · 해결 재확인 · restart 절대 금지 외
- [systemd-operational-verification-part04.md](references/systemd-operational-verification-part04.md) — 적용 대상 · 검증 · 1. 문법 검사 · 2. 서비스 재시작 · 3. 헬스체크로 고아 프로세스 확인 · → 모든 봇 orphan_pids가 빈 배열([])이면 성공 외
- [systemd-operational-verification-part05.md](references/systemd-operational-verification-part05.md) — 검증 · 주의 · Telegram inbound probe 패턴 · 문제 · 표준 probe · 재사용 스크립트 외
- [systemd-operational-verification-part06.md](references/systemd-operational-verification-part06.md) — StartLimitBurst drift 정합 패턴 (2026-09-02) · runtime_path_verify.py 혼합 서비스 타입 패턴 (2026-09-02) · preflight gate 스크립트 PYTHONPATH 패턴 (2026-09-02) · DB 컨테이너 이름 불일치 패턴 (2026-09-03) · 포트 점유 복구 패턴 (2026-09-03) · config/ → runtime/config/ 마이그레이션 패턴 (2026-09-03) 외

## 사용법

## 금지
- 상세 파일을 지우거나 줄이지 않는다. 내용 변경은 references/ 안에서 한다.
