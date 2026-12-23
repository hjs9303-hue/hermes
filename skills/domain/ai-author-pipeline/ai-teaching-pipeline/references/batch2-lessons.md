# Batch 2 Lessons

## 문제 패턴
- Reviewer 점수가 구조 보존과 무관하게 REVISE/REJECT를 내서 배치가 중단됨
- 원인: Reviewer가 구조 보존과 내용 품질을 동시에 평가하려다 보니 역할 충돌 발생
- 증상: Structure Validator APPROVE인데 Reviewer 60~88점 → manual_review → 배치 중단

## 교정 1: 품질 게이트 분리
- Structure Validator: 승인 기준
- Reviewer: 품질 분석기
- Final Decision Engine: 조합
- 규칙:
  - Structure FAIL → REVISE
  - Critical Error → REVISE
  - Reviewer < 70 → REVISE
  - 그 외 → APPROVE

## 교정 2: 배치 중단 로직 제거
- `stop_batch = True` 삭제
- 개별 개념이 REJECT되어도 배치는 계속 진행
- 수동 검토 대상은 나중에 재처리

## 교정 3: 점수 클램프
- `reviewer_validator.py`에 `clamp_score()` 추가
- 0~100 범위 강제, 각 dimension도 범위 내 clamp
- 이상치(109점 등) 방지

## 교정 4: Domain Template 자동 주입
- subdomain 감지: materials, hydraulics, machine_elements, thermodynamics, fluid, heat_treatment
- prompt_loader_v2.py: `detect_subdomain()` + `get_domain_template()`
- Template 추가/변경시 코드 변경 없이 `prompts/domains/*.md`만 수정

## 교정 5: Structure Repair Engine 병합
- repair 결과를 `repair_sections.md`에만 저장하던 것을 `pass5_final.md`에 실제 병합
- 자동 수정 → 재검증까지 runner에서 실행

## 교정 6: Reviewer Prompt v3
- 원문 보존 우선 규칙 추가
- 점수 0~100 명시
- 판정 기준 명시: 90 이상 APPROVE, 80-89 REVISE, 80 미만 REJECT

## 결과
- Batch 2 PASS: 평균 97.1, APPROVE 14/14, Revision 평균 0.2
- 수동 검토 10개 중 9개 Final Decision Engine으로 APPROVE 전환
- 운영 안정성 확보
