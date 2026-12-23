# Strategy Weight Learning Algorithm

## 개요
투자 전략별 승률과 평균 손익을 기반으로 가중치를 자동 업데이트하여, 향후 판단 시 검증된 전략에 더 높은 가중치를 부여합니다.

## 데이터베이스 스키마

```sql
CREATE TABLE strategy_weights (
    strategy_id TEXT PRIMARY KEY,
    weight FLOAT DEFAULT 0.5,      -- 0.1 ~ 1.0 범위
    win_rate FLOAT DEFAULT 0.0,    -- 승률 (0.0 ~ 1.0)
    avg_pnl FLOAT DEFAULT 0.0,     -- 평균 손익률 (%)
    sample_count INTEGER DEFAULT 0, -- 표본 수
    updated_at TIMESTAMP DEFAULT NOW()
);
```

## 가중치 계산 공식

```
weight = clamp(0.1, 1.0, win_rate * 0.5 + (avg_pnl / 100) * 0.5)
```

### 구성 요소
- **승률 기여도 (50%)**: `win_rate * 0.5`
  - 승률 100% → 0.5 기여
  - 승률 50% → 0.25 기여
  - 승률 0% → 0 기여

- **평균손익 기여도 (50%)**: `(avg_pnl / 100) * 0.5`
  - 평균 +10% → 0.05 기여
  - 평균 0% → 0 기여
  - 평균 -10% → -0.05 기여

### 예시
| 전략 | 승률 | 평균손익 | 계산 | 가중치 |
|------|------|----------|------|--------|
| A (우수) | 80% | +15% | 0.8×0.5 + 0.15×0.5 = 0.475 | 0.475 |
| B (보통) | 55% | +2% | 0.55×0.5 + 0.02×0.5 = 0.285 | 0.285 |
| C (불량) | 30% | -8% | 0.30×0.5 + (-0.08)×0.5 = 0.11 → clamp | 0.10 |
| D (신규) | - | - | 기본값 | 0.50 |

## 업데이트 로직

```python
def update_strategy_weights():
    conn = get_db()
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        # 최근 30일 완료된 트레이드만 분석
        cur.execute("""
            SELECT 
                ptl.strategy_id,
                ptl.side,
                so.is_correct,
                so.pnl_1d_pct,
                COUNT(*) OVER (PARTITION BY ptl.strategy_id) as strategy_count
            FROM paper_trade_log ptl
            JOIN signal_outcome so ON ptl.trade_id = so.source_key
            WHERE ptl.status = 'CLOSED'
              AND ptl.closed_at >= NOW() - INTERVAL '30 days'
              AND so.is_correct IS NOT NULL
        """)
        trades = cur.fetchall()
        
        if not trades:
            return {"patterns": 0, "message": "분석할 트레이드 없음"}
        
        # 전략별 통계 집계
        strategy_stats = {}
        for t in trades:
            sid = t["strategy_id"] or "unknown"
            if sid not in strategy_stats:
                strategy_stats[sid] = {"wins": 0, "losses": 0, "total_pnl": 0, "count": 0}
            
            if t["is_correct"]:
                strategy_stats[sid]["wins"] += 1
            else:
                strategy_stats[sid]["losses"] += 1
            strategy_stats[sid]["total_pnl"] += float(t["pnl_1d_pct"] or 0)
            strategy_stats[sid]["count"] += 1
        
        # 가중치 계산 및 저장
        for sid, stats in strategy_stats.items():
            if stats["count"] < 3:
                continue  # 최소 표본 수 미달 시 스킵
            
            win_rate = stats["wins"] / stats["count"]
            avg_pnl = stats["total_pnl"] / stats["count"]
            
            # 가중치 계산: win_rate * 0.5 + (avg_pnl/100) * 0.5
            weight = max(0.1, min(1.0, win_rate * 0.5 + (avg_pnl / 100) * 0.5))
            
            cur.execute("""
                INSERT INTO strategy_weights (strategy_id, weight, win_rate, avg_pnl, sample_count, updated_at)
                VALUES (%s, %s, %s, %s, %s, NOW())
                ON CONFLICT (strategy_id) DO UPDATE SET
                    weight = EXCLUDED.weight,
                    win_rate = EXCLUDED.win_rate,
                    avg_pnl = EXCLUDED.avg_pnl,
                    sample_count = EXCLUDED.sample_count,
                    updated_at = NOW()
            """, (sid, weight, win_rate, avg_pnl, stats["count"]))
        
        conn.commit()
```

## 판단 시 가중치 활용 (향후 확장)

```python
def get_strategy_weight(strategy_id: str) -> float:
    """전략 가중치 조회 (없으면 기본값 0.5)"""
    conn = get_db()
    with conn.cursor() as cur:
        cur.execute("SELECT weight FROM strategy_weights WHERE strategy_id = %s", (strategy_id,))
        row = cur.fetchone()
        return row[0] if row else 0.5

def apply_weight_to_confidence(base_confidence: float, strategy_id: str) -> float:
    """기본 신뢰도에 전략 가중치 적용"""
    weight = get_strategy_weight(strategy_id)
    # 가중치 0.5 = 중립, 1.0 = +50%, 0.1 = -40%
    multiplier = 0.5 + weight  # 0.6 ~ 1.5
    return min(1.0, base_confidence * multiplier)
```

## 운영 파라미터

| 파라미터 | 값 | 설명 |
|----------|-----|------|
| 분석 기간 | 30일 | 최근 30일 완료 트레이드만 |
| 최소 표본 수 | 3건 | 3건 미만 시 업데이트 스킵 |
| 가중치 범위 | 0.1 ~ 1.0 | clamp 적용 |
| 업데이트 주기 | 1시간 | validation_loop에서 실행 |
| 승률/손익 가중치 | 50:50 | 동일 비중 |

## 모니터링 쿼리

```sql
-- 전체 전략 가중치 현황
SELECT 
    strategy_id,
    weight,
    win_rate,
    avg_pnl,
    sample_count,
    updated_at
FROM strategy_weights
ORDER BY weight DESC;

-- 저성과 전략 탐지 (가중치 < 0.3)
SELECT * FROM strategy_weights WHERE weight < 0.3;

-- 고성과 전략 탐지 (가중치 > 0.7)
SELECT * FROM strategy_weights WHERE weight > 0.7;
```

## 향후 개선 사항

1. **시장 국면별 가중치**: 상승장/하락장/횡보장 별도 가중치
2. **종목군별 가중치**: 대형주/중소형주/코인/ETF 별도 가중치
3. **시간 가중치**: 최근 거래일수록 높은 가중치 (지수 이동 평균)
4. **앙상블 가중치**: 여러 전략 조합 시 가중 평균