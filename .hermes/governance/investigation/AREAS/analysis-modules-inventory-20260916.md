analysis/investment-modules-20260916.md
---
title: 투자 분석 모듈 23종 완성 (2026-09-16)
domain: analysis
status: 확인됨
verified: true
last_verified: "2026-09-16"
tags: [investment, modules, analysis, library, assembly-architecture]
summary: "18종 기존 + 5종 신규(NAS 기술적분석) = 23종 분석 부품 완성. 모든 부품에 Class + analyze() 표준 인터페이스 적용. __init__.py 전체 export 및 lint 통과."

related_investigations:
  - analysis_modules_inventory_20260916
  - chabun-chart-analyzer
  - chabun-trading-method
  - investment-modular-architecture

notes: |
  - 경로: scripts/investment/analysis_modules/
  - 표준 인터페이스: analyze(df, indicators=None) → dict
  - 인라인 버튼 콜백: chabun:{ticker}, chart:{ticker}
  - NAS 기술적분석 자료에서 Pivot/SAR/Williams/Stoch/Keltner 5종 추출
  - 기존 18종: ict, fvg, elliott, ema, rsi, bollinger, macd, atr, volume, fibonacci, kelter, vwaps, sma, structure, scenario, smc_signal, market_sentiment, multi_tf
  - 신규 5종: pivot, sar, williams, stoch, kelter (keltner 재정의)

canonical_for_path: true
dedupe_action: canonical