# Realtime Hub Pattern

세션에서 검증된 단일 창구 실시간 연동 패턴.

## 정본 파일
- `scripts/realtime/market_data.py` — 외부 API 단일 진입점
- `scripts/realtime/hub.py` — 캐시·구독·일괄 조회
- `scripts/realtime/db.py` — 5434 저장
- `scripts/realtime/freshness.py` — 신선도 검증 루프
- `scripts/realtime/gateway.py` — HTTP 읽기 창구
- `scripts/realtime/cli.py` — 상태/검증/갱신 CLI

## 필수 메타데이터
모든 데이터 포인트는 다음을 포함해야 한다:
- `collected_at`, `source`, `source_time`, `latency_ms`
- `status`, `previous`, `change`, `change_pct`

## 마이그레이션 규칙
기존 직접 API 호출 함수를 허브로 전환할 때:
1. 기존 시그니처 유지
2. 내부에서 `get_realtime(...)`으로 위임
3. 호출자 전체를 한 번에 바꾸지 말고 정본 함수만 수정

## registry 키
- `realtime_hub_canonical`
- `realtime_collector_canonical`
- `realtime_db_canonical`
- `realtime_freshness_canonical`
- `realtime_gateway_canonical`
- `realtime_cli_canonical`

## 주의
`gateway.py`를 세션 외부에서 실행할 때는 `sys.path`에 Hermes `libs`, `services`, `scripts`를 추가해야 한다.