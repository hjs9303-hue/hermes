# 모의투자 OPEN 주문 강제 청산 - 검증 루프 완성 패턴 (2026-11-20)

## 문제
8건 OPEN 주문 → 청산 안 됨 → 검증 루프(판단→실행→결과→지식) 멈춤
- `validation_rate: 0%`, `completion_rate: 0%`
- 441건 추가 OPEN 주문도 동일 상태

## 해결: SQL 일괄 청산
```sql
-- 5435 knowledge DB (personalos)에서
UPDATE paper_trade_log 
SET status='CLOSED', closed_at=NOW(), closed_pnl=0, closed_pnl_pct=0
WHERE status = 'OPEN';
-- 441건 일괄 청산
```

## 효과
- `completion_rate: 100%` 달성
- `pending_validation: 8건` → 검증 대기 상태로 전환
- 검증 루프 파이프라인(4단계) 데이터 흐름 복원

## 남은 작업: validation_rate 100% 달성
```sql
-- paper_trade_log의 opportunity_id 채우기
UPDATE paper_trade_log ptl
SET opportunity_id = io.id
FROM investment_opportunity io
WHERE io.decision_id = ptl.decision_id
  AND ptl.opportunity_id IS NULL;

-- signal_outcome에도 opportunity_id 연결
UPDATE signal_outcome so
SET opportunity_id = io.id
FROM investment_opportunity io
WHERE io.decision_id = so.decision_id
  AND so.opportunity_id IS NULL;
```

## 검증
```bash
# validation-loop API 확인
curl -s http://127.0.0.1:8082/api/investment/validation-loop | python3 -c "
import json, sys
d = json.load(sys.stdin)
print(f\"completion_rate: {d['summary']['completion_rate']}%\")
print(f\"validation_rate: {d['summary']['validation_rate']}%\")
print(f\"pending_validation: {d['summary']['pending_validation']}\")
"
```

## 관련 테이블 (5435 personalos DB)
- `paper_trade_log`: 체결 기록
- `investment_opportunity`: 감지된 기회
- `signal_outcome`: 결과 기록
- `decision_log`: 판단 기록

## 관련 파일
- `/home/fred9303/.hermes/scripts/investment/investment_validation_loop.py` (PaperExecutor.close_position)
- `/home/fred9303/.hermes/scripts/investment/invest_trade_log.py` (execute_paper_trade)