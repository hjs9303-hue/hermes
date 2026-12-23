# 차트 렌더링 표준

> 이 문서는 `chart_image.py`, `chart/renderer.py`, `chart/overlays/` 모듈의
> 최종 사용자 경험과 내부 정책을 단일 진실원(SSOT)으로 정의한다.
> 모든 차트 생성 코드는 이 표준을 따르고, 정책 변경은 이 문서를 먼저 업데이트한다.

## 1. 목표

- 5년 유지보수 가능한 모듈 구조
- 단순하고 헷갈리지 않는 상태·라벨 구조
- 한국어 우선, 자연스러운 용어 사용
- 복리 구조: 정책이 한 곳에 모여 있어 변경 영향 범위가 1개 모듈로 끝난다

## 2. 캐노니컬 경로

| 역할 | 경로 | 비고 |
|------|------|------|
| 정본 진입점 | `scripts/chart_image.py` | 사용자 요청 처리·데이터 조립·overlay 호출 |
| re-export shim | `scripts/chart/image.py` | `from chart.image import generate_chart` 호환용 |
| 렌더 정책 단일 진실원 | `scripts/chart/renderer.py` | 라벨·폰트·타임프레임·Y축 정책 |
| 오버레이 모듈 | `scripts/chart/overlays/` | 기능별 분리, `apply.py`에서 조립 |
| 테스트 | `scripts/tests/test_generate_chart_contract.py` | 계약 테스트 |

## 3. 모듈 책임 분리

### 3.1 chart_image.py (진입점)

- 데이터 조회: `realtime.hub.get_realtime()`
- 타임프레임별 데이터 보정: `days`, `period`, `interval`
- 표시 범위 제한: `display_bars` 적용
- 지표 계산: `chart.indicators.compute()`
- 오버레이 조립: `chart.overlays.apply_overlays()`
- 렌더 호출: `chart.renderer.render()` 위임
- **라벨·폰트·Y축 정책 코드를 직접 포함하지 않는다**

### 3.2 chart/renderer.py (렌더 정책)

- `style()`: 테마·한글 폰트 사전 설정
- `apply_price_axis()`: 왼쪽 `가격` 라벨, 숫자 눈금 보존, Y축 타이트화
- `_hide_extra_y_axes()`: 오른쪽·여분 Y축 라벨·눈금 제거, 메인 가격 축 보존
- `apply_korean_date_format()`: X축 날짜 한국어 표기
- `render()`: mpf.plot 호출 후 정책 적용까지 완료

### 3.3 chart/overlays/ (오버레이)

- 단일 진입점: `scripts/chart/overlays/apply.py`
- 개별 오버레이는 기능별 파일로 분리
- MA 범례: `5선`, `20선`, `40선`, `200선` (일/시간 단위 생략)
- 지지·저항: 한국어 라벨, 점선 스타일

## 4. 타임프레임별 표시 정책

| 타임프레임 | 최소 표시 봉 개수 | 규칙 |
|-----------|-----------------|------|
| 4h / 4H | 90 | `display_bars = max(days, 90)` |
| 1d / 1D | 100 | `display_bars = max(days, 100)` |
| 1w / 1W / 1wk / weekly | 52 | `display_bars = max(days, 52)` |
| 1M / monthly | 24 | `display_bars = max(days, 24)` |

**규칙**: 모든 타임프레임이 요청된 `days`에 맞춰 자동 조정되면서, 최소 가독성 개수는 보장한다. 4h만 과거 고정값을 쓰고 나머지는 요청값을 우선한다.

## 5. 한국어 라벨 표준

| 항목 | 표기 | 비고 |
|------|------|------|
| 차트 제목 | `{symbol} — {tf_label}` | 예: `SK하이닉스 — 일봉`, `NVIDIA — 4시간봉` |
| Y축 라벨 | `가격` | 왼쪽만, 오른쪽은 숨김 |
| X축 날짜 (일/주) | `{월}월 {일}일` | 예: `6월 15일` |
| X축 날짜 (4h) | `{MM}-{DD} {HH}:00` | 예: `06-15 14:00` |
| MA 범례 | `5선`, `20선`, `40선`, `200선` | `일`/`시간` 생략 |
| 지지 라벨 | `지지 {레벨}` | 한국어 |
| 저항 라벨 | `저항 {레벨}` | 한국어 |
| 거래량 | 완전 생략 | `volume=False`, 패널·라벨·눈금 모두 없음 |

## 6. Y축 정책

- 메인 가격 축: 숫자 눈금 보존, `가격` 라벨, 5% 여백
- 오른쪽·여분 axes: 라벨·눈금·offset 텍스트 완전 제거
- mplfinance 내부 재설정을 피하기 위해 `set_ylabel`은 `render()` 마지막에 적용

## 7. 폰트 정책

- 기본: `Noto Sans CJK KR`
- 폴백 순서: `NanumSquareNeo-bRg` → `NanumSquareRoundR` → `NanumBarunGothic`
- 적용 함수: `_set_korean_font()`
- `axes.unicode_minus = False`로 마이너스 기호 깨짐 방지

## 8. MA 색상 규칙

| 지표 | 색상 |
|------|------|
| sma5 | `#FF1744` |
| sma20 | `#FF9800` |
| sma40 | `#FFEA00` |
| sma200 | `#00E5FF` |

## 9. 차트 크기

- 기본: `figsize=(14, 7)`
- 레터박스·여백은 mplfinance 기본값 사용

## 10. symlink / import 정책

- `support_resistance.py`의 symlink loop는 importlib.util로 우회
- 오버레이는 `chart.overlays.*` 경로만 사용
- `analysis.technical.support_resistance` 직접 import 금지

## 11. 테스트 정책

- 계약 테스트: `scripts/tests/test_generate_chart_contract.py`
- 통과 항목: import, missing data 반환, valid data 경로 반환
- 비주얼 검증은 사용자 수동으로, "호출이 깨졌다"는 실패는 코드가 먼저 잡는 테스트 필수

## 12. 변경 규칙

- 정책 변경은 `chart/renderer.py`만 수정하고 `chart_image.py`는 호출만 한다
- 새로운 타임프레임 추가는 `render()`의 `tf_label` 매핑과 `chart_image.py`의 `display_bars` 규칙을 함께 업데이트한다
- 문서·코드·테스트는 함께 변경하고, 문서만 먼저 쓰지 않는다
