# SERVICE_OWNER_MAP — Hermes 서비스 소유권 매핑
> confirmed: 2026-09-15
> source: systemctl --user 실제 측정 + gateway-shared-migration-design-20260914.md

## 다음 세션 시작점

이 문서를 먼저 읽고, 아래 정본과 실제 systemd 상태를 기준으로 판단한다.

- 실행 소유권 정본: `governance/architecture/runtime_services.yaml`
- 장기 운영 계약: `governance/architecture/hermes_5y_contract.yaml`
- 지식 정본: `runtime/registry/SSOT_REGISTRY.yaml`
- LLM provider·모델 정본: `config/providers.yaml`
- LLM 라우팅 정본: `config/routing_preference.yaml`
- 운영 DB 접속 정본: `runtime/config/db5434.env`

필수 실측 명령:

```bash
systemctl --user --failed --no-legend
systemctl --user is-active hermes-gateway.service hermes-llm-proxy.service hermes-postgres.service
systemctl --user is-active hermes-news-collector.service hermes-news-consumer.timer
```

판단 규칙:

- 실행 중인 서비스와 이 문서의 현행 매핑이 다르면 코드를 고치지 말고 먼저 소유권을 재확인한다.
- `archive/`, `backup/`, `*.orig`, `*.bak`와 masked gateway unit은 실행 경로가 아니다.
- `hermes-antigravity-bot.service`는 세션 중 재시작하거나 kill하지 않는다.
- 실제 동작 확인 전 문서·파일 존재만으로 PASS 처리하지 않는다.

## 현재 핵심 실행 경로

| 기능 | 단일 실행 소유자 | 정본/주요 경로 | 현재 판정 |
|---|---|---|---|
| Telegram 멀티플렉스 | `hermes-gateway.service` | `gateway.main` | 정상 |
| 공통 운영 명령 | `hermes-gateway.service` 7개 worker + 독립 브릿지 5개 | `hermes-agent/gateway/slash_commands.py` + `services/runtime/status_command.py` | 전체 12개 봇 기준, 독립 브릿지는 서비스별 적용 |
| Antigravity bot | `hermes-antigravity-bot.service` | `profiles/hermes_antigravity_bot/bot.py` | 정상 |
| Codex bot | `hermes-codex-bot.service` | `profiles/hermes_codex_bot/bot.py` | 정상 |
| LLM proxy | `hermes-llm-proxy.service` | `scripts/llm_proxy.py`, port 18081 | 정상 |
| 뉴스 수집 | `hermes-news-collector.service` | `/opt/stacks/investment-os/watcher/main.py` | 정상 |
| 뉴스 처리 | `hermes-news-consumer.timer` → `hermes-news-consumer.service` | `services/telegram/run_news_consumer.sh` → `libs/core/news_consumer_v2.py` | 정상 |
| 운영 worker | `bot-worker.service` | `services/runtime/worker.py` | 정상 |
| 투자 결과 consumer | `decision-outcome.service` | `scripts/investment/decision_outcome_consumer.py` | 정상 |
| PostgreSQL | `hermes-postgres.service` | Docker pgvector, port 5434 | 정상 |
| Dashboard | `hermes-dashboard-web.service` | `services/runtime/dashboard/server.py` | 정상, collector 단절은 UNKNOWN |

위 표의 정상 판정은 2026-09-15 실측 기준이다. 다음 세션에서는 반드시 systemd 상태와 로그로 재확인한다.

## 데이터 소유권

### telegram_messages
- **5434 (hermes)**: 운영 테스트 메시지만 저장. channel_id 있음. 건수는 실행 시 DB에서 실측한다.
- **5435 (personalos)**: 지식 정본 telegram_messages. 실제 뉴스/금융 원본 메시지. channel_id 없음. 건수는 실행 시 DB에서 실측한다.
- **역할 규칙**: 5434는 운영 발신 테스트용, 5435는 지식 파이프라인 원본용. 이름이 같지만 역할이 다르므로 자동 전환/통합 금지.
- **dashboard 참조**: dashboard의 `telegram_messages_count`는 observatory_snapshots 경로를 통해 제공되어야 하나, collector가 현재 존재하지 않아 단절됨.
- **dashboard collector 상태**: `services/bot/observatory_snapshots/` 디렉터리 없음, collector 스크립트 없음. 복구 불가. dashboard는 UNKNOWN 상태로 표시됨.
- **dashboard 수정 금지**: frontend는 `단절`로 표시, `generate_latest.py`는 None 체크로 크래시 방지. collector 신규 개발 전까지 이 상태 유지.

## 현행 실행 매핑 (2026-09-15 고정)
- hermes-gateway.service -> gateway.main (7 worker 멀티플렉스)
  - Workers: supervisor_bot, hermes_gpt12_bot, hermes_gpt3_bot, hermes_gpt4_bot, jiwoo_investing_bot, jiwoo_hermes_bot, dispatch_bot
- hermes-antigravity-bot.service -> hermes_cli.main --profile ... antigravity run (독립 CLI 브릿지)
- hermes-codex-bot.service -> hermes_cli.main --profile ... codex run (독립 CLI 브릿지)
- hermes-llm-proxy.service -> scripts/llm_proxy.py
- hermes-dashboard-web.service -> services/runtime/dashboard/server.py
- hermes-executor-poller.service -> scripts/task_queue/task_queue_worker.py (현재 inactive)
- hermes-dailybrief-worker.service -> services/telegram/dailybrief_worker.py (현재 inactive)
- hermes-failure-notify@.service -> telefail notification
- hermes-postgres.service -> Docker pgvector

## 독립 브릿지 (게이트웨이 미경유)
- hermes-antigravity-bot.service -> hermes_cli.main --profile ... antigravity run
  - 게이트웨이 재시작 영향 없음
  - AGENTS.md §1 보호 대상
- hermes-codex-bot.service -> hermes_cli.main --profile ... codex run
  - 게이트웨이 재시작 영향 없음

## 공통 운영 명령 정본
- `/status`: gateway의 `GatewaySlashCommandsMixin._handle_status_command`와 독립 봇이 `services/runtime/status_command.py`를 사용한다.
- `/queue-status`·`/뉴스상태`: 기존 `/queue` 프롬프트 대기 명령과 충돌하지 않도록 gateway 공통 라우터에서 별도 제공한다.
- `/handoff`·`/인계`, `/incident`·`/장애`: gateway 공통 라우터와 독립 봇이 같은 runtime handoff·incident evidence를 읽는다.
- gateway 변경은 7개 worker 전체에 적용되며, 독립 봇의 `bot.py` 변경은 해당 서비스 재시작 전까지 Telegram 실응답이 미확인이다.

## 폐기/비활성 매핑
- hermes-gateway-*.service (7개): shared gateway 전환 후 mask, 원본 보존. 이 7개는 게이트웨이 worker 수이며 전체 봇 수가 아니다.
- hermes-cron-runner@* (5개)
- hermes-telegram-dispatcher.service [REMOVED]
- telegram-youtube-db-watcher.service [REMOVED]
- hermes-watcher.service [GHOST - no unit, use investment_watchdog.py via cron/timer]

## 참고
- `telegram_dispatcher.env`는 V1 명칭이지만 현재 공용 Telegram 발신 설정으로 사용 중.
  삭제/이동 금지. 실제 사용처는 `telegram_v2_maintenance_20260809.md` 참조.
- 폐기 매핑은 역사 기록으로 남기고, 현행 소유권 매핑과 분리 관리.
