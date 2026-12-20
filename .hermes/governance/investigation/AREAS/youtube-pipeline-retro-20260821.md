유형: lesson
상태: 확정
검증상태: 미검증
마지막검증일: 2026-08-30
재검증조건: []
다음행동: ""
근거: []
영향: []
관련조사: []
관련의사결정: []
관련문제사건:


## 상태: 미확인
# youtube-pipeline-retro-20260821

## 확정 내용 (2026-08-21)
### 코드 수정
- content_acquisition.py: _FETCH_SCRIPT_CANDIDATES 후보 리스트
- content_acquisition.py: subprocess '--' separator

### 규칙 (youtube-knowledge-pipeline-operations 스킬에 추가)
- 외부 스크립트 경로 해상도: 후보 리스트, Path(__file__).resolve().parents[1] 금지
- subprocess 호출: '--' separator 필수
- 배치 결과 저장: /tmp 의존 금지, stdout/DB 사용

### 런타임 검증
- -2mqtVX3Xc: analysis_level=2, transcript_status=ok, video_status=ok
- 8건 재처리: 3건 성공, 5건 실패 (youtube_blocked 3건, audio_unavailable 1건, 테스트 1건)
- 168건 지식화: 0 중복, 0 저장 실패

### 미해결
- youtube_blocked 3건, transcript_unavailable 1건: reprocess=true 유지
- lesson_evaluator 기본 범위: reevaluate_all=False는 NULL/reprocess만 평가

## 관련 스킬
- youtube-knowledge-pipeline-operations
- ops-session-retro-protocol
