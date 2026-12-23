# Hermes DB Topology (FACT 지도 — 2026-07-11 라이브 실측)

> 출처: Audit Cycle 1 + D2-3 실증. `hermes-런타임-audit-cycle` 스킬의 references.
> 지우님 원칙: 예상≠증거. 아래는 모두 라이브 실측으로 확정된 FACT.

## PostgreSQL 인스턴스 4개 (host: 5432/5433/5434/5435)

| 포트 | 실체 | 소유/사용처 | Hermes 관계 |
|---|---|---|---|
| 5432 | `postgres-db` 컨테이너 | 범용 (n8n, investment-watcher도 사용) | Hermes 직접 사용 아님 (다른 앱 공용) |
| 5433 | `investment_memory_system-db-1` (postgres:15, db=`im_db`, user=`im_user`) | **별개 프로젝트 `investment_memory_system`** (`/home/fred9303/investment_memory_system`) | ❌ Hermes 참조 0. Hermes 투자 DB 아님. 앱 컨테이너 부재로 비활성. 네트워크 `investment_memory_system_default` 단독 |
| 5434 | `hermes_pgvector` (pg16+vector) | **Hermes 코어 운영** | ✅ Hermes 실연결. `.env`+2 systemd unit(`hermes-worker-v2`,`hermes-wal`) 단일 수렴. Drift Guard 대상. socket 미노출(TCP only)→비번 없이 read-only 테이블 직접 못 봄 |
| 5435 | 호스트 로컬 PG (`personalos`, user=`osuser`) | **Hermes 운영 alert 전용** | ✅ `bot/alerts/alert_base.py:21`, `bot/alerts/alert_db_auth.py:41,63`, `bot/monitor_and_alert.sh:53` 실제 참조. timer 기반 주기 실행이라 상시 `ss` 연결 0 (orphan 아님) |

## 컨테이너/프로젝트 소유자 (docker inspect Labels 핵심)

- `investment_memory_system-db-1` → project=`investment_memory_system`, working_dir=`/home/fred9303/investment_memory_system` (Hermes 아님)
- `investment-watcher` → project=`investment-os`, working_dir=`/opt/stacks/investment-os`, DB=`postgres-db:5432/personalos` (5433 아님, Hermes 아님)
- `vibe-trading-vibe-trading-1` → unhealthy 상태, Hermes 무관
- `hermes_pgvector` → Hermes 코어

## 봇/워커 (live PID 예시, 구조는 동일)

- 5 Telegram 게이트웨이 모두 직접 프로세스로 구동 (`hermes_cli.main --profile <bot> gateway run`), systemd 밖 → `systemctl` dead≠장애
- `jiwoo_investing_bot` = 실제 투자 입력 수신 게이트웨이 (5434 관측 기록만)
- `hermes_investment_worker.py` = 5434 `events`/`decision_log` 관측 워커 (투자 DB writer 아님)
- `hermes_investment.service`(dead) = 워커 실행용 unit 잔재, runtime과 생명주기 분리
- `hermes-gateway-v2.service`(빈 파일) = 유령 unit

## 결론 (Architecture v2에 미친 영향)

- 운영 OS = 5434(코어) + 5435(alert) — 이미 2-DB 분산
- 투자 OS = **전용 DB 없음** → 신규 생성 필요 (5433은 대상 아님)
- 5432/5433 = Hermes 관할 밖 별개 프로젝트
