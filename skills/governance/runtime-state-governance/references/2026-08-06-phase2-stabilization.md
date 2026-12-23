# Phase 2.5 Stabilization — 2026-08-06

## 변경
- profile_boundary_check.py: 기준선-create / 기준선-check 모드 추가
- 기준선 저장 위치: 런타임/증거/검증/profile_boundary_baseline_20260806.json
- current_state.yaml: session_start_verify 실행 후 자동 갱신
- Evidence Lifecycle Manager: evidence_생명주기_manager.py 추가, 기본 scan+추천 모드

## 정책
- Soft Warning: Critical만 exit 2, Warning은 기록+관찰
- migration: frozen
- evidence_auto: false

## 기준점
- 기준선: 27건 -> 21건 (런타임 profile-local 허용 정책 반영)
- 분류: B-class (구형 migration)

## 교훈
- 기준선 없이 전체 migration을 시작하면 "기존 위반"과 "신규 위반"을 구분할 수 없다.
- 런타임 경로는 위치가 아니라 데이터 소유권으로 판단해야 한다.
