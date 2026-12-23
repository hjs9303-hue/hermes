# 2026-09-15 심링크 드리프트 감사 결과

## 감사 배경
`symlink_daily_audit.sh` 크론 잡이 실패하여 수동 재실행. 10개 봇 프로필 전체 점검.

## 드리프트 분류

### A. MEMORY.md 잘못된 대상 (7개 봇)
심링크가 `~/.hermes/memories/<bot>/MEMORY.md`를 가리킴. 정본은 `~/.hermes/resources/state/memories/active/MEMORY.md`.
- hermes_gpt4_bot, jiwoo_hermes_bot, jiwoo_investing_bot, dispatch_bot, hermes_gpt12_bot, hermes_gpt3_bot, supervisor_bot
- 오래된 `memories/<bot>/` 디렉터리는 빈 폴더로 잔존 (Aug 23-25 생성)

### B. config.yaml 잘못된 대상 (4개 봇)
bot-specific config를 가리킴. 정본은 중앙 `~/.hermes/config.yaml`.
- hermes_gpt4_bot, jiwoo_investing_bot, hermes_gpt12_bot, hermes_gpt3_bot
- `resources/config/bots/`의 bot-specific yaml은 875~1128바이트, 중앙은 4869바이트

### C. 로컬 파일 (심링크 대신 실제 파일) (7개 파일)
- verify_bot/config.yaml (273바이트 - 다른 라우팅 설정)
- jiwoo_hermes_bot/config.yaml (4760바이트 - 중앙과 유사하나 MD5 다름)
- hermes_codex_bot/SOUL.md - SOUL_COMMON.md와 내용 다름 (짧은 설명만)
- hermes_codex_bot/config.yaml (42바이트 - telegram disabled 스텁)
- hermes_antigravity_bot/SOUL.md - codex와 동일 내용
- hermes_antigravity_bot/config.yaml (42바이트 - telegram disabled 스텁)
- supervisor_bot/config.yaml (3238바이트), dispatch_bot/config.yaml (3200바이트)

### D. 결측 SSOT 심링크 (10개 봇 모두)
governance/quarantine, runtime/registry/SSOT_REGISTRY.yaml, governance/P2_BACKLOG.md, governance/OBSERVATION_BACKLOG.md

### E. 결측 파일 (3개 봇)
verify_bot, hermes_codex_bot, hermes_antigravity_bot: MEMORY.md, SESSION_RESUME.md, LANGUAGE_RULES.md, auth.json, telegram_channels.json, .hermes.md

## 핵심 판단 사항
- SOUL.md 내용 불일치: codex/antigravity 봇의 SOUL.md는 운영 규칙 누락. 교체 시 SOUL_COMMON.md로 교체.
- config.yaml 내용 불일치: 지역 파일에 고유 설정이 있을 수 있으므로 교체 전 비교 필요.
- 크론 진입 누락: crontab에 symlink_daily_audit.sh 항목 없음. 설정 필요.

## 감사 스크립트
- `/home/fred9303/.hermes/scripts/ssot_symlink_audit.py`
- 실행: `bash /home/fred9303/.hermes/scripts/symlink_daily_audit.sh`
