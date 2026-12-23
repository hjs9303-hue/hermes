# Decimal/Float Handling in PostgreSQL + Python

## 문제
PostgreSQL의 `NUMERIC` / `DECIMAL` 타입은 Python에서 `decimal.Decimal` 객체로 반환됩니다.
이 타입은 `float`이나 `int`와 직접 산술 연산 시 `TypeError` 발생합니다.

```python
# ERROR: unsupported operand type(s) for *: 'decimal.Decimal' and 'float'
from decimal import Decimal
cash = Decimal('100000000')  # DB에서 조회된 값
position_value = cash * 0.10  # TypeError!
```

## 해결 패턴

### 1. 즉시 float 변환 (권장)
```python
from decimal import Decimal

cash = Decimal('100000000')
cash_float = float(cash)  # 즉시 변환

position_value = cash_float * 0.10  # 정상 작동
expected_stop = float(price) * (1 + sl_pct/100)
```

### 2. DB 조회 시 변환 함수 사용
```python
def to_float(value):
    """Decimal/None 안전하게 float 변환"""
    if value is None:
        return 0.0
    if isinstance(value, Decimal):
        return float(value)
    return float(value)

# 사용
cash = to_float(portfolio.get("cash"))
price = to_float(row["price"])
```

### 3. 양방향 변환 유틸리티
```python
# libs/core/db_utils.py에 추가 권장
from decimal import Decimal
from typing import Union, Optional

Number = Union[int, float, Decimal, None]

def to_float(value: Number) -> float:
    """Any numeric type -> float (None-safe)"""
    if value is None:
        return 0.0
    return float(value)

def to_decimal(value: Number) -> Decimal:
    """Any numeric type -> Decimal (None-safe)"""
    if value is None:
        return Decimal('0')
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))

def safe_mul(a: Number, b: Number) -> float:
    """Safe multiplication returning float"""
    return to_float(a) * to_float(b)

def safe_div(a: Number, b: Number) -> float:
    """Safe division returning float"""
    b_f = to_float(b)
    return to_float(a) / b_f if b_f != 0 else 0.0
```

## 실전 적용 예시

### PaperExecutor에서 현금 계산
```python
def portfolio_status(self) -> Dict:
    # ...
    cash = to_float(row.get("cash"))  # Decimal -> float
    position_value = cash * self.config.position_size_pct
    quantity = position_value / to_float(price)
    expected_stop = to_float(price) * (1 + sl_pct/100)
```

### 투자 검증 러너에서 사용
```python
# validation_loop_runner.py
cash = float(portfolio.get("cash", 0))  # 명시적 변환
position_value = cash * self.config.position_size_pct
expected_stop = float(price) * (1 + self.config.default_sl_pct/100)
```

## 주의사항

| 상황 | 처리 |
|------|------|
| `None` 값 | `to_float(None) -> 0.0` |
| 음수 | 정상 처리 |
| 정밀도 손실 | `float`는 53비트 정밀도, 금융 계산 시 `Decimal` 유지 권장 |
| 대량 데이터 | 변환 오버헤드 미미 (마이크로초 단위) |

## 베스트 프랙티스

1. **DB 조회 직후 즉시 변환** - 후속 로직에서 타입 신경 안 쓰게
2. **유틸리티 함수 통일** - 프로젝트 공통 `to_float()` 사용
3. **타입 힌트 명시** - `Union[int, float, Decimal, None]` 사용
4. **테스트 케이스 추가** - Decimal, float, int, None 모두 테스트