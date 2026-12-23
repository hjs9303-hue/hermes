# Architecture Discovery: Independent Gateway per Bot (2026-09-10) — SUPERSEDED

> **[ARCHIVED 2026-09-15]** 이 문서는 2026-09-10 관측 기반으로 작성되었으나, 실제 실행 구조와 불일치함. 아래 정정이 적용됨.

## 발견 (원래 내용)
기존 `gateway-restart-with-verification` 스킬에 "7봇 멀티플렉스: 단일 systemd 유닛 hermes-gateway.service 멀티플렉스 모드"라고 기술되어 있었으나, 실제로는 **각 봇별 독립 게이트웨이(long polling)** 구조로 운영되고 있음이 확인됨.

## 실제 실행 프로세스 (2026-09-10 04:43 기준) — 정정

| 봇 | PID | 메모리 | 실행 명령 |
|---|---|---|---|
| jiwoo_investing_bot | 1071413 | 324MB | `hermes_cli.main --profile jiwoo_investing_bot gateway run` |
| jiwoo_hermes_bot | 1126508 | 152MB | `hermes_cli.main --profile jiwoo_hermes_bot gateway run` |
| hermes_gpt4_bot | 1126549 | 149MB | `hermes_cli.main --profile hermes_gpt4_bot gateway run` |
| hermes_gpt3_bot | 1126571 | 148MB | `hermes_cli.main --profile hermes_gpt3_bot gateway run` |
| hermes_gpt12_bot | 1126663 | 149MB | `hermes_cli.main --profile hermes_gpt12_bot gateway run` |
| supervisor_bot | 1126685 | 243MB | `hermes_cli.main --profile supervisor_bot gateway run` |
| dispatch_hermes_bot | — | — | 알람 전용 (웹훅 불필요, 게이트웨이 미실행) |

**정정사항 (2026-09-15):** 위 6개 봇은 독립 게이트웨이가 아닌 `hermes-gateway.service` 단일 멀티플렉스의 worker로 재확인됨. 2026-09-14 공유 게이트웨이 전환이 완료되었으며, 개별 `*-gateway.service` 7개는 모두 masked 상태.

## 핵심 차이점 — 정정 후

| 구분 | 기존 문서 (독립 게이트웨이) | 실제 구조 (2026-09-15 현재) |
|---|---|---|
| 프로세스 수 | 6개 독립 게이트웨이 | hermes-gateway.service 1개 + 7 worker |
| 메시지 수신 | 각 봇이 Telegram long polling으로 직접 수신 | 게이트웨이 single dispatcher가 분배 |
| 토큰 충돌 위험 | 서로 다른 PID/토큰으로 격리 | 공유 gateway 내 profile별 라우팅으로 격리 |
| 재시작 영향도 | 해당 봇만 영향 | 전체 7봇 동시 재시작 (단일 프로세스) |
| 상태 확인 | 각 프로필별 `ps aux \| grep gateway` | `systemctl status hermes-gateway.service` |

## 12개 봇 전체 구조 (2026-10-01 현재)

현재 운영 기준은 총 12개 Telegram 봇이다.

- 공유 게이트웨이 프로필 7개: `dispatch_bot`, `supervisor_bot`, `jiwoo_hermes_bot`, `jiwoo_investing_bot`, `hermes_gpt3_bot`, `hermes_gpt4_bot`, `hermes_gpt12_bot`
- 독립 브리지 5개: `hermes_antigravity_bot`, `hermes_antigravity2_bot`, `hermes_antigravity3_bot`, `hermes_antigravity4_bot`, `hermes_codex_bot`

`bot-worker.service`는 봇이 아닌 작업 큐·시세 처리 워커이므로 집계에서 제외한다.

| 번호 | 봇 | 서비스 | 방식 |
|---|---|---|---|
| 1~7 | 7개 Telegram 봇 | `hermes-gateway.service` | 게이트웨이 멀티플렉스 worker |
| 8~11 | Antigravity 1~4 | `hermes-antigravity[-2/-3/-4]-bot.service` | **독립 CLI 브릿지** (게이트웨이 미경유) |
| 12 | Codex | `hermes-codex-bot.service` | **독립 CLI 브릿지** (게이트웨이 미경유) |

Antigravity/Codex는 독립 브릿지로 유지됨. 이유: 세션 보호(AGENTS.md §1), 인터랙티브/비동기 특성, 게이트웨이 재시작 영향 범위 격리.

## 참고
- dispatcher(`telegram_dispatcher.py`)는 **발신 전용**으로 보임 (이 환경에서는)
- 수신은 게이트웨이가 long polling으로 직접 처리
- alerbot(dispatch_hermes_bot)은 발신만 하므로 게이트웨이 불필요
