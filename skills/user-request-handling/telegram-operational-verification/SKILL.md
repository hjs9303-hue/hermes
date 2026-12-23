---
name: telegram-operational-verification
description: 텔레그램 봇이 정상인지 판단할 때는 프로세스 존재 여부가 아니라 **실제 발신 가능 여부**를 기준으로 한다.
index_description: 텔레그램 봇이 정상인지 판단할 때는 프로세스 존재 여부가 아니라 **실제 발신 가능 여부**를 기준으로 한다.
trigger:
- 텔레그램 연결 재설정
- flood control
- 텔레그램 작동안함
- 텔레그램 멈춤
- 봇이
- 때는
category: ops
metadata_version: 2
status: L2 (Production Ready)
related_skills:
- local-llm-script-integration
- db-canonical-role-separation
- gateway-restart-with-verification
- systemd-operational-verification
- youtube-pipeline-runtime-verification
- news-knowledge-pipeline-operations
- service-restart-loop-investigation
- model-provider-policy
---
# telegram-operational-verification

> 상세 본문은 `references/` 3개 파일로 분리했다(2026-12-21, 본문 3000B 이하 규격). 삭제 0건.

- [telegram-operational-verification-part01.md](references/telegram-operational-verification-part01.md) — Telegram Operational Verification · 현재 운영 구조 · 검증 순서 · 분류 기준 · polling restart 후 inbound 검증 표준 (2026-08-18 회고 추가) · 검증 순서 외
- [telegram-operational-verification-part02.md](references/telegram-operational-verification-part02.md) — 토큰 검증 스크립트 · 토큰 소스 분리 경고: systemd env vs file fallback · 확인 순서 · 교정 패턴 · 금지 · 5434 trust paradox — 비밀번호 불일치로 단정 금지 외
- [telegram-operational-verification-part03.md](references/telegram-operational-verification-part03.md) — stale-session 재발방지 (systemd 경로) · 새 봇 온보딩/토큰 교체 패턴 (2026-09-05 회고 추가) · 참고

## 사용법
- 위 상세 파일에서 해당 주제를 찾아 읽는다. 스킬 이름으로 `skill_view` 를 부르면 이 요약이 먼저 보인다.

## 금지
- 상세 파일을 지우거나 줄이지 않는다. 내용 변경은 references/ 안에서 한다.
