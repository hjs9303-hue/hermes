# 차트 최종 레이아웃 게이트 2026-09-22

상태: 검증완료

## 정본

- 렌더러: `scripts/investment/stock_technical_report_engine.py`
- 최종 보정: `scripts/chart/layout.py::finalize_chart_layout`
- 감사: `scripts/chart/layout_audit.py`

## 근거

`tight_layout()` 뒤 보정하지 않으면 일부 종목의 가격 라벨이 다시 충돌했다. 모든 7개 렌더러를 저장 직전 최종 게이트로 수렴했고, 대표·극단 밀집 표본 56개 차트에서 충돌 0건을 확인했다.

## 경계

데이터 미수신은 렌더링 실패이며 레이아웃 충돌과 별도로 기록한다. 수동 카드·캔들·가격선은 자동 이동 대상이 아니다.
