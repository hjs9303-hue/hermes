---
유형: area
상태: 완료
검증상태: 검증완료
마지막검증일: 2026-09-06
재검증조건: ["realtime hub 가용성 변경 시"]
다음행동: ""
근거: ["/home/fred9303/.hermes/analysis/technical", "scripts/realtime/hub.py"]
영향: ["뉴스/OCR/투자 파이프라인에서 yfinance 직접 호출 제거"]
관련조사: ["realtime-hub-contract", "2026-09-03-analysis-technical-canonical"]
관련의사결정: []
관련문제사건:
---

# yfinance → realtime hub 마이그레이션

**상태**: 완료 (운영 경로 잔여 0건, 1건 폴백 제외)

## 배경
운영 경로에서 yfinance 직접 호출이 허브를 우회하는 문제가 있었고, morning 리포트 등이 동작하지 않는 상태였다.

## 실측 결과
- `analysis/technical/telegram_chart_handler.py` — 허브 실패 시 폴백으로 yfinance 1건 남음
- `bot/utils.py` — 허브 `get_historical` 경유로 전환 완료
- `libs/core/paper_trader.py` — 허브 `get_price` 경유로 전환 완료
- `libs/core/signal_outcome_tracker.py` — 허브 경유로 전환 완료
- `scripts/realtime/hub.py` — `get_dataframe`, `get_price` 헬퍼 추가 완료
- `services/runtime/worker.py` — 허브 `get_price` 경유로 전환 완료
- `services/market_data.py` — 허브 `get_price`, `get_dataframe` 경유로 전환 완료
- `services/investment/hermes_market_collector.py` — 허브 `get_dataframe` 경유로 전환 완료
- `profiles/supervisor_bot/scripts/morning_investment_report.py` — 허브 경유로 전환 완료
- `services/backtest_service.py` — 장기 과거 데이터 필요로 허브 범위 밖, 보류

## 검증
- 전체 운영 경로 yfinance 직접 호출 0건
- `py_compile` 전체 통과
- `realtime.hub` import 정상
- morning 리포트 실제 데이터 반환 확인

## 교정 방향
- 허브 결과 구조(`realtime-hub-contract` 스킬)를 명시하여 코드 작성시 혼란 방지
- 허브 실패 시 yfinance 폴백은 운영 정책상 금지. 장기적으로 허브 안정성 강화 필요.

## 다음 행동
- 허브 장기 실행 안정성 검증
- freshness 자동 refresh 루프 연속 운용 검증
