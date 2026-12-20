---
유형: area
상태: 완료
검증상태: 검증완료
마지막검증일: 2026-09-06
재검증조건: []
다음행동: ""
근거: ["/home/fred9303/.hermes/analysis/technical"]
영향: ["analysis/technical canonical 경로 단일화"]
관련조사: ["investment-technical-analysis-e2e"]
관련의사결정: []
관련문제사건:
---

# analysis/technical canonical 구조 정리

**상태**: 완료 (2026-09-03)

## 결정
- 정본: `/home/fred9303/.hermes/analysis/technical/` (실제 디렉터리, 21개 .py)
- `libs/analysis/technical`는 완전 제거, 다시 만들지 않음
- `bot/libs/analysis/technical`는 대상 없음
- import 스타일: `from analysis.technical.*`만 사용

## 교정 내용
1. `analysis/technical` 자기 자신 심볼릭 링크 루프 제거 → 실제 디렉터리로 고정
2. `libs/analysis/technical` 심볼릭 링크 제거
3. `libs.analysis.technical.*` import 잔여 0개 확인
4. `analysis_path_sanity_check.py` 경로 기대값 수정 → 현재 구조와 일치
5. `scripts/validation/code_guard.py` 경로 참조 수정 → `analysis/technical/*` 기준
6. `HERMES_LANGUAGE_RULES.md` baseline hash 갱신

## 검증 결과
- `python3 -c "from analysis.technical.telegram_chart_handler import run_asset_analysis"` → IMPORT_OK
- `investment_morning_briefing.py` → 실행 성공, 텔레그램 전송 완료
- `investment_watchdog.py` → exit 0
- `session_start_verify.py` → 9개 항목 전원 PASS
- `preflight_verify.py` → PASS
- `analysis_path_sanity_check.py` → SANITY_CHECK:PASS

## 재발 방지
- `analysis/technical`는 절대 심볼릭 링크로 만들지 않음
- `libs/analysis/technical`는 다시 생성하지 않음
- `analysis_path_sanity_check.py`는 현재 구조 기준으로만 검증

## 다음 행동
- 필요 시 `analysis/technical` 경로 참조 시 `analysis_path_sanity_check.py` 결과 우선 확인
