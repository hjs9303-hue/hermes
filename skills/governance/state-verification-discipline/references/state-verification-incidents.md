# State Verification Incidents

실제로 발생한 "보고된 상태 ≠ 실제 상태" 사례 모음.

## Incident 1: Calibration 연결률 100% → 실제 46.7%

**보고**: 2026-08-06 세션에서 "Decision→Outcome→Calibration 연결률 100%" 보고

**실제**: 14/30 = 46.7%

**원인**: calibration은 `calibration.jsonl`에 별도 저장되고, YAML에는 `calibration` 키가 없다. YAML 키만 확인해서 0%로 오측정한 후, 잘못된 보정으로 100%로 오보고함.

**교정**: `calibration.jsonl`과 trace YAML을 교차확인한다.

## Incident 2: unknown 경험 0개 → 실제 15개

**보고**: "unknown 0개 — build_index() 수정으로 자동 정리"

**실제**: 15개 unknown 존재

**원인**: build_index() merge 로직이 trace_id 기준인데, unknown은 trace_id가 없어서 덮어쓰기 방지 로직이 작동하지 않음.

**교정**: unknown 경험의 source.type을 정규화한다.

## Incident 3: PREV 관찰 2개 → 0개

**보고**: "PREV 관찰 2개"

**실제**: 2개 존재 (키 참조 오류로 0개 표시)

**원인**: `data.get('observations', [])` 사용. 실제 키는 `entries`.

**교정**: `data.keys()` 먼저 확인 후 올바른 키로 참조.

## Incident 4: Module Identity 29/29 → 0/0

**보고**: "29 modules verified"

**실제**: 0/0 (manifest 구조 불일치)

**원인**: manifest에 `modules` 키가 없다. 실제 구조는 `런타임`, `manifest_path` 등.

**교정**: manifest 구조를 가정하지 않고 실제 키 확인.

## 패턴 공통점

1. **단일 키 의존**: YAML/JSON의 특정 키만 확인하고 교차검증 안 함
2. **0개 결과 = 오탐 신호**: 0개/0%가 나오면 먼저 키/파일/계산식을 재확인해야 함
3. **"테스트 통과" ≠ "실제 운영"**: 표준 경로 ≠ 실행 경로, 테스트 파일 ≠ 운영 파일
4. **import 경로 누락**: `from calibration import record`가 silent failure로 사라짐
