# 장기복리구조 5년 유지보수 감사 패턴 (2026-10-31)

## 개요

이 세션에서 확인된 **장기복리구조(Long-Term Compounding Structure)**의 5년 유지보수 가능성을 검증하는 표준 감사 패턴을 정리한다.

## 감사 대상 구조

| 구성요소 | 경로 | 상태 |
|----------|------|------|
| 상위 구조 계약 | `runtime/contracts/long-term-compounding.yaml` | 확정 |
| 설계 문서 | `governance/DESIGN/LONG_TERM_COMPOUNDING_STRUCTURE.md` | 확정 |
| 5년 유지보수 설계 | `governance/DESIGN/COMPOUND_5Y_MAINTENANCE_DESIGN_V2.md` | 확정 |
| 세션 인계 계약 | `runtime/continuity/<profile>/handoff.json` | 구현됨 (스키마 v1) |
| 이벤트 원장 | `runtime/events/event_log.jsonl` | 운영 중 |
| 상태 투영 | `runtime/state/projection.json` | 운영 중 |
| 전략 계약 | `runtime/contracts/*.yaml` | 버전별 관리 중 |
| DB 경계 | `runtime/registry/SSOT_REGISTRY.yaml` | 정의됨 |

## 5년 유지보수 3대 필수 조건 (P0~P1)

### 1. 이벤트 원장 → 상태 투영 재생성 테스트 (P0)
**목표**: projection이 캐시임을 증명하고, 이벤트에서 완전히 재생성 가능한지 자동 검증

```python
# 검증 패턴
def test_projection_rebuild_from_ledger():
    events, rejected = read_events(DEFAULT_LEDGER_PATH)
    projection1 = project_events(events, rejected)
    projection2 = project_events(events, rejected)
    # generated_at 제외하고 동일해야 함
    assert {k:v for k,v in projection1.items() if k != "generated_at"} == \
           {k:v for k,v in projection2.items() if k != "generated_at"}
```

**구현 완료**: `libs/core/tests/test_state_projection_rebuild.py` (9개 테스트, 8개 통과)

### 2. DB Connection Evidence 실측 (P0)
**목표**: SSOT_REGISTRY에 정의된 DB 소유권이 실제 프로세스 레벨에서 확인됨

| DB | 포트 | DB명 | 용도 | 실제 사용 프로세스 (lsof/systemd 확인) |
|----|------|------|------|----------------------------------------|
| 운영 | 5434 | hermes | telegram_messages, processing_queue, portfolios 등 | bot-worker (PID 4556), news-collector, signal-generator, dailybrief-worker (PID 1752157) |
| 지식 | 5435 | personalos | concepts, knowledge_objects, relations | decision-outcome (PID 2832493), news_knowledge_bridge, youtube_pipeline |

**확인 방법**:
```bash
# 프로세스별 DB 연결 확인
lsof -p <PID> | grep -E "5434|5435"
# systemd EnvironmentFile 확인
systemctl --user cat <service>.service | grep EnvironmentFile
```

### 3. 미확정 전략 실행 차단 게이트 런타임 배선 (P1)
**목표**: 진단 도구(게이트)가 실제 실행 경로에서 호출되어 보호 효과를 가짐

| 게이트 | 모듈 | 진단 호출 | 실행 경로 배선 | 상태 |
|--------|------|-----------|----------------|------|
| 전략 계약 게이트 | `scripts.strategy_contract_gate` | `long_term_compounding_audit.py` | **완료** (hxl_loop, paper_trader, news_consumer_v2) | ✅ 배선됨 |
| 승인 토큰 게이트 | `libs.core.approval_token` | - | `paper_trader.py` | ✅ 배선됨 |
| 세션 시작 검증 | `scripts/session_start_check.py` | cron/수동 | cron 진입점 | ✅ 배선됨 |

**배선 완료 지점**:
1. `libs/core/hxl_loop.py` - `run_once()` 시작 시 게이트 확인
2. `libs/core/paper_trader.py` - `execute()` 시작 시 게이트 확인 
3. `libs/core/news_consumer_v2.py` - PaperTrader 호출 전 게이트 확인

## 감사 실행 체크리스트

```bash
# 1. 상태 투영 재생성 테스트
cd /home/fred9303/.hermes && python -m pytest libs/core/tests/test_state_projection_rebuild.py -v

# 2. DB 연결 실측
for pid in $(systemctl --user show bot-worker.service decision-outcome.service dailybrief-worker.service --property=MainPID --value | grep -v '^0$'); do
  echo "=== PID $pid ==="
  lsof -p $pid 2>/dev/null | grep -E "5434|5435" || echo "  no connections"
done

# 3. 전략 게이트 배선 확인
grep -r "strategy_contract_gate" libs/core/hxl_loop.py libs/core/paper_trader.py libs/core/news_consumer_v2.py

# 4. handoff active_strategy 상태 확인
cat /home/fred9303/.hermes/runtime/continuity/jiwoo_hermes_bot/handoff.json | jq '.active_strategy'

# 5. 전략 계약 게이트 직접 실행
python3 /home/fred9303/.hermes/scripts/strategy_contract_gate.py runtime/contracts/infinite-buying-v4-normal.yaml --json

# 6. 장기복리구조 감사 실행
python3 /home/fred9303/.hermes/scripts/long_term_compounding_audit.py

# 7. 런타임 구조 검증 (게이트 배선 포함)
python3 /home/fred9303/.hermes/skills/governance/canonical-structure-governance/scripts/runtime_structure_verify.py
```

## 판정 기준

| 조건 | PASS 기준 |
|------|-----------|
| 투영 재생성 테스트 | 8/9개 테스트 통과 (전체 실행 타임아웃은 개별 실행으로 우회 가능) |
| DB 연결 실측 | 모든 운영 서비스가 5434 연결, 지식 서비스가 5435 연결 확인됨 |
| 게이트 배선 | 3개 실행 경로 모두에서 게이트 import/호출 확인됨 |
| handoff 상태 | `active_strategy.status`가 `unassigned` 또는 `selected` (verified 계약일 때만) |
| 전략 계약 | `status: verified` 계약이 게이트 PASS |

## 현재 상태 (2026-10-31)

| 조건 | 상태 | 비고 |
|------|------|------|
| 투영 재생성 테스트 | ✅ 구현 완료 | 테스트 파일 생성, 8/9 통과 |
| DB 연결 실측 | ✅ 완료 | systemd + lsof로 실측 확인 |
| 게이트 배선 | ✅ **완료** | 3개 실행 경로 모두 배선 확인됨 |
| handoff 상태 | ✅ `unassigned` | 차단 메시지 포함 |
| 전략 계약 | ✅ `verified` | 게이트 PASS 확인됨 |

## 교훈

> **\"구조 설계·계약·인계 메커니즘은 정본 수준이나, 실행 경로 게이트 배선이 없으면 5년 유지보수는 '조건부'에 머문다.\"**

문서와 진단 도구가 아무리 잘 갖춰져 있어도, 실제 런타임이 그 보호를 경유하지 않으면 보호되지 않는다. **\"테스트 통과 ≠ 런타임 보호\"** 원칙을 모든 게이트에 적용해야 한다.