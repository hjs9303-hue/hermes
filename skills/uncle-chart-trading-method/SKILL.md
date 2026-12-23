---
name: uncle-chart-trading-method
description: "Use when analyzing crypto, commodities, or equities using 투자삼촌 (차트쟁이 삼촌, uncle_chart777) SMC/ICT-based Price Action trading rules, including Liquidity Sweep (유동성 흡수), FVG/IFVG (Fair Value Gap), Order Block (OB), CISD (Change in State of Delivery), MSS (Market Structure Shift), and multi-timeframe BIAS alignment."
index_description: "투자삼촌(uncle_chart777)의 1년봉/달봉 BIAS, 주봉/일봉 유동성(Liquidity) 스윕, FVG/OB 지지저항, 4시간봉 CISD/MSS 진입 컨펌, 몸통 마감(Body Close) 기준 손익비 시나리오 매매법을 적용하는 표준."
trigger:
  - 투자삼촌
  - "삼촌 매매법"
  - "차트쟁이 삼촌"
  - uncle_chart777
  - "SMC 유동성 스윕 매매"
  - "FVG 지지저항 매매"
  - "CISD 타점"
category: investment
metadata_version: 2
status: "L2 (Production Ready)"
related_skills:
  - chabun-nam-trading-method
  - fvg-chart-analysis
  - investment-chart-report-contract
  - technical-analysis-output-contracts
  - investment-telegram-delivery
  - investment-chart-generation
---

# 투자삼촌 (차트쟁이 삼촌) 매매법

Trigger: 사용자가 "투자삼촌", "삼촌 관점", "uncle_chart777 스타일", 또는 SMC/ICT 유동성(Liquidity)·FVG·OB·CISD 기반 실전 차트 분석을 요청할 때.  
Behavior: 상위 시간대(1년봉/달봉)부터 하위 시간대(4시간봉)까지 탑다운으로 내려오며, 유동성 흡수(Sweep)와 캔들 몸통 마감(Body Close)을 기준으로 2가지 대응 시나리오를 수립하여 설명한다.

---

## 1. 핵심 매매 철학

> "올랐다, 맞았다, 했제가 중요한 게 아닙니다.  
> **왜 그 자리를 봤는지, 어떤 유동성을 흡수했는지, 어디서 반응이 나왔는지, 어디가 깨지면 관점을 버려야 하는지** 그 과정을 보는 게 핵심입니다."

* **방향을 예단하지 않는 시나리오 매매**: 상단 유동성과 하단 유동성 중 시장이 어느 쪽을 먼저 흡수하는지 관찰하고, 그에 맞추어 미리 세워둔 시나리오 1 또는 시나리오 2로 대응한다.
* **떨어지는 칼날 매수 금지, 추격 매수 금지**: 급락했다고 바로 사지 않고, 핵심 유동성 구간 지지와 하위 시간대(4H) 추세 전환을 확인한 후 진입한다.
* **과정 중심의 리스크 관리**: 진입 전에 반드시 무효화 기준(몸통 이탈 마감선)과 분할 익절(1차 TP/2차 TP)을 확정한다.

---

## 2. 시간대별 탑다운 분석 체계 (HTF → LTF)

1. **1년봉 (1Y) & 달봉 (1M) — 장기 BIAS 확립**:
   - 시장의 큰 물줄기(상승 BIAS vs 하락 BIAS)를 정의.

> 상세 예시·절차 전체는 `references/detail.md` 참고 (`safe_read.py`로 필요한 줄만 읽기).
