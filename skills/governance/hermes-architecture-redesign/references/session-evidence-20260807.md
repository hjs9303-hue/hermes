# Hermes v2 Redesign Session Evidence (2026-08-07)

## 측정된 중복/증식 데이터

| 자원 | 현재 경로 수 | 비고 |
|------|------------|------|
| SOUL.md | 13 | profiles/*/SOUL.md + governance/SOUL.md + root SOUL.md |
| constitution.md | 12 | profile-local + governance 이중 존재 |
| config.yaml | 7 | 내용 95% 동일, bot_id만 다름 |
| auth.json | 7 | profiles/*/auth.json 분산 |
| SSOT_REGISTRY.yaml | 3 | shared + profile-local + runtime 심링크 |
| CANARY_POLICY.yaml | 2+ | shared + profile-local 중복 |
| ALERT_SUPPRESSION_POLICY.yaml | 2+ | shared + profile-local 중복 |
| cron/jobs.json | 11 | profiles/*/cron/jobs.json 분산 |
| telegram_channels.json | 여러 | profiles/*/에 분산 |
| model_catalog.json | 여러 | 각 profile에 중복 |
| backups/ 디렉터리 | 40+ | profiles/jiwoo_hermes_bot/backups/ 만 해도 40+ |
| governance/RULE | 7+ | 각 profile에 심링크 또는 real file |
| skills/ | 분산 | /home/fred9303/.hermes/skills + profiles/*/skills |

## 발견된 심링크/동기화 자동화

- symlink_audit (daily)
- drift_watch
- ssot_sync_guard
- restore_verification
- staging-sync
- backup_sync_manual
- quarantine_policy

이 자동화들이 모두 "현재 구조를 유지"하기 위해 존재.

## v2 설계 산출물

- /home/fred9303/.hermes/v2-design/SYSTEM.md
- /home/fred9303/.hermes/v2-design/SERVICES.md
- /home/fred9303/.hermes/v2-design/RESOURCES.md
