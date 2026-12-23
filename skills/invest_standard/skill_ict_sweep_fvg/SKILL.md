---
name: skill_ict_sweep_fvg
description: ICT 유동성 스윕 + MSS + FVG 되돌림 타점 해석 및 리스크 점검 (READ_ONLY)
version: 1.0.0
kill_switch: SKILL_ICT_SWEEP_FVG_V1 / SKILL_ENGINE_V1
---

# 실행 규칙
1. 모든 수치(entry, sl, tp, rr)는 `engine.py` 출력 JSON 값만 그대로 인용한다(재계산·추측 금지).
2. `rr < 2.0`이거나 `hard_veto`가 1개라도 켜져 있으면 무조건 "관망 권장"으로 판정한다.
3. 주봉 추세(`weekly_trend`)가 반대 방향이면 "역추세 스윕 주의(-15점, 비중 절반 이하 참고)"를 명시한다.
4. 출력은 ① 셋업 근거 1줄 ② 무효 조건(SL) 1줄 ③ 반대 시나리오 1줄로 3줄 이내 요약한다.

# 판정 순서 (3계층 Veto)
- Layer 0 하드 거부권이 먼저다. `VETO_PTP_TAX` / `VETO_EARNINGS_IMMINENT` / `VETO_WEIGHT_CAP` / `VETO_POOL_FLOOR` 중 하나라도 걸리면 차트 점수가 높아도 `⛔ 보류/경고`로 고정한다.
- Layer 1: 배당·VR·무한매수법 종목에서는 단기 ICT 신호가 거부권을 못 행사한다(참고 메모로만 접는다).
- Layer 2: 살아 있는 모듈이 2개 미만이면 점수를 숨기고 `LOW_COVERAGE`로 표시한다.

# 하지 말 것
- 수치를 다시 계산하거나 새 목표가를 만들지 않는다.
- `ok: false` 결과를 '신호 없음'으로 덮지 않는다. 실패는 실패로 보고한다.
- 스스로 주문하지 않는다(READ_ONLY).
