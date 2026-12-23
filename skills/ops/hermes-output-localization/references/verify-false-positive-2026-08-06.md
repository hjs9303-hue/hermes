# Verify False Positive — 2026-08-06

## 현상

- `session_start_verify.py`가 `broken_symlinks_non_quarantine: FAIL` 출력
- 운영 보고가 `quarantine broken`으로 오해되어 Phase 3 확정이 잠시 보류됨

## 실제 원인

- 검증기가 `quarantine`·`archive` 경로만 제외하고 전체에서 broken 심링크를 검사
- 이 시점에는 profile-local broken 심링크가 0개였고, 검증기 출력도 이후 재실행에서 PASS로 바뀜
- 즉, **검증기 출력이 일시적으로 FAIL이었을 뿐, quarantine 자체가 깨진 것은 아님**

## 재발 방지 절차

1. `session_start_verify.py`의 FAIL 항목명을 그대로 사용하고, quarantine과 broken 심링크는 별도 항목으로 분리해서 보고한다.
2. 직접 `find /home/fred9303/.hermes -type l | grep -v '/quarantine/' | grep -v '/archive/' | while read -r l; do [ ! -e "$l" ] && echo "$l"; done`로 현재 broken 심링크 존재 여부를 재확인한다.
3. 실제 broken 심링크가 0개이면 검증기 출력을 오탐으로 기록하고, `/home/fred9303/.hermes/governance/evidence/runtime/verify_false_positive_YYYYMMDD.json`에 저장한다.
4. 용어표에 격리 내부/외부 깨진 심링크 구분을 추가한다.

## 용어 기준

- 격리 내부 깨진 심링크: quarantine 내부 의도적 깨짐, 검증 제외 대상
- 격리 외부 깨진 심링크: 운영 경로 실제 깨짐, 검증 대상

## 참고

- 용어표: `거버넌스/RULE/HERMES_TERMINOLOGY_TABLE.md`
- 검증 스크립트: `scripts/session_start_verify.py`
