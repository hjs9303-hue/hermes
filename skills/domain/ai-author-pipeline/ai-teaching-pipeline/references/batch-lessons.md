# Batch 실행 레슨

## Reviewer 판정 기준
- 점수만 있고 decision 기준이 없으면 LLM이 자체 기준 사용.
- 반드시 prompt에 명시적 기준 추가.
- v3 기준: 90 이상 APPROVE, 80-89 REVISE, 80 미만 REJECT.
- Prompt 규칙: 원문 수치/단위/규격 보존 우선, 구조 미려성보다 원문 충실도 우선, 동일 오류 반복 감점 금지, 점수 0~100 범위.
- `reviewer_validator.py`의 `clamp_score()`로 점수/차원 범위를 강제한다.

## Batch Runner 기준
- batch_runner.py에 하드코딩된 기준 금지.
- manifest.json의 criteria를 읽어서 pass/fail 판정.
- Batch 2부터 stricter criteria 적용 가능하도록 분기.

## Revision 정책
- max_rounds는 Constitution 우선.
- runner의 auto-revision도 Constitution과 일치시킬 것.

## 배치 중단 버그 (2026-08-06)
- **증상**: REJECT/수동 검토 1개가 나오자 배치 전체가 중단되어 나머지 개념이 skipped.
- **원인**: `stop_batch = True` 플래그가 배치 전체 루프를 중단시킴.
- **교정**: 개별 개념의 수동 검토는 `continue`로 다음 개념으로 넘어가고, 배치 전체 중단은 시스템 오류시만 해당.
- **검증**: 배치 실행 로그에서 "배치 중단" 메시지가 없는지 확인.

## 상태 관리
- _batch_state.json의 manual_review는 실제 수동 검토 대상만 표시.
- 배치 중단시 skipped로 표시, 재실행시 상태 복구 필요.

## 언어
- 사용자-facing 출력은 한국어.
- 코드 식별자, JSON 키는 호환성 유지.

## Domain Template 정책
- 공통 engineering.md 대신 subdomain별 템플릿을 사용한다.
- subdomain: materials, hydraulics, machine_elements, thermodynamics, fluid, heat_treatment.
- Template 추가/변경시 `prompts/domains/*.md`만 수정하고 prompt_loader 코드는 변경하지 않는다.
- heat_treatment는 concept 이름 기준 보조 감지한다: `'열처리' in concept`.

## 수동 검토 재설계 프로세스
- 수동 검토 대상은 `manual_review_reprocessor.py`로 자동 재처리한다.
- 흐름: 구조 수정 → 재검증 → 재평가.
- 구조 검증이 APPROVE면 state를 completed로 전환한다.
- 2회 Revision 후에도 REJECT인 개념만 실제 수동 검토 대상이다.

## Structure Repair Engine
- v2: repair 내용을 `pass5_final.md`에 실제 병합.
- 수정 후 재검증을 자동 실행한다.
- repair_sections.md에 별도 저장 + pass5_final.md에 병합.
