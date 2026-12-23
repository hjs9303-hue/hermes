# Batch 3 Lessons
- Batch 3 결과: 평균 90.5, APPROVE 10/27, 수동 검토 2개. 기준 미달.
- 교정 1: `source_structure_validator.py`에 ncs/law domain 필수 요소 및 마커 추가.
- 교정 2: `detect_domain(concept, subject, text)` subject 기반 감지 추가.
- 교정 3: NCS 원본은 `NCS_...` 접두사가 붙지만 실제 파일명은 접두사 없음. runner `find_source_path()`로 3단 fallback.
- 교정 4: 한국어 출력으로 통일 시 코드 비교 로직은 영문 유지해야 함. 출력만 한국어.
- 교정 5: Reviewer 점수가 None일 때 Revision/Manual 분기가 잘못 진입하지 않도록 None 가드 추가.
- 교정 6: Final Decision Engine에 `reviewer_validator.clamp_score()` 적용.
- 운영 팁: manifest concept id와 실제 파일명이 다르면 1차 exact, 2차 prefix strip, 3차 부분 일치로 찾는다.
