# V2 Design Documents

Actual V2 design documents from Jiwoo Hermes Bot session (2026-08-07).

## SYSTEM.md

```markdown
# SYSTEM.md

## 존재 이유
텔레그램 봇 여러 개를 안정적으로 운영하는 운영체제.
여기서 봇은 인터페이스일 뿐이고, 실제로는 Service 조합이 다름.

## 하지 않는 것
* 같은 데이터를 여러 곳에 저장하지 않는다.
* 파일 배치 방식을 핵심 설계에 포함하지 않는다.
* 기존 구조를 유지하기 위해 자동화를 추가하지 않는다.
* 프로필별로 스킬/거버넌스/심링크 계층을 만들지 않는다.
* 새 봇을 위해 기존 파일을 복사하지 않는다.

## 성공 기준
6개월 동안 혼자 운영해도 구조를 손댈 일이 거의 없다.
새 텔레그램 봇을 추가할 때 기존 파일을 거의 수정하지 않고 YAML만 추가한다.
같은 설정이나 정책이 두 군데 이상 존재하지 않는다.
새 기능을 추가해도 디렉터리 구조를 바꿀 필요가 없다.
운영 중 심링크 복구, 동기화 크론, 드리프트 감시 같은 "구조 유지용 기능"이 계속 늘어나지 않는다.
1년 후 새로 합류한 사람이 30분 안에 전체 구조를 이해할 수 있다.

## 핵심 규칙
1. 봇은 디렉터리가 아니라 설정이다.
2. 정체성은 복제될 수 없다.
3. 모든 Service는 기본적으로 공용이다.
4. 새 기능은 기존 구조를 수정하지 않고 추가할 수 있어야 한다.
5. 개념은 꼭 필요할 때만 도입한다.
```

## SERVICES.md

```markdown
# SERVICES.md

현재 헤르메스가 실제로 수행하는 서비스.
각 서비스는 독립적으로 존재하며, 봇은 서비스를 조합한 워크플로이다.

| Service | 현재 존재 증거 | 설명 |
| ------- | -------------- | ---- |
| Telegram | gateway profile_routes, telegram_channels.json | 메시지 전송, 봇 라우팅 |
| Market | capabilities/toss-invest-api.yaml | 시장 데이터 수집 및 분석 |
| Investment | investment 엔진, decision_trace, execution_guard | 투자 판단 및 실행 |
| News | 뉴스 파이프라인 | 뉴스 수집 및 필터링 |
| AI | model_os, LLM 호출 | LLM 추론, 응답 생성 |
| Monitor | supervisor_bot, health/, quarantine | 상태 감시, 장애 보고 |
| Knowledge | knowledge/, nas_learnings/, governance/knowledge/ | 지식 저장 및 검색 |
| Memory | profiles/*/memories/, MEMORY.md | 세션/사용자/지식 메모리 |
| Scheduler | profiles/*/cron/jobs.json | 워크플로 스케줄 실행 |
| Secrets | auth.json 여러 경로 분산 | 토큰/인증/보안 정보 |
```

## RESOURCES.md

```markdown
# RESOURCES.md

실제로 확인된 데이터 자원과 소유/변경 규칙.

| Resource | 현재 상태 | 생성자 | 변경 가능 | 여러 개 존재 가능 |
| -------- | -------- | ------ | -------- | ---------------- |
| Telegram Token | auth.json이 profiles/*/에 분산 | 운영자 | 거의 없음 | 아니오 |
| Bot Config | config.yaml 7개가 거의 동일 | 운영자 | 예 | 아니오 |
| Telegram Channel | telegram_channels.json이 profiles/*/에 분산 | 운영자 | 예 | 아니오 |
| Model Config | model_catalog.json, provider_models_cache.json이 각 프로필에 중복 | 시스템 | 예 | 아니오 |
| Cron Jobs | jobs.json이 11개 cron/에 분산 | 운영자/시스템 | 예 | 아니오 |
| Gateway State | gateway_state.json이 각 프로필에 중복 | 시스템 | 예 | 아니오 |
| SSOT Registry | SSOT_REGISTRY.yaml이 3곳에 존재 | 시스템 | 예 | 아니오 |
| Policy | CANARY_POLICY, ALERT_SUPPRESSION_POLICY가 shared와 profile-local에 중복 | 운영자 | 예 | 아니오 |
| Knowledge | knowledge/와 nas_learnings/로 분산 | 시스템/사용자 | 예 | 예(문서별) |
| State | runtime/, processes.json, gateway_state.json | 시스템 | 예 | 예(봇별) |
| Skills | skills/와 profiles/*/skills로 분산 | 운영자 | 예 | 아니오 |
| Logs | logs/, profile-local logs/ | 시스템 | 예 | 예(시간별) |
| Backups | profiles/*/backups/에 40+ 디렉터리, 규칙 없음 | 시스템 | 예 | 예(시점별) |
```

## BOT_MODEL.md

```markdown
# BOT_MODEL.md

## 봇이란
봇은 디렉터리가 아니다. 봇은 설정 데이터이다.

```yaml
bots:
  investment:
    telegram_chat: xxxxx
    workflows:
      - market
      - news
      - ai
      - telegram
    enabled_services:
      - market
      - news
      - ai
      - telegram
```

## 봇 추가 절차
1. `bots.yaml`에 봇 정의 10~15줄 추가
2. 필요한 Resource만 등록 (예: telegram_chat, api_key)
3. 끝

절차가 더 이상 없다. 디렉터리 생성, 파일 복사, 심링크 연결, cron 복사는 없다.

## 금지
* 새 봇을 위해 기존 디렉터리를 복사하지 않는다.
* 새 봇을 위해 기존 설정 파일을 복사하지 않는다.
* 프로필별 SOUL, RULE, policy를 복사하지 않는다.
* 기존 구조를 수정하지 않고 YAML에만 추가한다.
```

## RULES.md

```markdown
# RULES.md

V2 설계의 금지/허용 규칙.

## 금지
* ❌ 프로필별 스킬
* ❌ 프로필별 거버넌스
* ❌ 디렉터리 심링크
* ❌ 동일 파일의 복사본
* ❌ 동기화 크론
* ❌ 자동 복구 스크립트(구조 문제를 덮는 용도)
* ❌ shared와 local을 구분하기 위한 별도 계층
* ❌ 새 봇을 위해 기존 파일을 복사하는 방식

## 허용
* ✅ 봇 설정은 YAML 데이터
* ✅ Service는 공용
* ✅ Resource는 단일 위치
* ✅ State는 Service별로 분리 가능
* ✅ Schedule은 Workflow 단위

## 개념 추가 심사
새로운 개념을 도입하려면 다음을 모두 통과해야 한다.
1. 기존 개념으로 설명이 안 되는가?
2. 2개 이상의 서비스가 공통으로 사용하는가?
3. 1년 뒤에도 유지될 개념인가?
4. 이름을 붙일 가치가 있는가?
한 개라도 NO면 도입하지 않는다.
```

## INVENTORY.md

```markdown
# INVENTORY.md

현재 헤르메스 기능 실측 기반 분류.

## A급: 그대로 보존
- 투자 판단 → Investment
- 뉴스 수집 → News
- NAS 학습 파이프라인 → Knowledge
- Telegram 전송/라우팅 → Telegram
- Health Score/Monitor → Monitor
- Evidence/Decision Trace → Monitor/Investment
- LLM 호출 → AI
- Memory → Memory
- Cron 실행 → Scheduler
- Secrets 관리 → Secrets

## B급: 재배치 후 가져감
- Cron 스케줄러 → Service별 schedule
- Registry/SSOT → Resource Catalog
- Governance → SOUL.md 단일 + RULES.md
- Memory → Resource 기반
- Skill/Plugin → 공용 Service
- Auth → resources/secrets/
- Config → resources/config/ 단일
- Gateway → services/telegram/
- State → state/

## C급: 폐기
- 심링크 감사, 드리프트 감시, 동기화 크론
- 프로필별 스킬/거버넌스/인증
- 백업 폭증, quarantine cascade
```

## MIGRATION_MAP.md

```markdown
# MIGRATION_MAP.md

현재 헤르메스 코드/자산을 V2 Service/Resource로 매핑하는 기준.

## Service 매핑 핵심
- hermes-agent/adapters/telegram.py → telegram
- hermes-agent/gateway/dispatcher.py → telegram
- governance/scripts/health_score.py → monitor
- governance/runtime/execution_kernel.py → runtime
- hermes-agent/agent/learning_graph.py → knowledge
- core/event_writer.py → runtime

## Governance 처리
- SSOT_POLICY → RULES
- prevention_rules → monitor service policies
- operation manual → SYSTEM.md + RULES.md
- constitution.md → SOUL.md
- scripts/*_ssot_check.py → 폐기
- scripts/symlink_lifecycle_manager.py → 폐기

## Skills 처리
- skills/shared/* → services/common/
- skills/ops/* → services/monitor/
- profiles/*/skills/* → bots/*.yaml의 enabled_services

## 폐기 명확화
- symlink audit, drift watcher, sync cron
- profile backup, restore chain
```

## GAPS.md

```markdown
# GAPS.md

V2 설계 5개 문서로 현재 헤르메스를 설명할 때 나오는 공백.

1. 실행 환경 없음 → V2 runtime 구조 필요
2. 코드 이식 경로 없음 → MIGRATION_MAP.md로 해결
3. 데이터 마이그레이션 없음 → 마이그레이션 규칙 필요
4. Telegram Gateway 연동 없음 → 연동 규칙 필요
5. Cron 실행 러너 없음 → 실행 규칙 필요
6. 현재 구조와 V2의 병행 규칙 없음 → 병행 규칙 필요
```
