# Canary Migration Dry-Run Findings

> Date: 2026-08-06
> Profile: jiwoo_investing_bot
> Status: HALTED — 런타임 data ownership issue discovered

## Finding

`jiwoo_investing_bot`의 profile-local `런타임/`에는 **25개 운영 데이터 파일**이 존재했다.

- `런타임/session_changes_*.json`
- `런타임/runner_cycle.log`
- `런타임/youtube_outbox/`
- `런타임/pdf_outbox/`
- `런타임/telegram_outbox/`

이를 글로벌 `런타임/` 심링크로 전환하면, jiwoo_investing_bot 전용 데이터가 글로벌 런타임/ 아래에 그대로 보이게 된다.

## Impact

- 다른 프로파일들이 jiwoo_investing_bot 전용 데이터를 접근 가능하게 됨
- 런타임/은 **단일 SSOT**이어야 하는데, profile-specific 데이터가 혼입됨
- 데이터 소유권 불분명 → 향후 drif트 발생

## Decision

Canary migration 전에 런타임 데이터 소유권 규칙을 명확히 해야 한다.

선택지:
1. `런타임/`을 profile-local 허용으로 정책 변경
2. profile-local 런타임 데이터를 글로벌로 실제 이동 + 이름 변경
3. Canary 대상 교체: runtime이 거의 없는 다른 profile 선택

## Lesson

**심링크 전환 전 대상 디렉터리의 데이터 소유권을 확인한다.**

파일 개수만 확인하면 안 되고, 각 파일이:
- profile-specific인지
- global로 공유되어야 하는지
- 운영 데이터인지 설정 데이터인지

를 분류해야 한다.
