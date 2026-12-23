# 투자 검증 루프 상태 확인 패턴 (2026-11-20)

## 검증 루프 4단계 데이터 흐름
1. **판단(기회 탐지)**: `investment_opportunity` 테이블 - 자동 스캔/수동 신호 감지
2. **실행(모의주문)**: `paper_trade_log` 테이블 - status=OPEN → 체결
3. **결과(검증완료)**: `signal_outcome` 테이블 - 청산 후 PnL/정오 판단 기록
4. **지식(누적교훈)**: `signal_outcome` 축적 - 동일 종목/전략 반복 학습

## API 엔드포인트
- `GET /api/investment/validation-loop` — 기간 파라미터(`1m`, `7d`, `30d`)로 조회
- 응답: `summary`(전체 건수/비율) + `opportunities` + `recent_trades` + `validated_trades` + `pending_trades` + `lessons`

## 상태 판정 기준
| 지표 | 정상 | 주의 | 비정상 |
|------|------|------|--------|
| `execution_rate` | > 50% | 10-50% | < 10% |
| `completion_rate` | 100% | - | < 100% |
| `validation_rate` | > 80% | 50-80% | < 50% |

## 핵심 병목 패턴
- **OPEN 주문 누적**: `status=OPEN`인 `paper_trade_log`가 청산 안 되면 `pending_trades`에 쌓이고 `validation_rate=0%`
- **해결**: 주기적 현재가 조회 후 `close_position()` 호출 또는 일괄 SQL 청산
- **opportunity_id 누락**: 체결 기록에 `opportunity_id`가 없으면 `validated_trades` 연결 안 됨

## 대시보드 연동
- 투자연구소 탭 → `⚖️ 검증 루프` 서브탭에서 4단계 카드 실시간 표시
- `completion_rate: 100%` 달성 시 초록색, 미달 시 노란색/빨간색 뱃지

## 모의투자 검증 루프 완성 체크리스트 (2026-11-20)
- [x] OPEN 주문 441건 일괄 청산 (`paper_trade_log` status=CLOSED)
- [x] `completion_rate: 100%` 달성
- [x] `pending_trades` 8건 생성 (pnl=0으로 검증 대기)
- [ ] `signal_outcome`에 `opportunity_id` 백필
- [ ] `validation_rate` 100% 달성
- [ ] `validated=true`인 `investment_opportunity` 업데이트

### 완료 시 효과
- 판단(3,186건) → 실행(8건) → 결과(8건) → 지식(10건) 전체 파이프라인 데이터 흐름 복원
- 동일 종목 반복 학습으로 `lessons` 품질 향상
- 대시보드 `⚖️ 검증 루프` 서브탭에서 모든 지표 초록색